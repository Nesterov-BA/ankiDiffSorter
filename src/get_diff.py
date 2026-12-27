import re
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from heapq import nsmallest
from html import unescape
from typing import NamedTuple
from unicodedata import normalize

from aqt import mw

from . import mecab_controller
from .examples import MAX_EXAMPLES, add_example, can_fill_examples
from .furigana import AnnotatedText, strip_furigana, word_reading
from .mecab_controller.basic_mecab_controller import MecabProcessError
from .mecab_controller.basic_types import MecabParsedToken, PartOfSpeech
from .mecab_controller.format import format_output
from .mecab_controller.kana_conv import is_kana_str, to_hiragana, to_katakana
from .ranking import EXAMPLE_ORDERS, SENTENCE_ORDERS, Target, is_kanji as _is_kanji, rank_targets
from .stories import load_stories, story_candidates, story_field_options, story_updates


SENTENCE_OUTPUT_FIELDS = (
    "Comment",
    "am-highlighted",
    "am-all-morphs",
    "am-unknown-morphs",
)
KANJI_PATTERN = re.compile(r"[\u4e00-\u9faf]")
WORD_CHARACTER = re.compile(r"[ぁ-ゖァ-ヺ\u4e00-\u9faf]")


def _collection():
    if mw is None or mw.col is None:
        raise RuntimeError("Collection not available")
    return mw.col


def _deck_rows(col, deck_name):
    if not isinstance(deck_name, str) or not deck_name.strip():
        raise ValueError("A deck name must be configured")
    deck = col.decks.by_name(deck_name)
    if deck is None:
        raise ValueError(f"Deck '{deck_name}' not found")

    if deck["dyn"]:
        raise ValueError(f"Choose a regular deck instead of filtered deck '{deck_name}'")

    for deck_id in col.decks.deck_and_child_ids(deck["id"]):
        yield from col.db.all(
            "SELECT id, nid, type, queue, due FROM cards WHERE did = ? AND odid = 0",
            deck_id,
        )


def _new_cards(rows):
    for cid, nid, card_type, queue, due in rows:
        if card_type == 0 and queue == 0:
            yield cid, nid, due


class PositionChange(NamedTuple):
    text: str
    card_id: int
    before: int
    after: int
    word: str | None = None
    frequency: int | None = None
    unknowns: int | None = None
    metric: int | None = None


class FieldChange(NamedTuple):
    note_id: int
    name: str
    before: str
    after: str


@dataclass
class ReorderPlan:
    deck_name: str
    positions: list[PositionChange] = field(default_factory=list)
    fields: list[FieldChange] = field(default_factory=list)
    sentence_sort: str | None = None
    missing_words: list[tuple[str, int]] = field(default_factory=list)
    missing_kanji: list[tuple[str, int]] | None = None
    example_frequency_unavailable: bool = False

    @property
    def has_frequency_report(self) -> bool:
        return self.sentence_sort in SENTENCE_ORDERS[1:] or self.missing_kanji is not None

    def add_fields(self, note, values):
        for name, value in values.items():
            if name not in note:
                raise ValueError(f"Note {note.id} is missing the field '{name}'")
            if note[name] != value:
                self.fields.append(FieldChange(note.id, name, note[name], value))

    def add_positions(self, text, cards, position, *, word=None, frequency=None, unknowns=None, metric=None):
        for cid, due in cards:
            if due != position:
                self.positions.append(PositionChange(text, cid, due, position, word, frequency, unknowns, metric))


def apply_plan(col, title, plan):
    if not (plan.fields or plan.positions):
        return
    if _collection() is not col:
        raise ValueError("The collection changed. Open the preview again.")
    deck = col.decks.by_name(plan.deck_name)
    if deck is None or deck["dyn"]:
        raise ValueError("The target deck changed. Open the preview again.")
    deck_ids = set(col.decks.deck_and_child_ids(deck["id"]))
    notes = {}
    for change in plan.fields:
        if change.note_id not in notes:
            notes[change.note_id] = col.get_note(change.note_id)
        note = notes[change.note_id]
        if change.name not in note or note[change.name] != change.before:
            raise ValueError("A note changed. Open the preview again.")
        note[change.name] = change.after
    cards = []
    for change in plan.positions:
        card = col.get_card(change.card_id)
        if (card.did not in deck_ids or card.odid or card.type != 0
                or card.queue != 0 or card.due != change.before):
            raise ValueError("A card changed. Open the preview again.")
        card.due = change.after
        cards.append(card)
    _apply_changes(col, title, list(notes.values()), cards)


