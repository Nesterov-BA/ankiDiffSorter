"""Exercise both reorder commands against disposable Anki collections."""

from __future__ import annotations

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
    add_note(col, mining_child, ("Word",), {"Word": "日本本"})
    add_note(col, elsewhere, ("Word",), {"Word": "日日日日"})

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

    col.undo()
    assert col.get_note(book.id)["Frequency"] == ""
    assert card_snapshot(col, in_scope.id) == original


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
    add_note(col, kanji, KANJI_FIELDS, {"Kanji": "犬"})

    def missing(_name):
        raise FileNotFoundError("missing executable")

    monkeypatch.setattr(basic_mecab_controller, "find_executable", missing)
    with pytest.raises(basic_mecab_controller.MecabProcessError, match="missing executable"):
        get_diff.calculate_notes_difficulties("Mining", "Sentence", [], [])

    assert get_diff.sort_kanji_deck_by_mining_freq("Mining", "Word", "Kanji", "Kanji") == [("犬", 1)]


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
