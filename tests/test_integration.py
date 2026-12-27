"""Exercise both reorder commands against disposable Anki collections."""

from __future__ import annotations

from copy import deepcopy

import pytest

from src import get_diff


MINING_FIELDS = ("Word", "Sentence", *get_diff.SENTENCE_OUTPUT_FIELDS)
KANJI_FIELDS = ("Kanji", "Keyword", "Frequency")
STORY_FIELDS = (*KANJI_FIELDS, "KoohiStory1", "KoohiStory2")


def add_note(col, deck, fields, values, fronts=None):
    name = "/".join(fields)
    model = col.models.by_name(name)
    if model is None:
        model = col.models.new(name)
        for field in fields:
            col.models.add_field(model, col.models.new_field(field))
        for field in fronts or fields[:1]:
            template = col.models.new_template(field)
            template["qfmt"] = "{{" + field + "}}"
            template["afmt"] = "{{FrontSide}}"
            col.models.add_template(model, template)
        col.models.add(model)
    note = col.new_note(model)
    for field, value in values.items():
        note[field] = value
    col.add_note(note, deck)
    return note


def card_snapshot(col, cid):
    card = col.get_card(cid)._to_backend_card()
    card.ClearField("mtime_secs")
    card.ClearField("usn")
    return card


@pytest.mark.parametrize("fsrs", [False, True])
def test_sentence_reorder_preserves_history_and_undoes_comment(collection, controller, fsrs):
    col = collection
    mining = col.decks.id("Mining")
    child = col.decks.id("Mining::Child")
    elsewhere = col.decks.id("Elsewhere")
    col.set_config("fsrs", fsrs)
    assert col.decks.get_deck_configs_for_update(mining).fsrs == fsrs

    learned = add_note(col, child, MINING_FIELDS, {"Word": "犬", "Sentence": "犬"})
    col.decks.select(child)
    review = col.sched.getCard()
    assert review.id == learned.cards()[0].id
    col.sched.answerCard(review, 4)
    review = col.get_card(review.id)
    assert review.type == 2
    assert (review.memory_state is not None) == fsrs
    review.ivl = 21
    col.update_card(review)

    young_note = add_note(col, mining, MINING_FIELDS, {"Word": "猫", "Sentence": "猫"})
    young = young_note.cards()[0]
    young.type = young.queue = 2
    young.ivl = 20
    col.update_card(young)
    outside = add_note(col, elsewhere, MINING_FIELDS, {"Word": "走る", "Sentence": "走る"})
    outside_card = outside.cards()[0]
    outside_card.type = outside_card.queue = 2
    outside_card.ivl = 30
    col.update_card(outside_card)

    note = add_note(
        col,
        child,
        MINING_FIELDS,
        {"Word": "犬", "Sentence": "犬[いぬ]と<ruby>猫<rt>ねこ</rt></ruby>が走る。", "Comment": "original"},
    )
    new_card = note.cards()[0]
    original_new = card_snapshot(col, new_card.id)
    old_review = card_snapshot(col, review.id)
    revlog = col.db.all("SELECT * FROM revlog")
    presets = col.decks.all_config()
    assert revlog
    assert get_diff.get_mature_words("Mining", "Word") == ["犬"]
    assert get_diff.get_young_words("Mining", "Word") == ["猫"]

    def reorder():
        get_diff.calculate_notes_difficulties("Mining", "Sentence", ["犬"], ["猫"])

    reorder()
    updated = col.get_note(note.id)
    assert card_snapshot(col, new_card.id).due == 13_013
    assert updated["Comment"] == "13013"
    assert updated["am-unknown-morphs"] == "が, と, 走る"
    assert "犬[いぬ]" in updated["am-highlighted"]
    assert "<ruby>猫<rt>ねこ</rt></ruby>" in updated["am-highlighted"]
    assert col.get_note(outside.id)["Comment"] == ""
    assert card_snapshot(col, review.id) == old_review
    assert col.db.all("SELECT * FROM revlog") == revlog
    assert col.decks.all_config() == presets
    assert col.decks.get_deck_configs_for_update(mining).fsrs == fsrs

    undo_step = col.undo_status().last_step
    reorder()
    assert col.undo_status().last_step == undo_step
    col.undo()
    assert col.get_note(note.id)["Comment"] == "original"
    assert card_snapshot(col, new_card.id) == original_new
    col.redo()
    assert col.get_note(note.id)["Comment"] == "13013"


def test_word_frequency_uses_sentence_headwords_and_preserves_fields(collection, controller):
    col = collection
    deck = col.decks.id("Mining")
    child = col.decks.id("Mining::Child")
    elsewhere = col.decks.id("Elsewhere")
    fields = ("Target", "Text", *get_diff.SENTENCE_OUTPUT_FIELDS)

    def add(did, word, sentence):
        return add_note(col, did, fields, {"Target": word, "Text": sentence}, ("Target", "Text"))

    unseen = add(deck, "鳥", "犬小屋")
    cat = add(deck, "猫", "猫")
    dog = add(child, " <b>犬</b>[いぬ] ", "犬[いぬ]と<ruby>犬<rt>いぬ</rt></ruby>")
    eat = add(deck, "食[た]べる", "食べた。")
    learned = add(child, "別", "食べます。食べた。")
    outside = add(elsewhere, "鳥", "鳥、鳥、鳥、鳥")
    col.set_deck([cat.cards()[1].id], elsewhere)
    col.sched.suspend_cards([unseen.cards()[1].id])
    col.sched.bury_cards([dog.cards()[1].id])
    for card in learned.cards():
        card.type = card.queue = 2
        card.ivl = 21
        col.update_card(card)
    notes = (unseen, cat, dog, eat, learned, outside)
    before = {card.id: card_snapshot(col, card.id) for note in notes for card in note.cards()}
    args = ("Mining", "Text", ["別"], [])
    options = dict(sentence_sort="word_frequency", word_field="Target")
    step = col.undo_status().last_step
    difficulty = get_diff.plan_sentences(*args)
    plan = get_diff.plan_sentences(*args, **options)
    assert plan.fields == difficulty.fields
    assert not difficulty.missing_words
    assert plan.missing_words == [("犬小屋", 1)]
    assert col.undo_status().last_step == step
    assert [(p.word, p.frequency, p.after) for p in plan.positions] == [
        ("食べる", 3, 1), ("食べる", 3, 1), ("犬", 2, 2), ("猫", 1, 3), ("鳥", 0, 4),
    ]
    get_diff.apply_plan(col, "Sort sentences", plan)
    expected = deepcopy(before)
    for card in eat.cards():
        expected[card.id].due = 1
    expected[dog.cards()[0].id].due = 2
    expected[cat.cards()[0].id].due = 3
    expected[unseen.cards()[0].id].due = 4
    assert {cid: card_snapshot(col, cid) for cid in before} == expected
    assert col.get_note(eat.id)["am-all-morphs"] == "食べる, た, 。"
    assert col.get_note(eat.id)["Comment"] == "1001"
    assert col.get_note(outside.id).fields == outside.fields
    repeated = get_diff.plan_sentences(*args, **options)
    assert not repeated.positions and not repeated.fields
    assert repeated.missing_words == plan.missing_words
    back = get_diff.plan_sentences(*args)
    assert not back.fields and back.positions
    col.undo()
    assert {cid: card_snapshot(col, cid) for cid in before} == before
    assert all(col.get_note(note.id).fields == note.fields for note in notes)


