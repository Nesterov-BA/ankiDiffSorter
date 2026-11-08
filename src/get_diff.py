import re

from aqt import mw
from aqt.utils import showInfo, tooltip

from . import mecab_controller
from .furigana import AnnotatedText
from .mecab_controller.basic_types import PartOfSpeech

from collections import Counter


def count_kanji(words, kanji_list):
    counts = Counter("".join(words))
    return {k: counts[k] for k in kanji_list}


def sort_kanji_deck_by_mining_freq(
    words_deck: str, word_field: str, kanji_deck: str, kanji_field: str
):
    """
    Сортирует Due ТОЛЬКО у новых карточек (Recall/Recognition)
    в целевой колоде на основе частоты кандзи в исходной колоде.
    """
    if mw is None or mw.col is None:
        raise RuntimeError("Collection not available")
    tooltip("Starting sort")
    # 1. Получаем ВСЕ карточки целевой колоды
    kanji_cards = get_cards_from_deck(kanji_deck)

    # Оставляем ТОЛЬКО новые карточки (type == 0)
    new_kanji_cards = [c for c in kanji_cards if c.type == 0]

    if not new_kanji_cards:
        print("В колоде нет новых карточек для сортировки.")
        return

    # Собираем уникальные заметки, у которых есть новые карточки
    new_kanji_notes = {card.note().id: card.note() for card in new_kanji_cards}

    kanji_pattern = re.compile(r"[\u4e00-\u9faf]")
    kanji_set = set()

    for note in new_kanji_notes.values():
        if kanji_field in note:
            kanji_set.update(kanji_pattern.findall(note[kanji_field]))

    kanji_list = list(kanji_set)
    if not kanji_list:
        print("Кандзи не найдены.")
        return

    # 2. Получаем слова из Mining и считаем частоту
    print(f"Сбор слов из {words_deck}...")
    words = get_field_values_from_deck(words_deck, word_field)
    words = [w for w in words if w]

    print("Подсчет частоты...")
    freqs = count_kanji(words, kanji_list)

    # 3. Составляем карту рангов
    sorted_kanji = sorted(freqs.items(), key=lambda x: (-x[1], x[0]))
    # kanji_to_rank = {kanji: rank for rank, (kanji, _) in enumerate(sorted_kanji, 1)}

    # # 4. Обновляем Due
    total = len(new_kanji_notes)
    mw.progress.start(label=f"Сортировка {total} кандзи...", max=total, immediate=True)
    mw.app.processEvents()

    tooltip("Enter loop")
    tooltip(f"{sorted_kanji}")
    kanji_chars_list = []
    for idx, note in enumerate(new_kanji_notes.values(), 1):
        kanji_chars = note[kanji_field]
        kanji_chars_list.append(kanji_chars)

        #     if kanji_chars:
        #         k = kanji_chars[0]
        #         rank = kanji_to_rank.get(k, 99999)

        #         # note.cards() возвращает ВСЕ карточки заметки (и новые, и повторенные)
        #         for card in note.cards():
        #             # Жесткая проверка: обновляем только если карточка абсолютно новая
        #             if card.type == 0:
        #                 card.due = rank
        #                 mw.col.update_card(card)  # Сохраняем изменения карточки

        # mw.progress.update(value=idx)
        mw.progress.update(label=f"Current kanji {idx}/{total}…", value=idx)
        mw.app.processEvents()

    mw.progress.finish()
    tooltip(f"{kanji_chars_list}")
    # showInfo(kanji_to_rank)
    print("Готово! Due обновлен только у новых карточек.")
    return sorted_kanji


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