def _apply_changes(col, label, notes, cards):
    if not notes and not cards:
        return
    if _collection() is not col:
        raise RuntimeError("The collection changed during preparation")

    undo_target = col.add_custom_undo_entry(label)
    try:
        if notes and col.update_notes(notes).card:
            raise ValueError(
                "Saving the generated fields would change which cards a note creates. "
                "Check templates that use the generated fields."
            )
        if cards:
            col.update_cards(cards)
    except Exception:
        try:
            col.merge_undo_entries(undo_target)
            col.undo()
        except Exception as rollback_error:
            raise RuntimeError(
                "Reordering failed and Anki could not restore the previous state. "
                "Check the collection and Anki's Undo menu before retrying."
            ) from rollback_error
        # Undo creates a redo entry. Prevent replay of the incomplete changes.
        col.add_custom_undo_entry("Reorder rolled back")
        raise
    col.merge_undo_entries(undo_target)


def _visible_text(value: str) -> str:
    if "<" in value or "[" in value:
        value = strip_furigana(value)
    return unescape(value).strip()


def _mining_evidence(
    col, deck: str, word_field: str, targets: set[str], present: set[str], example_chars: set[str], config: dict,
) -> tuple[Counter[str], Counter[str], dict[str, str], bool]:
    """Scan each vocabulary note once for raw counts, missing kanji and example candidates."""
    order = config.get("example_order", "known_frequency")
    if order not in EXAMPLE_ORDERS:
        raise ValueError(f"Unknown example_order: {order}")
    rows = list(_deck_rows(col, deck))
    source_ids = {row[1] for row in rows}
    counts: Counter[str] = Counter(dict.fromkeys(targets, 0))
    missing: Counter[str] = Counter()
    examples: dict[str, dict[str, str]] = {c: {} for c in example_chars}
    reviewed = _review_note_ids(col, rows) if examples and order == "known_frequency" else set()
    known: set[str] = set()
    corpus = None
    if examples and order != "added":
        corpus = _Corpus(word_field, config.get("sentence_field", "SentenceReading"), morph_filters(config))

    for nid in (sorted(source_ids) if examples else source_ids):
        note = col.get_note(nid)
        word = note[word_field] if word_field in note else ""
        # Preserve the raw Frequency field contract. Only visible word text
        # contributes to the report, never HTML attributes or audio filenames.
        counts.update(char for char in word if char in targets)
        plain = _visible_text(word)
        missing.update(char for char in plain if char not in present and _is_kanji(char))
        if examples:
            if not plain and word_field == "Word" and "Key" in note:
                plain = _visible_text(note["Key"])
            add_example(examples, note, word_field, plain)
            if corpus is not None:
                corpus.collect(note)
            if nid in reviewed:
                known.add(normalize("NFKC", plain))

    frequencies: Counter[str] = Counter()
    unavailable = False
    if corpus is not None:
        try:
            frequencies, _ = corpus.frequencies(corpus.tokenize())
        except MecabProcessError:
            unavailable = True

    def priority(word: str):
        spelling = normalize("NFKC", word)
        return spelling not in known, -frequencies[spelling]

    rendered = {}
    for char, candidates in examples.items():
        if candidates:
            best = nsmallest(MAX_EXAMPLES, candidates, key=priority)
            rendered[char] = "<br>" + "".join(candidates[word] for word in best)
    return counts, missing, rendered, unavailable


def _rank_kanji(counts: Counter[str]) -> list[tuple[str, int]]:
    return sorted(counts.items(), key=lambda item: (-item[1], item[0]))


def sort_kanji_deck_by_mining_freq(
    words_deck: str, word_field: str, kanji_deck: str, kanji_field: str, *, story_config=None
):
    plan, ranked = plan_kanji(
        words_deck, word_field, kanji_deck, kanji_field, story_config=story_config
    )
    apply_plan(_collection(), "Sort kanji", plan)
    return ranked