def test_frequency_counts_duplicate_sentences_once_but_keeps_repeated_words(collection, controller):
    col = collection
    deck = col.decks.id("Mining")
    child = col.decks.id("Mining::Child")
    sentence = "犬、犬、犬、猫、猫、鳥。"
    dog = add_note(col, deck, MINING_FIELDS, {"Word": "犬", "Sentence": sentence})
    bird = add_note(col, child, MINING_FIELDS, {"Word": "鳥", "Sentence": sentence})
    marked = add_note(col, child, MINING_FIELDS, {
        "Word": "山", "Sentence": " 犬[いぬ]、<b>犬</b>、犬、<ruby>猫<rt>ねこ</rt></ruby>、猫、鳥。 ",
    })
    other = add_note(col, deck, MINING_FIELDS, {"Word": "川", "Sentence": "鳥、鳥、鳥。"})
    for note in (marked, other):
        card = note.cards()[0]
        card.type = card.queue = 2
        col.update_card(card)
    args = ("Mining", "Sentence", [], [])
    plan = get_diff.plan_sentences(*args, sentence_sort="word_frequency")
    assert plan.fields == get_diff.plan_sentences(*args).fields
    assert [(p.word, p.frequency, p.after) for p in plan.positions] == [("鳥", 4, 1), ("犬", 3, 2)]
    assert plan.missing_words == [("猫", 2)]
    get_diff.apply_plan(col, "Sort sentences", plan)
    assert [note.cards()[0].due for note in (bird, dog)] == [1, 2]
    assert "犬[いぬ]" in col.get_note(marked.id)["am-highlighted"]
    repeated = get_diff.plan_sentences(*args, sentence_sort="word_frequency")
    assert not repeated.positions and not repeated.fields
    assert repeated.missing_words == plan.missing_words
    col.undo()
    assert [note.cards()[0].due for note in (bird, dog)] == [2, 1]
    assert all(col.get_note(n.id).fields == n.fields for n in (dog, bird, marked, other))


def test_frequency_keeps_distinct_sentences_with_identical_headwords(collection, controller):
    deck = collection.decks.id("Mining")
    add_note(collection, deck, MINING_FIELDS, {"Word": "犬", "Sentence": "走る。"})
    add_note(collection, deck, MINING_FIELDS, {"Word": "猫", "Sentence": "走れ。"})
    plan = get_diff.plan_sentences("Mining", "Sentence", [], [], sentence_sort="word_frequency")
    assert plan.missing_words == [("走る", 2)]


@pytest.mark.parametrize("names, single, unknowns", [
    (False, "off", {"あ", "くい", "人", "和栗", "東京", "薫子"}),
    (True, "off", {"あ", "くい", "人", "東京"}),
    (False, "kana", {"人", "和栗", "東京", "薫子"}),
    (True, "kana", {"人", "東京"}),
    (True, "all", {"東京"}),
])
def test_morph_filters_on_unknowns_and_suggestions(collection, controller, names, single, unknowns):
    col = collection
    deck = col.decks.id("Mining")
    note = add_note(col, deck, MINING_FIELDS, {
        "Word": "犬", "Sentence": "和栗薫子、く、あ、人、東京", "Comment": "original",
    })
    args = ("Mining", "Sentence", [], [])
    filters = get_diff.MorphFilters(ignore_names=names, single_character_filter=single)
    difficulty = get_diff.plan_sentences(*args, filters=filters)
    frequency = get_diff.plan_sentences(*args, sentence_sort="word_frequency", filters=filters)
    assert frequency.fields == difficulty.fields
    assert frequency.missing_words == [(word, 1) for word in sorted(unknowns)]
    get_diff.apply_plan(col, "Sort sentences", difficulty)
    saved = col.get_note(note.id)
    assert set(saved["am-unknown-morphs"].split(", ")) == unknowns
    assert saved["am-highlighted"].count('morph-status="unknown"') == len(unknowns)
    assert saved["am-all-morphs"] == "和栗, 薫子, 、, くい, 、, あ, 、, 人, 、, 東京"
    assert saved["Sentence"] == note["Sentence"]
    assert saved.cards()[0].due == int(saved["Comment"])
    col.undo()
    assert col.get_note(note.id).fields == note.fields


def test_morph_filters_preserve_existing_target_frequencies(collection, controller):
    deck = collection.decks.id("Mining")
    add_note(collection, deck, MINING_FIELDS, {"Word": "人", "Sentence": "和栗、和栗、人"})
    add_note(collection, deck, MINING_FIELDS, {"Word": "和栗", "Sentence": "あ"})
    args = ("Mining", "Sentence", [], [])
    original = get_diff.plan_sentences(*args, sentence_sort="word_frequency")
    filtered = get_diff.plan_sentences(
        *args, sentence_sort="word_frequency", filters=get_diff.MorphFilters(True, "all")
    )
    assert filtered.positions == original.positions
    assert [(p.word, p.frequency) for p in filtered.positions] == [("和栗", 2), ("人", 1)]
    assert original.missing_words == [("あ", 1)]
    assert not filtered.missing_words


def test_invalid_morph_filters_are_rejected():
    with pytest.raises(ValueError, match="ignore_names"):
        get_diff.MorphFilters(ignore_names="false")
    with pytest.raises(ValueError, match="single_character_filter"):
        get_diff.MorphFilters(single_character_filter="invalid")


def test_missing_words_exclude_all_scoped_targets_and_grammar(collection, controller):
    col = collection
    deck = col.decks.id("Mining")
    child = col.decks.id("Mining::Child")
    add_note(col, deck, MINING_FIELDS, {
        "Word": "犬[いぬ]", "Sentence": "犬と猫を見た。鳥も見ます！魚、猫、ABC、123",
    }, ("Word", "Sentence"))
    review = add_note(col, child, MINING_FIELDS, {
        "Word": "<ruby>猫<rt>ねこ</rt></ruby>", "Sentence": "山、山、山、川",
    }).cards()[0]
    review.type = review.queue = 2
    col.update_card(review)
    suspended = add_note(col, child, MINING_FIELDS, {"Word": "鳥", "Sentence": "川"})
    buried = add_note(col, child, MINING_FIELDS, {"Word": "魚", "Sentence": "海"})
    col.sched.suspend_cards(suspended.card_ids())
    col.sched.bury_cards(buried.card_ids())
    add_note(col, col.decks.id("Other"), MINING_FIELDS, {"Word": "見る", "Sentence": "月、月"})
    plan = get_diff.plan_sentences("Mining", "Sentence", [], [], sentence_sort="word_frequency")
    assert plan.missing_words == [("山", 3), ("川", 2), ("見る", 2), ("海", 1)]


@pytest.mark.parametrize("aru", ["有る", "在る"])
def test_missing_words_recognize_kana_and_kanji_dictionary_forms(collection, controller, aru):
    col = collection
    deck = col.decks.id("Mining")
    child = col.decks.id("Mining::Child")
    add_note(col, deck, MINING_FIELDS, {
        "Word": aru, "Sentence": "ある、できる、くる、ー、ーー、コーヒー",
    })
    add_note(col, child, MINING_FIELDS, {
        "Word": "<b>出来[でき]る</b>", "Sentence": "あった。できた。きた。",
    })
    suspended = add_note(col, child, MINING_FIELDS, {"Word": "来る", "Sentence": "見た。"})
    col.sched.suspend_cards(suspended.card_ids())
    add_note(col, deck, MINING_FIELDS, {"Word": "みる", "Sentence": "箸"})
    add_note(col, deck, MINING_FIELDS, {"Word": "橋", "Sentence": "コーヒー"})

    plan = get_diff.plan_sentences("Mining", "Sentence", [], [], sentence_sort="word_frequency")
    assert plan.missing_words == [("コーヒー", 2), ("箸", 1)]