def _analyze(sentence, mature_list, young_list, mecab):
    """Tokenize (furigana-aware), classify and highlight in one pass."""
    annotated, tokens = _plain_tokens(sentence, mecab)
    spans = _token_spans(annotated, tokens)

    young_count = 0
    segments = []
    headwords = []
    unknown_headwords = set()
    for token, span in zip(tokens, spans):
        headword = token.headword
        headwords.append(headword)

        if headword in mature_list:
            status = "known"
        elif headword in young_list:
            young_count += 1
            status = "learning"
        elif token.part_of_speech is not PartOfSpeech.symbol and is_japanese(
            token.word
        ):
            unknown_headwords.add(headword)
            status = "unknown"
        else:
            status = None

        if status is not None and span is not None:
            segments.append((span[0], span[1], status))

    formatted_sentence = annotated.render(segments)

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
        ", ".join(headwords),
        ", ".join(unknown_headwords),
    )


def get_sentence_difficulty(sentence, mature_list, young_list, mecab):
    """
    Returns integer sentence difficulty based on a list of known words
    and a highlighted copy of the sentence.

    Furigana annotations (``word[reading]`` and ``<ruby>`` elements) are
    removed before tokenization, so readings never inflate the difficulty;
    the highlighted copy keeps the original markup and places each word's
    reading inside the same morph-status span.
    """
    difficulty, formatted_sentence, _, _ = _analyze(
        sentence, mature_list, young_list, mecab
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
    values = get_field_values_from_deck(deck_name=deck, field_name=field)
    difficulties = []
    formatted_sentences = []
    for sentence in values:
        difficuty, formatted_sentence = get_sentence_difficulty(
            sentence, mature_list, young_list, mecab
        )
        difficulties.append(difficuty)
        formatted_sentences.append(formatted_sentence)
    return difficulties, formatted_sentences


def calculate_notes_difficulties(deck, field, mature_list, young_list):
    mecab = mecab_controller.MecabController()
    if mw is None or mw.col is None:
        raise RuntimeError("Collection not available")
    # notes = get_notes_from_deck(deck)
    cards = get_new_card_from_deck(deck)
    new_card_ids = {c.id for c in cards}  # Исправление 1
    all_cards = get_cards_from_deck(deck_name=deck)
    total = len(all_cards)
    mw.progress.start(
        label=f"Calculating difficulties for {len(all_cards)} cards…",
        max=len(all_cards),
        immediate=True,  # show immediately
    )
    mw.app.processEvents()
    idx = 0
    for card in all_cards:
        idx += 1
        note = card.note()
        sentence = note[field]
        difficulty, formatted_sentence, all_headwords, all_unknowns = _analyze(
            sentence, mature_list, young_list, mecab
        )
        note["Comment"] = str(difficulty)
        note["am-highlighted"] = formatted_sentence
        note["am-all-morphs"] = all_headwords
        note["am-unknown-morphs"] = all_unknowns
        if card.id in new_card_ids:  # Исправление 2
            card.due = difficulty
        mw.col.update_card(card)  # Исправление 3
        mw.col.update_note(note)
        mw.progress.update(
            label=f"Calculating card difficulties {idx}/{total}…", value=idx
        )
        mw.app.processEvents()
    mw.progress.finish()


def get_young_words(deck_name, field_name):
    if mw is None or mw.col is None:
        return

    col = mw.col
    young_ids = col.find_cards(f'deck:"{deck_name}" is:review prop:ivl<21')
    return get_field_from_ids(young_ids, field_name)


def get_tokens(sentence, mecab):
    annotated = AnnotatedText(sentence)
    tokens = mecab.translate(annotated.plain)
    return tokens


def get_mature_words(deck_name, field_name):
    if mw is None or mw.col is None:
        return

    col = mw.col
    mature_ids = col.find_cards(f'deck:"{deck_name}" is:review prop:ivl>=21')
    return get_field_from_ids(mature_ids, field_name)


def is_japanese(text):
    # Japanese Unicode ranges:
    # Hiragana: U+3040 - U+309F
    # Katakana: U+30A0 - U+30FF
    # Kanji (CJK Unified Ideographs): U+4E00 - U+9FAF
    japanese_pattern = re.compile(r"[\u3040-\u309F\u30A0-\u30FF\u4E00-\u9FAF]+")
    return bool(japanese_pattern.search(text))