def kanji_output_fields(
    word_field: str, kanji_field: str, config: dict,
) -> tuple[tuple[tuple[str, ...], ...], str]:
    options = story_field_options(config)
    destinations = {name for aliases in options for name in aliases}
    examples = config.get("examples_field", "Examples")
    if not isinstance(examples, str) or (examples and not examples.strip()):
        raise ValueError("Invalid examples field.")
    if examples:
        if examples in destinations:
            raise ValueError("Choose different fields for examples and stories.")
        destinations.add(examples)
        for source in ("Key", "PrimaryDefinition", word_field + "Reading", word_field + "ReadingHiragana"):
            if source in destinations:
                raise ValueError(f"'{source}' is an input field for examples.")
    for name in (word_field, kanji_field):
        if name == "Frequency" or name in destinations:
            raise ValueError(f"{name} is an output field. Configure a different source field.")
    for reserved in ("Frequency", "Keyword", *SENTENCE_OUTPUT_FIELDS, config.get("sentence_field")):
        if isinstance(reserved, str) and reserved in destinations:
            raise ValueError(f"Choose another output field. '{reserved}' is already in use.")
    return options, examples


def plan_kanji(words_deck, word_field, kanji_deck, kanji_field, *, story_config=None):
    """Report gaps across the entire deck tree and rank only eligible new cards."""
    col = _collection()
    config = story_config or {}
    story_fields, examples_field = kanji_output_fields(word_field, kanji_field, config)
    rows = list(_deck_rows(col, kanji_deck))
    groups = {row[1]: [] for row in rows}
    for cid, nid, due in _new_cards(rows):
        groups[nid].append((cid, due))
    plan = ReorderPlan(kanji_deck)
    mw.progress.start(label="Ranking kanji…", immediate=True)
    try:
        targets = {}
        present: set[str] = set()
        example_notes = []
        stories = None
        for nid, eligible_cards in groups.items():
            note = col.get_note(nid)
            kanji = note[kanji_field] if kanji_field in note else ""
            if eligible_cards:
                if not _is_kanji(kanji):
                    raise ValueError(f"Note {nid} needs a single kanji in '{kanji_field}'")
                targets[nid] = (note, kanji)
            if kanji:
                char = _visible_text(kanji)
                present.add(char)
                if (examples_field and examples_field in note and _is_kanji(char)
                        and can_fill_examples(note[examples_field])):
                    example_notes.append((note, char))
            if story_fields and kanji and (fields := story_candidates(note, story_fields)):
                if stories is None:
                    stories = load_stories()
                if kanji in stories:
                    plan.add_fields(note, story_updates(fields, stories[kanji]))

        counts, missing, examples, plan.example_frequency_unavailable = _mining_evidence(
            col, words_deck, word_field, {kanji for _, kanji in targets.values()},
            present, {char for _, char in example_notes}, config,
        )
        for note, char in example_notes:
            if char in examples:
                plan.add_fields(note, {examples_field: examples[char]})
        plan.missing_kanji = _rank_kanji(missing)
        ranked = _rank_kanji(counts)
        ranks = {kanji: rank for rank, (kanji, _) in enumerate(ranked, 1)}

        for nid, (note, kanji) in targets.items():
            plan.add_fields(note, {"Frequency": str(counts[kanji])})
            plan.add_positions(kanji, groups[nid], ranks[kanji])
        return plan, ranked
    finally:
        mw.progress.finish()


def get_cards_by_tag(tag):
    if mw.col != None:
        return mw.col.find_cards(f"tag:{tag}")
    return None


def get_field_values_from_deck(deck_name: str, field_name: str) -> list[str]:
    """
    Returns a list of values from the specified field for all notes of cards
    in the given deck. If a note doesn't have the field, an empty string is used.
    """

    # Get all card IDs in this deck
    #
    card_ids = get_deck(deck_name)

    values = get_field_from_ids(card_ids, field_name)
    return values


def get_deck(deck_name):
    if mw is None or mw.col is None:
        raise RuntimeError("Collection not available")

    col = mw.col
    deck = col.decks.by_name(deck_name)
    if deck is None:
        raise ValueError(f"Deck '{deck_name}' not found")

    deck_id = deck["id"]

    if col.db is None:
        return
    card_ids = col.db.list("SELECT id FROM cards WHERE did = ?", deck_id)
    return card_ids


def get_field_from_ids(card_ids, field_name):

    if mw is None or mw.col is None:
        raise RuntimeError("Collection not available")
    col = mw.col
    values = []
    for cid in card_ids:
        card = col.get_card(cid)
        note = card.note()
        # Retrieve field value, default to empty string if missing
        value = note[field_name] if field_name in note else ""
        values.append(value)
    return values


def get_notes_from_ids(card_ids):
    if mw is None or mw.col is None:
        raise RuntimeError("Collection not available")
    col = mw.col
    notes = []
    for cid in card_ids:
        card = col.get_card(cid)
        notes.append(card.note())
    return notes