def test_frequency_order_and_report_use_the_same_spelling_matches(collection, controller):
    col = collection
    deck = col.decks.id("Mining")
    notes = [
        add_note(col, deck, MINING_FIELDS, {"Word": word, "Sentence": sentence})
        for word, sentence in (
            ("やすい", "安かった。"),
            ("&nbsp;ﾈｺ&nbsp;", "ねこ、猫"),
            ("<b>泳[およ]ぐ</b>", "およいだ。泳ぐ。およぐ。"),
        )
    ]
    for due, note in enumerate(notes, 10):
        card = note.cards()[0]
        card.due = due
        col.update_card(card)
    before = {note.id: card_snapshot(col, note.cards()[0].id) for note in notes}
    args = ("Mining", "Sentence", [], [])
    plan = get_diff.plan_sentences(*args, sentence_sort="word_frequency")
    assert plan.fields == get_diff.plan_sentences(*args).fields
    assert not plan.missing_words
    assert [(p.word, p.frequency, p.after) for p in plan.positions] == [
        ("泳ぐ", 3, 1), ("ネコ", 2, 2), ("やすい", 1, 3),
    ]
    get_diff.apply_plan(col, "Sort sentences", plan)
    assert [note.cards()[0].due for note in notes] == [3, 2, 1]
    repeat = get_diff.plan_sentences(*args, sentence_sort="word_frequency")
    assert not repeat.positions and not repeat.fields and not repeat.missing_words
    col.undo()
    assert {note.id: card_snapshot(col, note.cards()[0].id) for note in notes} == before


def test_frequency_exact_matches_and_ambiguous_readings(controller):
    from collections import Counter
    from src.mecab_controller.basic_types import PartOfSpeech

    noun = PartOfSpeech.noun
    occurrences = Counter({
        ("橋", noun): 2, ("箸", noun): 3, ("はし", noun): 4,
        ("は", PartOfSpeech.particle): 5,
    })
    counts, missing = get_diff._word_frequencies(occurrences, {"橋", "葉"}, controller)
    assert counts == {"橋": 6}
    assert missing == [("箸", 3)]

    counts, missing = get_diff._word_frequencies(occurrences, {"橋", "箸"}, controller)
    assert counts == {"橋": 2, "箸": 3}
    assert not missing

    counts, missing = get_diff._word_frequencies(occurrences, {"橋", "箸", "はし"}, controller)
    assert counts == {"橋": 2, "箸": 3, "はし": 4}
    assert not missing


def test_yomitan_readings_in_frequency_order_and_report(collection, controller):
    deck = collection.decks.id("Mining")
    fields = (*MINING_FIELDS, "WordReading", "WordReadingHiragana")
    notes = []
    for word, reading, hiragana, sentence in (
        ("君", "君[きみ]", "くん", "田中くん、田中くん、よく、なん、ただ"),
        ("良く", "良[よ]く", "", "あなた"),
        ("何", "", "なん", ""),
        ("只", "<ruby>只<rt>ただ</rt></ruby>", "", ""),
    ):
        note = add_note(collection, deck, fields, {
            "Word": word, "WordReading": reading, "WordReadingHiragana": hiragana, "Sentence": sentence,
        })
        card = note.cards()[0]
        card.due = 100
        collection.update_card(card)
        notes.append(note)
    args = ("Mining", "Sentence", [], [])
    options = dict(sentence_sort="word_frequency", filters=get_diff.MorphFilters(ignore_names=True))
    plan = get_diff.plan_sentences(*args, **options)
    assert [(p.word, p.frequency) for p in plan.positions] == [("君", 2), ("何", 1), ("只", 1), ("良く", 1)]
    assert plan.missing_words == [("あなた", 1)]
    get_diff.apply_plan(collection, "Sort sentences", plan)
    for note in notes:
        saved = collection.get_note(note.id)
        assert saved.fields[-2:] == note.fields[-2:]
    assert not get_diff.plan_sentences(*args, **options).positions
    collection.undo()
    assert all(n.cards()[0].due == 100 for n in notes)


def test_secondary_readings_only_screen_whole_word_suggestions(controller):
    from collections import Counter
    from src.mecab_controller.basic_types import PartOfSpeech

    noun = PartOfSpeech.noun
    occurrences = Counter({("くん", noun): 8, ("なん", noun): 6, ("あか", noun): 2, ("君", noun): 1})
    counts, missing = get_diff._word_frequencies(
        occurrences, {"君", "何", "赤猫"}, controller, note_readings={"君": {"キミ"}, "何": {"ナニ"}},
    )
    assert counts == {"君": 1}
    assert missing == [("あか", 2)]


def test_missing_words_limit_and_tie_order(collection, controller):
    col = collection
    words = "犬猫鳥魚山川空海花木雨雪月風星"
    add_note(col, col.decks.id("Mining"), MINING_FIELDS, {
        "Word": "犬", "Sentence": "、".join(words) + "、鳥、できる、できる、できる",
    })
    add_note(col, col.decks.id("Mining"), MINING_FIELDS, {"Word": "出来る"})
    plan = get_diff.plan_sentences("Mining", "Sentence", [], [], sentence_sort="word_frequency")
    tied = sorted(set(words) - {"犬", "鳥"})
    assert plan.missing_words == [("鳥", 2)] + [(word, 1) for word in tied[:9]]


def test_word_frequency_breaks_ties_by_word_then_note_id(collection, controller):
    from anki.deck_config_pb2 import DeckConfig

    col = collection
    deck = col.decks.id("Mining")
    config = col.decks.config_dict_for_deck_id(deck)
    config["newGatherPriority"] = DeckConfig.Config.NEW_CARD_GATHER_PRIORITY_LOWEST_POSITION
    config["newSortOrder"] = DeckConfig.Config.NEW_CARD_SORT_ORDER_NO_SORT
    col.decks.update_config(config)
    col.decks.select(deck)
    notes = [
        add_note(col, deck, MINING_FIELDS, {"Word": word, "Sentence": sentence})
        for word, sentence in (("猫", "犬"), ("犬", "猫"), ("犬", ""))
    ]
    plan = get_diff.plan_sentences("Mining", "Sentence", [], [], sentence_sort="word_frequency")
    assert not plan.missing_words
    get_diff.apply_plan(col, "Sort sentences", plan)
    assert [note.cards()[0].due for note in notes] == [3, 1, 2]
    queued = col.sched.get_queued_cards(fetch_limit=3)
    assert [entry.card.id for entry in queued.cards] == [notes[i].cards()[0].id for i in (1, 2, 0)]


def test_invalid_sentence_sort_or_missing_target_aborts_before_writes(collection, controller):
    col = collection
    deck = col.decks.id("Mining")
    note = add_note(col, deck, MINING_FIELDS[1:], {"Sentence": "犬"})
    step = col.undo_status().last_step
    args = ("Mining", "Sentence", [], [])
    with pytest.raises(ValueError, match="sentence_sort"):
        get_diff.plan_sentences(*args, sentence_sort="invalid")
    with pytest.raises(ValueError, match="generated field"):
        get_diff.plan_sentences(*args, sentence_sort="word_frequency", word_field="Comment")
    with pytest.raises(ValueError, match=f"Note {note.id} .*'Word'"):
        get_diff.plan_sentences(*args, sentence_sort="word_frequency")
    assert get_diff.plan_sentences(*args).fields
    assert col.get_note(note.id).fields == note.fields
    assert col.undo_status().last_step == step


def test_generate_furigana_changes_only_highlighting_and_undoes(collection, controller):
    col = collection
    deck = col.decks.id("Mining")
    source = "犬を何<b>度</b>か見た。"
    note = add_note(col, deck, MINING_FIELDS, {"Word": "犬", "Sentence": source})
    model = note.note_type()
    model["tmpls"][0]["afmt"] = "{{am-highlighted}}"
    col.models.save(model)
    args = ("Mining", "Sentence", ["犬"], [])
    original = get_diff.plan_sentences(*args)
    get_diff.apply_plan(col, "Sort", original)
    before = col.get_note(note.id).fields
    card = card_snapshot(col, note.cards()[0].id)
    plan = get_diff.plan_sentences(*args, generate_furigana=True)
    assert not plan.positions and [c.name for c in plan.fields] == ["am-highlighted"]
    assert col.get_note(note.id).fields == before
    get_diff.apply_plan(col, "Sort", plan)
    saved = col.get_note(note.id)
    assert saved["Sentence"] == source
    answer = saved.cards()[0].answer()
    assert "<ruby>犬<rt>いぬ</rt></ruby>" in answer
    assert "<ruby>何<b>度</b><rt>なんど</rt></ruby>か" in answer
    assert card_snapshot(col, note.cards()[0].id) == card
    repeated = get_diff.plan_sentences(*args, generate_furigana=True)
    assert not repeated.fields and not repeated.positions
    col.undo()
    assert col.get_note(note.id).fields == before


def test_mature_kanji_spelling_matches_kana_sentence(collection, controller):
    col = collection
    deck = col.decks.id("Mining")
    learned = add_note(col, deck, MINING_FIELDS, {"Word": "全て", "Sentence": "全て"})
    review = learned.cards()[0]
    review.type = review.queue = 2
    review.ivl = 21
    col.update_card(review)
    review_before = card_snapshot(col, review.id)
    note = add_note(col, deck, MINING_FIELDS, {"Word": "候補", "Sentence": "すべて"})

    get_diff.calculate_notes_difficulties(
        "Mining", "Sentence",
        get_diff.get_mature_words("Mining", "Word"),
        get_diff.get_young_words("Mining", "Word"),
    )

    saved = col.get_note(note.id)
    assert saved["Comment"] == "0"
    assert saved["am-highlighted"] == '<span morph-status="known">すべて</span>'
    assert saved["am-all-morphs"] == "すべて"
    assert saved["am-unknown-morphs"] == ""
    assert saved.cards()[0].due == 0
    assert card_snapshot(col, review.id) == review_before


def test_kanji_counts_unique_source_notes_and_scopes_new_cards(collection):
    col = collection
    mining = col.decks.id("Mining")
    mining_child = col.decks.id("Mining::Child")
    kanji = col.decks.id("Kanji")
    kanji_child = col.decks.id("Kanji::Child")
    elsewhere = col.decks.id("Elsewhere")

    source = add_note(
        col, mining, ("Word", "Back"), {"Word": "日本本", "Back": "source"}, ("Word", "Back")
    )
    col.set_deck([source.cards()[1].id], mining_child)
    add_note(col, mining_child, ("Word",), {"Word": "日本本木月犬"})
    add_note(col, elsewhere, ("Word",), {"Word": "日日日日猫"})
    add_note(col, elsewhere, ("Kanji",), {"Kanji": "犬"})

    book = add_note(col, kanji_child, KANJI_FIELDS, {"Kanji": "本", "Keyword": "book"}, ("Kanji", "Keyword"))
    sun = add_note(col, kanji, KANJI_FIELDS, {"Kanji": "日", "Keyword": "sun"})
    tree = add_note(col, kanji, KANJI_FIELDS, {"Kanji": "木", "Keyword": "tree"})
    moon = add_note(col, kanji, KANJI_FIELDS, {"Kanji": "月", "Keyword": "moon"})
    in_scope, sibling = book.cards()
    col.set_deck([sibling.id], elsewhere)
    suspended = [card.id for card in tree.cards()]
    buried = [card.id for card in moon.cards()]
    col.sched.suspend_cards(suspended)
    col.sched.bury_cards(buried)
    unchanged = {cid: card_snapshot(col, cid) for cid in [sibling.id, *suspended, *buried]}
    original = card_snapshot(col, in_scope.id)

    from anki.deck_config_pb2 import DeckConfig

    config = col.decks.config_dict_for_deck_id(kanji)
    config["newGatherPriority"] = DeckConfig.Config.NEW_CARD_GATHER_PRIORITY_LOWEST_POSITION
    config["newSortOrder"] = DeckConfig.Config.NEW_CARD_SORT_ORDER_NO_SORT
    col.decks.update_config(config)
    col.decks.select(kanji)

    ranks = get_diff.sort_kanji_deck_by_mining_freq("Mining", "Word", "Kanji", "Kanji")
    assert ranks == [("本", 4), ("日", 2)]
    assert col.get_note(book.id)["Frequency"] == "4"
    assert col.get_note(book.id)["Keyword"] == "book"
    assert col.get_note(sun.id)["Frequency"] == "2"
    assert col.get_card(in_scope.id).due == 1
    assert col.get_card(sun.cards()[0].id).due == 2
    queued = col.sched.get_queued_cards(fetch_limit=2)
    assert [entry.card.id for entry in queued.cards] == [in_scope.id, sun.cards()[0].id]
    assert {cid: card_snapshot(col, cid) for cid in unchanged} == unchanged
    plan, _ = get_diff.plan_kanji("Mining", "Word", "Kanji", "Kanji")
    assert not plan.fields and not plan.positions
    assert plan.missing_kanji == [("犬", 1)]

    col.undo()
    assert col.get_note(book.id)["Frequency"] == ""
    assert card_snapshot(col, in_scope.id) == original


def test_missing_kanji_in_empty_deck_are_complete_and_count_visible_text_once_per_note(collection):
    col = collection
    mining = col.decks.id("Mining::Child")
    col.decks.id("Kanji")
    singles = "一二三四五六七八九十百千〇𠮷"
    term = f'<b title="偽">{singles}</b>犬[いぬ]犬かな々123[sound:猫.mp3]&#x5c71;'
    add_note(col, mining, ("Term", "Back"), {"Term": term, "Back": "海"}, ("Term", "Back"))
    add_note(col, mining, ("Term",), {"Term": "山犬"})
    before = col.undo_status().last_step
    plan, ranks = get_diff.plan_kanji("Mining", "Term", "Kanji", "Character")
    assert not ranks and not plan.positions and not plan.fields
    assert plan.has_frequency_report
    assert plan.missing_kanji == [("犬", 3), ("山", 2)] + [(c, 1) for c in sorted(singles)]
    get_diff.apply_plan(col, "Sort kanji", plan)
    assert col.undo_status().last_step == before