def get_cards_from_deck(deck_name):
    card_ids = get_deck(deck_name=deck_name)
    if mw is None or mw.col is None:
        raise RuntimeError("Collection not available")
    col = mw.col
    cards = []
    for cid in card_ids:
        card = col.get_card(cid)
        cards.append(card)
    return cards


def get_notes_from_deck(deck_name):
    ids = get_deck(deck_name)
    return get_notes_from_ids(ids)


def get_new_card_from_deck(deck_name):
    if mw is None or mw.col is None:
        raise RuntimeError("Collection not available")
    col = mw.col
    new_ids = col.find_cards(f'deck:"{deck_name}" is:new')
    cards = []
    for cid in new_ids:
        card = col.get_card(cid)
        cards.append(card)
    return cards


def get_words(sentence, mecab):
    tokens = get_tokens(sentence, mecab)
    words = [t.word for t in tokens]
    return words


def _plain_tokens(sentence, mecab):
    """Tokenize a (possibly annotated) sentence on its plain view."""
    annotated = AnnotatedText(sentence)
    tokens = list(mecab.translate(annotated.plain))
    return annotated, tokens


def _token_spans(annotated: AnnotatedText, tokens) -> list[tuple[int, int] | None]:
    """
    Map every token back onto plain-text character coordinates.

    Whitespace is not part of tokens (mecab never emits it) but it is present
    in ``plain``, so the walker skips it while aligning token words.
    """
    plain = annotated.plain
    spans: list[tuple[int, int] | None] = []
    pos = 0
    for token in tokens:
        word = token.word
        if not word:
            spans.append(None)
            continue
        start = plain.find(word, pos)
        if start == -1:
            spans.append(None)
            continue
        spans.append((start, start + len(word)))
        pos = start + len(word)
    return spans


class _ReadingKey(NamedTuple):
    kana_only: bool
    reading: str
    pos: PartOfSpeech

    def other_spelling(self) -> "_ReadingKey":
        # Bridge kana and kanji spellings without merging kanji homophones.
        return _ReadingKey(not self.kana_only, self.reading, self.pos)


def _reading_key(token) -> _ReadingKey | None:
    headword = token.headword
    if not headword or token.word != headword or token.part_of_speech in (
        PartOfSpeech.unknown, PartOfSpeech.symbol,
    ):
        return None
    if is_kana_str(headword):
        return _ReadingKey(True, to_katakana(headword), token.part_of_speech)
    reading = token.katakana_reading
    if KANJI_PATTERN.search(headword) and reading and is_kana_str(reading):
        return _ReadingKey(False, to_katakana(reading), token.part_of_speech)
    return None


def _dictionary_readings(words, mecab):
    """Look up whole dictionary forms, since an inflected token has a surface reading."""
    for word, tokens in zip(words, mecab.translate_many(words), strict=True):
        if len(tokens) == 1 and tokens[0].word == word:
            key = _reading_key(tokens[0])
            if key is not None:
                yield word, key


class _Vocabulary:
    def __init__(self, mature_list, young_list, mecab):
        self.exact = {}
        self.readings = {}
        words = {}
        for entries, status in ((mature_list, "known"), (young_list, "learning")):
            for entry in set(entries):
                self.exact.setdefault(entry, status)
                word = AnnotatedText(entry).plain.strip()
                if word:
                    words.setdefault(word, status)
                    self.exact.setdefault(word, status)

        for word, key in _dictionary_readings(words, mecab):
            self.readings.setdefault(key, words[word])

    def status(self, token):
        exact = self.exact.get(token.headword)
        if exact is not None:
            return exact
        key = _reading_key(token)
        if key is None:
            return None
        return self.readings.get(key.other_spelling())


def _token_ruby(token) -> list[tuple[int, int, str]] | None:
    """Return reading ranges in the surface word, excluding okurigana."""
    word, reading = token.word, token.katakana_reading
    if not reading or not is_kana_str(reading) or not KANJI_PATTERN.search(word):
        return None
    if not re.fullmatch(r"[\u4e00-\u9fff々ぁ-ゖァ-ヺー]+", word):
        return None
    # format_output inserts a space before each annotated base, even inside a compound.
    annotated = format_output(word, to_hiragana(reading))
    ranges = []
    offset = 0
    for chunk in annotated.split():
        base, bracket, tail = chunk.partition("[")
        if bracket:
            reading, close, kana = tail.partition("]")
            if not base or not close or not reading or not is_kana_str(reading):
                return None
            ranges.append((offset, offset + len(base), reading))
            base += kana
        if not word.startswith(base, offset):
            return None
        offset += len(base)
    if offset != len(word):
        return None
    return ranges


@dataclass(frozen=True)
class MorphFilters:
    """Exclude unwanted vocabulary candidates without discarding the underlying tokens."""
    ignore_names: bool = False
    single_character_filter: str = "off"

    def __post_init__(self):
        if not isinstance(self.ignore_names, bool):
            raise ValueError("ignore_names must be true or false.")
        if self.single_character_filter not in ("off", "kana", "all"):
            raise ValueError("single_character_filter must be 'off', 'kana' or 'all'.")

    def ignores(self, token: MecabParsedToken) -> bool:
        if self.ignore_names and token.is_person_name:
            return True
        if self.single_character_filter == "off":
            return False
        # A stray kana can receive a longer headword. Preserve short kanji stems
        # of longer dictionary forms, e.g. 見 in 見た.
        surface = normalize("NFKC", token.word)
        if len(surface) == 1 and is_kana_str(surface):
            return True
        headword = normalize("NFKC", token.headword)
        return len(headword) == 1 and (self.single_character_filter == "all" or is_kana_str(headword))


def _analyze(sentence, vocabulary, mecab, *, generate_furigana=False, filters=MorphFilters()):
    """Tokenize (furigana-aware), classify and highlight in one pass."""
    annotated, tokens = _plain_tokens(sentence, mecab)
    spans = _token_spans(annotated, tokens)

    young_count = 0
    segments = []
    generated = {}
    unknown_headwords = set()
    for token, span in zip(tokens, spans):
        status = vocabulary.status(token)
        if status == "learning":
            young_count += 1
        elif status is None:
            if token.part_of_speech is PartOfSpeech.symbol or not is_japanese(token.word):
                continue
            if not filters.ignores(token):
                unknown_headwords.add(token.headword)
                status = "unknown"

        if span is not None and (status is not None or generate_furigana):
            segments.append((span[0], span[1], status))
            if generate_furigana and (ruby := _token_ruby(token)):
                generated[span] = ruby

    formatted_sentence = annotated.render(segments, generated=generated)

    u_count = len(unknown_headwords)

    # Базовый штраф по логике i+1
    if u_count == 0:
        base_difficulty = 0
    elif u_count == 1:
        base_difficulty = 100
    elif u_count == 2:
        base_difficulty = 1000
    else:
        base_difficulty = 10000 + (u_count * 1000)

    # Штраф за молодые слова (делим на 10, они легче)
    young_penalty = young_count * 10

    # Штраф за длину предложения (чтобы не свалить в кучу длинные тексты)
    length_penalty = int(len(tokens) * 0.5)

    difficulty = base_difficulty + young_penalty + length_penalty

    return (
        difficulty,
        formatted_sentence,
        tokens,
        ", ".join(sorted(unknown_headwords)),
    )


def get_sentence_difficulty(
    sentence, mature_list, young_list, mecab, *, generate_furigana=False, filters=MorphFilters(),
):
    """
    Returns integer sentence difficulty based on a list of known words
    and a highlighted copy of the sentence.

    Furigana annotations (``word[reading]`` and ``<ruby>`` elements) are
    removed before tokenization, so readings never inflate the difficulty;
    the highlighted copy keeps the original markup and places each word's
    reading inside the same morph-status span. Enable generate_furigana to
    add HTML ruby for unannotated tokens with a MeCab reading.
    """
    vocabulary = _Vocabulary(mature_list, young_list, mecab)
    difficulty, formatted_sentence, _, _ = _analyze(
        sentence, vocabulary, mecab, generate_furigana=generate_furigana, filters=filters
    )
    return difficulty, formatted_sentence


def get_sentence_headwords(sentence, mecab) -> str:
    """Return the headwords of a sentence joined by commas (plain view)."""
    annotated, tokens = _plain_tokens(sentence, mecab)
    return ", ".join(token.headword for token in tokens)


def create_span(text, morph_status):
    result = f'<span morph-status="{morph_status}">{text}</span>'
    return result


def get_field_difficulties(deck, field, mature_list, young_list):
    mecab = mecab_controller.MecabController()
    vocabulary = _Vocabulary(mature_list, young_list, mecab)
    values = get_field_values_from_deck(deck_name=deck, field_name=field)
    difficulties = []
    formatted_sentences = []
    for sentence in values:
        difficulty, formatted_sentence, _, _ = _analyze(sentence, vocabulary, mecab)
        difficulties.append(difficulty)
        formatted_sentences.append(formatted_sentence)
    return difficulties, formatted_sentences