def test_missing_kanji_all_covered_without_new_cards(collection):
    col = collection
    add_note(col, col.decks.id("Mining"), ("Word",), {"Word": "犬と猫"})
    for queue, value in [(1, "犬"), (2, "<b>猫</b>")]:
        note = add_note(col, col.decks.id("Kanji::Child"), ("Character",), {"Character": value})
        card = note.cards()[0]
        card.queue = card.type = queue
        col.update_card(card)
    plan, ranks = get_diff.plan_kanji("Mining", "Word", "Kanji", "Character")
    assert plan.has_frequency_report and plan.missing_kanji == []
    assert not ranks and not plan.positions and not plan.fields


def test_stories_share_preview_undo_and_preserve_existing_text(collection, tmp_path, monkeypatch):
    from src import stories

    table = tmp_path / "stories.csv"
    table.write_text(
        '日;day;"Sun" & sky;primitive;First <story>;Second story\n'
        '月;moon;Moon story;;;First available\n'
        '木;tree;Tree story;;Tree example\n'
        '犬;dog;;;Dog example\n',
        encoding="utf-8-sig",
    )
    monkeypatch.setattr(stories, "STORIES_PATH", table)
    col = collection
    mining = col.decks.id("Mining")
    deck = col.decks.id("Kanji::Child")
    add_note(col, mining, ("Word",), {"Word": "日月"})
    sun = add_note(col, deck, STORY_FIELDS, {"Kanji": "日", "KoohiStory1": "<br>"})
    moon = add_note(col, deck, STORY_FIELDS, {"Kanji": "月", "KoohiStory2": "Mine"})
    tree = add_note(col, deck, STORY_FIELDS, {"Kanji": "木", "KoohiStory1": "Custom"})
    second_only = add_note(col, deck, (*KANJI_FIELDS, "KoohiStory2"), {"Kanji": "月"})
    dog = add_note(col, deck, STORY_FIELDS, {"Kanji": "犬"})
    missing = add_note(col, deck, STORY_FIELDS, {"Kanji": "本"})
    outside = add_note(col, col.decks.id("Other"), STORY_FIELDS, {"Kanji": "日"})
    before = col.undo_status().last_step
    plan, _ = get_diff.plan_kanji("Mining", "Word", "Kanji", "Kanji")
    assert col.undo_status().last_step == before
    assert col.get_note(sun.id)["KoohiStory1"] == "<br>"
    assert (sun.id, "KoohiStory1", "<br>", '"Sun" &amp; sky') in plan.fields
    assert (sun.id, "KoohiStory2", "", "First &lt;story&gt;") in plan.fields
    assert (tree.id, "KoohiStory2", "", "Tree example") in plan.fields
    get_diff.apply_plan(col, "Sort kanji", plan)
    assert col.get_note(moon.id)["KoohiStory1"] == "Moon story"
    assert col.get_note(moon.id)["KoohiStory2"] == "Mine"
    assert col.get_note(tree.id)["KoohiStory1"] == "Custom"
    assert col.get_note(tree.id)["KoohiStory2"] == "Tree example"
    assert col.get_note(second_only.id)["KoohiStory2"] == "First available"
    assert col.get_note(dog.id)["KoohiStory1"] == ""
    assert col.get_note(dog.id)["KoohiStory2"] == "Dog example"
    for note in (missing, outside):
        assert col.get_note(note.id)["KoohiStory1"] == col.get_note(note.id)["KoohiStory2"] == ""

    repeated, _ = get_diff.plan_kanji("Mining", "Word", "Kanji", "Kanji")
    assert not repeated.fields and not repeated.positions
    col.undo()
    for note in (sun, moon, tree, second_only, dog, missing):
        assert col.get_note(note.id).fields == note.fields


@pytest.mark.parametrize("rtk,koohii", [
    ("KoohiStory1", "KoohiStory2"),
    ("KoohiiStory1", "Koohii Story 2"),
    ("Koohi Story 1", "KoohiiStory2"),
    ("Koohii Story 1", "Koohi Story 2"),
])
def test_stories_on_review_only_deck_preserve_schedule(collection, rtk, koohii):
    col = collection
    col.decks.id("Mining")
    deck = col.decks.id("Kanji")
    note = add_note(col, deck, (*KANJI_FIELDS, rtk, koohii), {"Kanji": "犬", "Frequency": "42"})
    card = note.cards()[0]
    card.type = card.queue = 2
    card.ivl = 21
    col.update_card(card)
    before = card_snapshot(col, card.id)
    plan, ranks = get_diff.plan_kanji("Mining", "Word", "Kanji", "Kanji")
    assert not plan.positions and not ranks
    assert [change.name for change in plan.fields] == [rtk, koohii]
    get_diff.apply_plan(col, "Sort kanji", plan)
    saved = col.get_note(note.id)
    assert saved[rtk] and saved[koohii].startswith("1) ")
    assert saved["Frequency"] == "42"
    assert card_snapshot(col, card.id) == before
    col.undo()
    assert col.get_note(note.id).fields == note.fields


def test_story_aliases_do_not_duplicate_writes_or_allow_input_collisions(collection):
    col = collection
    col.decks.id("Mining")
    deck = col.decks.id("Kanji")
    fields = (*STORY_FIELDS, "KoohiiStory1", "Koohii Story 2")
    note = add_note(col, deck, fields, {"Kanji": "犬", "KoohiStory1": "Custom"})
    with pytest.raises(ValueError, match="output field"):
        get_diff.plan_kanji("Mining", "Word", "Kanji", "Koohii Story 2")
    get_diff.sort_kanji_deck_by_mining_freq("Mining", "Word", "Kanji", "Kanji")
    saved = col.get_note(note.id)
    assert saved["KoohiStory1"] == "Custom" and saved["KoohiStory2"]
    assert saved["KoohiiStory1"] == saved["Koohii Story 2"] == ""