def calculate_notes_difficulties(deck, field, mature_list, young_list):
    plan = plan_sentences(deck, field, mature_list, young_list)
    apply_plan(_collection(), "Difficulty based reorder", plan)


def _note_reading(note, word_field: str, sentence_field: str, word: str) -> str | None:
    """Prefer a complete reading supplied by the note over an isolated dictionary guess."""
    for name in (word_field + "ReadingHiragana", word_field + "Reading", word_field):
        if name != sentence_field and name in note and note[name]:
            reading = word_reading(note[name], word)
            if reading and is_kana_str(reading):
                return to_katakana(reading)
    return None


def _possible_readings(deck_words: set[str], mecab) -> set[tuple[str, PartOfSpeech]]:
    """Use alternative whole-word dictionary readings only to screen suggestions."""
    words = [word for word in deck_words if KANJI_PATTERN.search(word)]
    readings = set()
    for word, tokens in zip(words, mecab.translate_many(words, all_morphs=True), strict=True):
        for token in tokens:
            if token.word == word and not token.is_person_name and (key := _reading_key(token)):
                readings.add((key.reading, key.pos))
    return readings


def _word_frequencies(
    occurrences: Counter[tuple[str, PartOfSpeech | None]], deck_words: set[str], mecab,
    *, note_readings: dict[str, set[str]] | None = None,
    resolved: dict[str, str] | None = None, report: bool = True,
) -> tuple[Counter[str], list[tuple[str, int]]]:
    """Resolve each spelling once for both the card order and the missing-word report."""
    counts: Counter[str] = Counter()
    missing: Counter[str] = Counter()
    supplied: defaultdict[str, set[str]] = defaultdict(set)
    for word, readings in (note_readings or {}).items():
        for reading in readings:
            supplied[reading].add(word)
    aliases: defaultdict[_ReadingKey, set[str]] = defaultdict(set)
    unannotated = deck_words.difference(note_readings or {})
    for word, key in _dictionary_readings(unannotated, mecab):
        aliases[key.other_spelling()].add(word)
        if key.kana_only:  # Kana can also be written in the other syllabary.
            aliases[key].add(word)

    unmatched = {
        word for word, _ in occurrences if word not in deck_words and WORD_CHARACTER.search(word)
    }
    matches = {
        word: aliases[key] for word, key in _dictionary_readings(unmatched, mecab)
        if key in aliases
    }
    for word in unmatched:
        if is_kana_str(word) and (targets := supplied.get(to_katakana(word))):
            matches[word] = targets

    possible = None
    for (word, pos), count in occurrences.items():
        if word in deck_words:
            counts[word] += count
            continue
        if word in matches and pos not in (PartOfSpeech.particle, PartOfSpeech.bound_auxiliary):
            # A shared reading can establish presence without identifying a unique card.
            if len(matches[word]) == 1:
                target, = matches[word]
                counts[target] += count
                if resolved is not None:
                    resolved[word] = target
            continue
        if report and word in unmatched and pos not in (
            None, PartOfSpeech.symbol, PartOfSpeech.particle, PartOfSpeech.bound_auxiliary,
        ):
            if is_kana_str(word):
                if possible is None:
                    possible = _possible_readings(deck_words, mecab)
                if (to_katakana(word), pos) in possible:
                    continue
            missing[word] += count

    return counts, nsmallest(10, missing.items(), key=lambda item: (-item[1], item[0]))


def _normalized_word(value: str) -> str:
    return normalize("NFKC", _visible_text(value)).strip()


def morph_filters(config: dict) -> MorphFilters:
    return MorphFilters(config.get("ignore_names", False), config.get("single_character_filter", "off"))


class _Corpus:
    """One surface sentence per key. Keep repetitions within each sentence."""

    def __init__(self, word_field: str, sentence_field: str, filters: MorphFilters):
        self.word_field = word_field
        self.sentence_field = sentence_field
        self.filters = filters
        self.words: set[str] = set()
        self.readings: defaultdict[str, set[str]] = defaultdict(set)
        self.occurrences: Counter[tuple[str, PartOfSpeech | None]] = Counter()
        self.sentences: dict[str, Counter[str]] = {}
        self.resolved: dict[str, str] = {}
        self.texts: dict[str, None] = {}

    def add_word(self, note) -> str:
        word = _normalized_word(note[self.word_field]) if self.word_field in note else ""
        if word:
            self.words.add(word)
            if KANJI_PATTERN.search(word):
                reading = _note_reading(note, self.word_field, self.sentence_field, word)
                if reading:
                    self.readings[word].add(reading)
        return word

    def collect(self, note) -> str:
        if self.sentence_field in note:
            text = AnnotatedText(note[self.sentence_field]).plain.strip()
            if text:
                self.texts[text] = None
        return self.add_word(note)

    def tokenize(self):
        if not self.texts:
            return None
        mecab = mecab_controller.MecabController()
        for tokens in mecab.translate_many(self.texts):
            self.add_sentence(tokens)
        return mecab

    def add_sentence(self, tokens) -> str:
        key = " ".join(token.word for token in tokens)
        if key in self.sentences:
            return key
        words: Counter[str] = Counter()
        for token in tokens:
            word = normalize("NFKC", token.headword)
            pos = token.part_of_speech
            if pos not in (PartOfSpeech.particle, PartOfSpeech.bound_auxiliary):
                if self.filters.ignores(token):
                    pos = None
                elif pos != PartOfSpeech.symbol and WORD_CHARACTER.search(word):
                    words[word] += 1
            self.occurrences[word, pos] += 1
        self.sentences[key] = words
        return key

    def frequencies(self, mecab, *, report=False):
        if mecab is None:
            return Counter(), []
        return _word_frequencies(
            self.occurrences, self.words, mecab, note_readings=self.readings,
            resolved=self.resolved, report=report,
        )

    def unknowns(self, known: set[str]) -> dict[str, set[str]]:
        return {
            key: {self.resolved.get(word, word) for word in words} - known
            for key, words in self.sentences.items()
        }


def _review_note_ids(col, rows) -> set[int]:
    review = set(col.find_cards("is:review"))
    return {nid for cid, nid, *_ in rows if cid in review}


def _kanji_inventory(col, deck: str, field_name: str, examples_field: str = ""):
    rows = list(_deck_rows(col, deck))
    reviewed = _review_note_ids(col, rows)
    present, known, with_examples = set(), set(), set()
    for nid in dict.fromkeys(row[1] for row in rows):
        note = col.get_note(nid)
        char = _visible_text(note[field_name]) if field_name in note else ""
        if _is_kanji(char):
            present.add(char)
            if nid in reviewed:
                known.add(char)
            if examples_field and examples_field in note and _visible_text(note[examples_field]):
                with_examples.add(char)
    return present, known, with_examples


@dataclass(frozen=True)
class CollectionStats:
    learned_words: int
    words: int
    learned_kanji: int
    kanji: int
    word_hits: int
    word_total: int
    kanji_hits: int
    kanji_total: int
    zero: int
    one: int
    many: int
    no_examples: int | None


def collection_stats(config: dict) -> CollectionStats:
    """Compute coverage from current inputs without preparing any writes."""
    col = _collection()
    mw.progress.start(label="Analyzing collection…", immediate=True)
    try:
        examples = config.get("examples_field", "Examples")
        present, kanji, filled = _kanji_inventory(col, config["kanji_deck"], config["kanji_field"], examples)
        corpus = _Corpus(config["word_field"], config["sentence_field"], morph_filters(config))
        rows = list(_deck_rows(col, config["deck_name"]))
        reviewed = _review_note_ids(col, rows)
        known = set()
        characters: Counter[str] = Counter()
        for nid in dict.fromkeys(row[1] for row in rows):
            note = col.get_note(nid)
            word = corpus.collect(note)
            if word and nid in reviewed:
                known.add(word)
            if corpus.word_field in note:
                characters.update(c for c in _visible_text(note[corpus.word_field]) if _is_kanji(c))
        corpus.frequencies(corpus.tokenize())
        unknown = corpus.unknowns(known)
        buckets: Counter[int] = Counter()
        hits = total = 0
        for key, words in corpus.sentences.items():
            if words:
                buckets[min(2, len(unknown[key]))] += 1
                total += words.total()
                hits += sum(n for word, n in words.items() if corpus.resolved.get(word, word) in known)
        return CollectionStats(
            len(known), len(corpus.words), len(kanji), len(present), hits, total,
            sum(characters[c] for c in kanji), characters.total(),
            buckets[0], buckets[1], buckets[2], len(present - filled) if examples else None,
        )
    finally:
        mw.progress.finish()