def test_old_imports_are_formatted_only_on_exact_match_and_undo(collection, tmp_path, monkeypatch):
    from src import stories

    table = tmp_path / "stories.csv"
    table.write_text(
        "足;leg;_Mouth_ & _mending_;;1) [[a_b](https://example.org/a_b)] **leg**\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(stories, "STORIES_PATH", table)
    col = collection
    col.decks.id("Mining")
    deck = col.decks.id("Kanji")
    args = ("Mining", "Word", "Kanji", "Kanji")
    fields = (*KANJI_FIELDS, "My RTK", "My Koohii")
    config = {"rtk_story_field": "My RTK", "koohii_story_field": "My Koohii"}
    legacy = {"Kanji": "足", "My RTK": "_Mouth_ &amp; _mending_",
              "My Koohii": "1) [[a_b](https://example.org/a_b)] **leg**"}
    original = add_note(col, deck, fields, legacy)
    edited = add_note(col, deck, fields, legacy | {"My Koohii": legacy["My Koohii"] + "!"})
    model = original.note_type()
    model["tmpls"][0]["afmt"] = "{{My RTK}}<br>{{My Koohii}}"
    col.models.save(model)
    disabled = config | {"stories_enabled": False}
    plan, _ = get_diff.plan_kanji(*args, story_config=disabled)
    assert all(change.name == "Frequency" for change in plan.fields)
    plan, _ = get_diff.plan_kanji(*args, story_config=config)
    assert col.get_note(original.id).fields == original.fields
    assert (original.id, "My RTK", legacy["My RTK"], "<em>Mouth</em> &amp; <em>mending</em>") in plan.fields
    get_diff.apply_plan(col, "Sort kanji", plan)
    answer = col.get_note(original.id).cards()[0].answer()
    assert "<em>Mouth</em> &amp; <em>mending</em>" in answer
    assert '<a href="https://example.org/a_b">a_b</a> <strong>leg</strong>' in answer
    assert col.get_note(edited.id)["My Koohii"] == edited["My Koohii"]
    assert col.get_note(edited.id)["My RTK"] == col.get_note(original.id)["My RTK"]
    repeated, _ = get_diff.plan_kanji(*args, story_config=config)
    assert not repeated.fields and not repeated.positions
    col.undo()
    for note in (original, edited):
        assert col.get_note(note.id).fields == note.fields


def test_custom_story_fields_are_exact_and_independent(collection):
    col = collection
    col.decks.id("Mining")
    deck = col.decks.id("Kanji::Child")
    fields = (*STORY_FIELDS, "Book story", "Community story")
    note = add_note(col, deck, fields, {"Kanji": "犬", "Community story": "My own"})
    other = add_note(col, deck, STORY_FIELDS, {"Kanji": "犬"})
    config = {"rtk_story_field": "Book story", "koohii_story_field": "Community story"}
    args = ("Mining", "Word", "Kanji", "Kanji")
    plan, _ = get_diff.plan_kanji(*args, story_config=config)
    get_diff.apply_plan(col, "Sort kanji", plan)
    saved = col.get_note(note.id)
    assert saved["Book story"] and saved["Community story"] == "My own"
    for candidate in (saved, col.get_note(other.id)):
        assert candidate["KoohiStory1"] == candidate["KoohiStory2"] == ""
    repeated, _ = get_diff.plan_kanji(*args, story_config=config)
    assert not repeated.fields and not repeated.positions
    col.undo()
    assert col.get_note(note.id).fields == note.fields
    assert col.get_note(other.id).fields == other.fields

    # One explicit selection leaves the other source in automatic mode.
    plan, _ = get_diff.plan_kanji(*args, story_config={"rtk_story_field": "Book story"})
    assert {(c.note_id, c.name) for c in plan.fields if c.name != "Frequency"} == {
        (note.id, "Book story"), (note.id, "KoohiStory2"), (other.id, "KoohiStory2"),
    }


def test_disabling_stories_skips_csv_and_preserves_ranking(collection, monkeypatch):
    col = collection
    mining = col.decks.id("Mining")
    add_note(col, mining, ("Word",), {"Word": "犬犬"})
    deck = col.decks.id("Kanji")
    note = add_note(col, deck, STORY_FIELDS, {"Kanji": "犬"})
    args = ("Mining", "Word", "Kanji", "Kanji")
    enabled, ranks = get_diff.plan_kanji(*args)
    monkeypatch.setattr(get_diff, "load_stories", lambda: pytest.fail("CSV accessed while off"))
    config = {"stories_enabled": False, "rtk_story_field": "KoohiStory1"}
    plan, disabled_ranks = get_diff.plan_kanji(*args, story_config=config)
    assert disabled_ranks == ranks == [("犬", 2)]
    assert plan.positions == enabled.positions
    assert plan.fields == [(note.id, "Frequency", "", "2")]
    get_diff.apply_plan(col, "Sort kanji", plan)
    saved = col.get_note(note.id)
    assert saved["Frequency"] == "2" and saved["KoohiStory1"] == saved["KoohiStory2"] == ""
    col.undo()
    assert col.get_note(note.id).fields == note.fields


@pytest.mark.parametrize("config", [
    {"stories_enabled": "false"},
    {"rtk_story_field": "Extra", "koohii_story_field": "Extra"},
    {"rtk_story_field": "Koohii Story 2"},
    {"rtk_story_field": "Kanji"},
    {"koohii_story_field": "Frequency"},
    {"rtk_story_field": "Keyword"},
    {"koohii_story_field": "Comment"},
    {"rtk_story_field": "Expression", "sentence_field": "Expression"},
])
def test_invalid_story_config_is_rejected_before_planning(collection, config):
    collection.decks.id("Kanji")
    with pytest.raises(ValueError):
        get_diff.plan_kanji("Mining", "Word", "Kanji", "Kanji", story_config=config)


def test_malformed_target_aborts_before_any_write(collection):
    col = collection
    mining = col.decks.id("Mining")
    deck = col.decks.id("Kanji")
    add_note(col, mining, ("Word",), {"Word": "日本"})
    valid = add_note(col, deck, KANJI_FIELDS, {"Kanji": "日"})
    invalid = add_note(col, deck, KANJI_FIELDS, {"Kanji": "日本"})
    original = card_snapshot(col, valid.cards()[0].id)
    undo_step = col.undo_status().last_step

    with pytest.raises(ValueError, match=f"Note {invalid.id} needs a single kanji"):
        get_diff.sort_kanji_deck_by_mining_freq("Mining", "Word", "Kanji", "Kanji")

    assert col.get_note(valid.id)["Frequency"] == ""
    assert card_snapshot(col, valid.cards()[0].id) == original
    assert col.undo_status().last_step == undo_step
    assert get_diff.mw.progress.calls[-1] == ("finish", {})


def test_failed_card_save_rolls_back_note_save(collection, controller, monkeypatch):
    col = collection
    deck = col.decks.id("Mining")
    note = add_note(col, deck, MINING_FIELDS, {"Word": "犬", "Sentence": "犬", "Comment": "original"})
    original = card_snapshot(col, note.cards()[0].id)

    def fail(_cards):
        assert col.get_note(note.id)["Comment"] == "100"
        raise RuntimeError("injected card save failure")

    monkeypatch.setattr(col, "update_cards", fail)
    with pytest.raises(RuntimeError, match="injected card save failure"):
        get_diff.calculate_notes_difficulties("Mining", "Sentence", [], [])

    assert col.get_note(note.id)["Comment"] == "original"
    assert card_snapshot(col, note.cards()[0].id) == original
    assert not col.undo_status().redo
    assert get_diff.mw.progress.calls[-1] == ("finish", {})


def test_filtered_cards_and_filtered_deck_selection(collection, controller):
    col = collection
    mining = col.decks.id("Mining")
    note = add_note(col, mining, MINING_FIELDS, {"Word": "犬", "Sentence": "犬", "Comment": "original"})
    cid = note.cards()[0].id
    filtered = col.sched.get_or_create_filtered_deck(0)
    filtered.name = "Filtered"
    del filtered.config.search_terms[1:]
    filtered.config.search_terms[0].search = "deck:Mining is:new"
    filtered_id = col.sched.add_or_update_filtered_deck(filtered).id
    assert col.get_card(cid).did == filtered_id
    assert col.get_card(cid).odid == mining
    original = card_snapshot(col, cid)

    get_diff.calculate_notes_difficulties("Mining", "Sentence", [], [])
    with pytest.raises(ValueError, match="Choose a regular deck"):
        get_diff.calculate_notes_difficulties("Filtered", "Sentence", [], [])

    target = add_note(col, mining, MINING_FIELDS, {"Word": "犬", "Sentence": "犬"})
    plan = get_diff.plan_sentences("Mining", "Sentence", [], [], sentence_sort="word_frequency")
    assert [(p.card_id, p.frequency) for p in plan.positions] == [(target.cards()[0].id, 1)]
    get_diff.apply_plan(col, "Sort sentences", plan)
    assert card_snapshot(col, cid) == original
    assert col.get_note(note.id)["Comment"] == "original"


def test_empty_sentence_scores_zero(collection, controller):
    col = collection
    mining = col.decks.id("Mining")
    note = add_note(col, mining, MINING_FIELDS, {"Word": "犬"})
    cid = note.cards()[0].id
    get_diff.calculate_notes_difficulties("Mining", "Sentence", [], [])
    assert col.get_note(note.id)["Comment"] == "0"
    assert col.get_card(cid).due == 0


def test_missing_mecab_does_not_block_kanji(collection, monkeypatch):
    from src.mecab_controller import basic_mecab_controller

    col = collection
    mining = col.decks.id("Mining")
    kanji = col.decks.id("Kanji")
    add_note(col, mining, MINING_FIELDS, {"Word": "犬", "Sentence": "犬"})
    add_note(col, kanji, (*KANJI_FIELDS, "Examples"), {"Kanji": "犬"})

    def missing(_name):
        raise FileNotFoundError("missing executable")

    monkeypatch.setattr(basic_mecab_controller, "find_executable", missing)
    with pytest.raises(basic_mecab_controller.MecabProcessError, match="missing executable"):
        get_diff.calculate_notes_difficulties("Mining", "Sentence", [], [])

    args = ("Mining", "Word", "Kanji", "Kanji")
    plan, _ = get_diff.plan_kanji(*args, story_config={"sentence_field": "Sentence"})
    assert plan.example_frequency_unavailable
    assert any(change.name == "Examples" and "犬" in change.after for change in plan.fields)
    assert get_diff.sort_kanji_deck_by_mining_freq(*args) == [("犬", 1)]


def test_generated_field_cannot_create_cards(collection, controller):
    col = collection
    mining = col.decks.id("Mining")
    note = add_note(
        col,
        mining,
        MINING_FIELDS,
        {"Word": "犬", "Sentence": "犬"},
        ("Word", "Comment"),
    )
    original = note.card_ids()
    assert len(original) == 1

    with pytest.raises(ValueError, match="would change which cards a note creates"):
        get_diff.calculate_notes_difficulties("Mining", "Sentence", [], [])

    assert col.get_note(note.id).card_ids() == original
    assert col.get_note(note.id)["Comment"] == ""
    assert not col.undo_status().redo


def test_kanji_examples_refresh_legacy_limit_and_undo(collection):
    col = collection
    mining = col.decks.id("Mining::Child")
    kanji = col.decks.id("Kanji::Child")
    source_fields = ("Word", "WordReading", "PrimaryDefinition")
    glossary = (
        '<div data-sc-content="sense-group"><span data-sc-content="part-of-speech-info">noun</span>'
        '<ul class="list" data-sc-content="glossary"><li>movement (of the body)</li>'
        '<li><b>action</b></li><li>motion</li><li>gesture</li></ul>'
        '<div data-sc-content="example-sentence">Example</div></div>'
        '<ul data-sc-content="glossary"><li>later sense</li></ul>'
    )
    words = [
        ("動作", "動作[どうさ]", glossary),
        ("動作", "動作[どうさ]", "duplicate"),
        ("行動", "行動[こうどう]", "action; conduct"),
        ("動く", "動[うご]く", "move &amp; &lt;go&gt;"),
        ("動物", "どうぶつ", "animal"),
        ("運動", "運動[うんどう]", "exercise"),
        ("自動", "自動[じどう]", "automatic"),
    ]
    for row in words:
        add_note(col, mining, source_fields, dict(zip(source_fields, row)), ("Word", "WordReading"))
    add_note(col, col.decks.id("Other"), ("Word",), {"Word": "作品"})
    fields = (*KANJI_FIELDS, "Examples")
    legacy = '<br>' + '<span style="color:lightgreen">動作[どうさ]</span>: old<br>' * 6
    motion = add_note(col, kanji, fields, {"Kanji": "動", "Examples": legacy})
    work = add_note(col, kanji, fields, {"Kanji": "作", "Examples": "<br>"})
    custom = add_note(col, kanji, fields, {"Kanji": "動", "Examples": legacy + "My notes"})
    review = work.cards()[0]
    review.queue = review.type = 2
    review.ivl = 32
    col.update_card(review)
    before = card_snapshot(col, review.id)
    model = motion.note_type()
    model["tmpls"][0]["afmt"] = "{{furigana:Examples}}"
    col.models.save(model)

    args = ("Mining", "Word", "Kanji", "Kanji")
    plan, ranks = get_diff.plan_kanji(*args)
    assert ranks == [("動", 7)]
    first = '<span style="color:lightgreen">動作[どうさ]</span>: movement (of the body); action; motion; gesture<br>'
    expected = (
        "<br>" + first +
        '<span style="color:lightgreen">行動[こうどう]</span>: action; conduct<br>'
        '<span style="color:lightgreen">動[うご]く</span>: move &amp; &lt;go&gt;<br>'
        '<span style="color:lightgreen">動物[どうぶつ]</span>: animal<br>'
        '<span style="color:lightgreen">運動[うんどう]</span>: exercise<br>'
    )
    assert (motion.id, "Examples", legacy, expected) in plan.fields
    assert col.get_note(motion.id)["Examples"] == legacy
    get_diff.apply_plan(col, "Sort kanji", plan)
    assert col.get_note(motion.id)["Examples"] == expected
    assert "<rt>どうさ</rt>" in col.get_note(motion.id).cards()[0].answer()
    assert col.get_note(custom.id)["Examples"] == custom["Examples"]
    assert col.get_note(work.id)["Examples"] == "<br>" + first
    assert card_snapshot(col, review.id) == before
    repeated, _ = get_diff.plan_kanji(*args)
    assert not repeated.fields and not repeated.positions
    col.undo()
    for note in (motion, work, custom):
        assert col.get_note(note.id).fields == note.fields


def test_examples_on_suspended_cards_custom_field_and_disabled(collection):
    col = collection
    deck = col.decks.id("Kanji")
    note = add_note(col, deck, ("Kanji", "Samples", "Examples"), {"Kanji": "山"})
    col.sched.suspend_cards(note.card_ids())
    mining = col.decks.id("Mining")
    add_note(col, mining, ("Key", "WordReading", "PrimaryDefinition"), {
        "Key": "山山", "WordReading": "山山[やまやま]",
        "PrimaryDefinition": '<ul data-sc-content="glossary"><li>mountains</li></ul>',
    })
    add_note(col, mining, ("Word", "WordReadingHiragana"), {"Word": "山道", "WordReadingHiragana": "やまみち"})
    args = ("Mining", "Word", "Kanji", "Kanji")
    disabled, _ = get_diff.plan_kanji(*args, story_config={"examples_field": ""})
    assert not disabled.fields
    plan, ranks = get_diff.plan_kanji(*args, story_config={"examples_field": "Samples", "stories_enabled": False})
    expected = ('<br><span style="color:lightgreen">山山[やまやま]</span>: mountains<br>'
                '<span style="color:lightgreen">山道[やまみち]</span><br>')
    assert not ranks and not plan.positions
    assert plan.fields == [(note.id, "Samples", "", expected)]
    get_diff.apply_plan(col, "Sort kanji", plan)
    assert col.get_note(note.id)["Samples"] == expected
    assert col.get_note(note.id)["Examples"] == ""
    col.undo()
    assert col.get_note(note.id).fields == note.fields


@pytest.mark.parametrize("name", ["Kanji", "Word", "PrimaryDefinition", "Frequency", "KoohiiStory1", "Keyword"])
def test_examples_reject_input_and_output_collisions(collection, name):
    with pytest.raises(ValueError):
        get_diff.plan_kanji("Mining", "Word", "Kanji", "Kanji", story_config={"examples_field": name})


def test_examples_preserve_compound_reading_and_leave_unmatched_notes_alone(collection):
    col = collection
    deck = col.decks.id("Kanji")
    add_note(col, col.decks.id("Mining"), ("Word", "WordReading", "PrimaryDefinition"), {
        "Word": "行き方", "WordReading": "行[い]き 方[かた]",
        "PrimaryDefinition": "<ul data-sc-content='glossary'><li>directions</li></ul>",
    })
    fields = (*KANJI_FIELDS, "Examples")
    target = add_note(col, deck, fields, {"Kanji": "方"})
    old = '<br><span style="color:lightgreen">犬[いぬ]</span>: dog<br>'
    add_note(col, deck, fields, {"Kanji": "犬", "Examples": old})
    plan, _ = get_diff.plan_kanji("Mining", "Word", "Kanji", "Kanji")
    assert [change for change in plan.fields if change.name == "Examples"] == [
        (target.id, "Examples", "", '<br><span style="color:lightgreen">行[い]き 方[かた]</span>: directions<br>'),
    ]


def _mark_review(col, note):
    card = note.cards()[0]
    card.type = card.queue = 2
    card.ivl = 8
    col.update_card(card)


@pytest.mark.parametrize("order,expected", [
    ("combined", ["猫", "犬", "山", "鳥"]),
    ("dynamic", ["犬", "山", "猫", "鳥"]),
    ("known_kanji", ["鳥", "猫", "犬", "山"]),
])
def test_learning_orders_and_undo(collection, controller, order, expected):
    col = collection
    mining = col.decks.id("Mining::Child")
    characters = col.decks.id("Characters::Child")
    _mark_review(col, add_note(col, characters, ("Symbol",), {"Symbol": "鳥"}))
    add_note(col, characters, ("Symbol",), {"Symbol": "犬"})
    notes = []
    for word, sentence in [("猫", "猫、猫、猫、猫、猫"), ("犬", "犬"), ("山", "犬と山"), ("鳥", "犬と鳥")]:
        note = add_note(col, mining, MINING_FIELDS, {"Word": word, "Sentence": sentence})
        notes.append(note)
        card = note.cards()[0]
        card.due = 99
        col.update_card(card)
    other = add_note(col, mining, MINING_FIELDS, {"Word": "水", "Sentence": "犬、山、水"})
    col.sched.suspend_cards(other.card_ids())
    original = card_snapshot(col, other.card_ids()[0])
    args = ("Mining", "Sentence", [], [])
    config = dict(sentence_sort=order, kanji_deck="Characters", kanji_field="Symbol")
    plan = get_diff.plan_sentences(*args, **config)
    assert plan.has_frequency_report
    assert [p.word for p in plan.positions] == expected
    assert plan.fields == get_diff.plan_sentences(*args).fields
    if order == "dynamic":
        assert [(p.unknowns, p.metric) for p in plan.positions] == [(1, 2), (1, 1), (1, 0), (1, 0)]
    if order == "known_kanji":
        assert [p.metric for p in plan.positions] == [0, 1, 1, 1]
    get_diff.apply_plan(col, "Sort", plan)
    assert [col.get_card(n.card_ids()[0]).due for n in notes] == [expected.index(n["Word"]) + 1 for n in notes]
    assert card_snapshot(col, other.card_ids()[0]) == original
    repeated = get_diff.plan_sentences(*args, **config)
    assert not repeated.positions and not repeated.fields
    col.undo()
    for note in notes:
        assert col.get_note(note.id).fields == note.fields and col.get_card(note.card_ids()[0]).due == 99


def test_statistics_are_read_only_and_share_review_reading_and_deduplication(collection, controller):
    col = collection
    deck = col.decks.id("Words::Child")
    chars = col.decks.id("Characters")
    config = dict(deck_name="Words", word_field="Term", sentence_field="Text",
                  kanji_deck="Characters", kanji_field="Symbol", examples_field="Samples")
    fields = ("Term", "Text", "TermReadingHiragana")
    _mark_review(col, add_note(col, deck, fields, {"Term": "君", "TermReadingHiragana": "くん", "Text": "君"}))
    add_note(col, deck, fields, {"Term": "犬", "Text": "犬と犬"})
    add_note(col, deck, fields, {"Term": "猫", "Text": "犬[いぬ]と犬"})
    add_note(col, deck, fields, {"Term": "山", "Text": "犬と猫"})
    add_note(col, deck, fields, {"Term": "犬", "Text": "くん"})
    add_note(col, col.decks.id("Elsewhere"), fields, {"Term": "他", "Text": "鳥"})
    _mark_review(col, add_note(col, chars, ("Symbol", "Samples"), {"Symbol": "犬", "Samples": "dog"}))
    add_note(col, chars, ("Symbol", "Samples"), {"Symbol": "猫", "Samples": "<br>"})
    step = col.undo_status().last_step
    assert get_diff.collection_stats(config) == get_diff.CollectionStats(1, 4, 1, 2, 2, 6, 2, 5, 2, 1, 1, 1)
    assert col.undo_status().last_step == step


def test_empty_collection_statistics(collection):
    collection.decks.id("Mining")
    collection.decks.id("Kanji")
    stats = get_diff.collection_stats(dict(deck_name="Mining", word_field="Word", sentence_field="Sentence",
                                           kanji_deck="Kanji", kanji_field="Kanji", examples_field=""))
    assert stats == get_diff.CollectionStats(0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, None)


@pytest.mark.parametrize("order,expected", [
    ("added", "大学"), ("frequency", "学校"), ("known_frequency", "学生"),
])
def test_example_order_selected_before_five_word_limit(collection, controller, order, expected):
    col = collection
    mining = col.decks.id("Mining")
    deck = col.decks.id("Kanji")
    for word in ("大学", "数学", "科学", "学者", "見学", "学校", "学生"):
        note = add_note(col, mining, ("Word", "Sentence"), {
            "Word": word, "Sentence": "学校、学校、学生" if word != "学生" else "学生と犬",
        })
        if word in ("学生", "数学"):
            _mark_review(col, note)
    target = add_note(col, deck, (*KANJI_FIELDS, "Examples"), {"Kanji": "学"})
    config = dict(example_order=order, sentence_field="Sentence")
    plan, ranks = get_diff.plan_kanji("Mining", "Word", "Kanji", "Kanji", story_config=config)
    assert ranks == [("学", 7)]
    value = next(change.after for change in plan.fields if change.name == "Examples")
    assert value.startswith(f'<br><span style="color:lightgreen">{expected}</span>')
    assert value.count("lightgreen") == 5
    get_diff.apply_plan(col, "Sort kanji", plan)
    assert col.get_note(target.id)["Examples"] == value
    col.undo()
    assert col.get_note(target.id).fields == target.fields