def plan_sentences(
    deck, field, mature_list, young_list, *, generate_furigana=False,
    sentence_sort: str = "difficulty", word_field: str = "Word",
    filters: MorphFilters = MorphFilters(), kanji_deck: str = "Kanji", kanji_field: str = "Kanji",
) -> ReorderPlan:
    """All orders share analysis fields. Only eligible new cards receive positions."""
    col = _collection()
    if sentence_sort not in SENTENCE_ORDERS:
        raise ValueError(f"Unknown sentence_sort: {sentence_sort}")
    by_frequency = sentence_sort != "difficulty"
    if by_frequency and word_field in SENTENCE_OUTPUT_FIELDS:
        raise ValueError(f"'{word_field}' is a generated field. Configure a different word field.")
    if not isinstance(generate_furigana, bool):
        raise ValueError("generate_furigana must be true or false.")
    if field in SENTENCE_OUTPUT_FIELDS:
        raise ValueError(f"'{field}' is a generated field. Configure a different sentence field.")

    rows = list(_deck_rows(col, deck))
    plan = ReorderPlan(deck, sentence_sort=sentence_sort)
    if not rows:
        return plan

    groups: dict[int, list[tuple[int, int]]] = {row[1]: [] for row in rows}
    for cid, nid, due in _new_cards(rows):
        groups[nid].append((cid, due))

    mw.progress.start(label="Analyzing sentences…", immediate=True)
    try:
        mecab = mecab_controller.MecabController()
        vocabulary = _Vocabulary(mature_list, young_list, mecab)
        corpus = _Corpus(word_field, field, filters)
        targets: list[Target] = []
        for nid, eligible_cards in groups.items():
            note = col.get_note(nid)
            if field not in note:
                raise ValueError(f"Note {nid} is missing the field '{field}'")
            difficulty, formatted, tokens, unknown_field = _analyze(
                note[field], vocabulary, mecab, generate_furigana=generate_furigana, filters=filters
            )
            fields = {
                "Comment": str(difficulty),
                "am-highlighted": formatted,
                "am-all-morphs": ", ".join(token.headword for token in tokens),
                "am-unknown-morphs": unknown_field,
            }
            plan.add_fields(note, fields)
            if not by_frequency:
                plan.add_positions(note[field], eligible_cards, difficulty)
                continue

            key = corpus.add_sentence(tokens)
            if word_field not in note and eligible_cards:
                raise ValueError(f"Note {nid} is missing the field '{word_field}'")
            word = corpus.add_word(note)
            if eligible_cards:
                targets.append(Target(word, nid, note[field], key))

        if by_frequency:
            counts, plan.missing_words = corpus.frequencies(mecab, report=True)
            known = {_normalized_word(w) for words in (mature_list, young_list) for w in words}
            unknowns = corpus.unknowns(known) if sentence_sort != "word_frequency" else {}
            characters = set()
            if sentence_sort == "known_kanji":
                _, characters, _ = _kanji_inventory(col, kanji_deck, kanji_field)
            ranked = rank_targets(sentence_sort, targets, counts, unknowns, characters)
            for rank, (target, unknown, metric) in enumerate(ranked, 1):
                plan.add_positions(
                    target.sentence, groups[target.note_id], rank, word=target.word,
                    frequency=counts[target.word], unknowns=unknown, metric=metric,
                )
        return plan
    finally:
        mw.progress.finish()


def _get_review_words(deck_name, field_name, interval_filter):
    col = _collection()
    review_ids = set(col.find_cards(f"is:review {interval_filter}"))
    note_ids = dict.fromkeys(
        nid for cid, nid, *_ in _deck_rows(col, deck_name) if cid in review_ids
    )
    words = []
    for nid in note_ids:
        note = col.get_note(nid)
        words.append(note[field_name] if field_name in note else "")
    return words


def get_young_words(deck_name, field_name):
    return _get_review_words(deck_name, field_name, "prop:ivl<21")


def get_tokens(sentence, mecab):
    annotated = AnnotatedText(sentence)
    tokens = mecab.translate(annotated.plain)
    return tokens


def get_mature_words(deck_name, field_name):
    return _get_review_words(deck_name, field_name, "prop:ivl>=21")


def is_japanese(text):
    # Japanese Unicode ranges:
    # Hiragana: U+3040 - U+309F
    # Katakana: U+30A0 - U+30FF
    # Kanji (CJK Unified Ideographs): U+4E00 - U+9FAF
    japanese_pattern = re.compile(r"[\u3040-\u309F\u30A0-\u30FF\u4E00-\u9FAF]+")
    return bool(japanese_pattern.search(text))
