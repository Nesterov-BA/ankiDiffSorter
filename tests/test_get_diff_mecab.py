"""
Integration tests for get_diff using the real MeCab controller.

These are skipped automatically when MeCab cannot run.
"""

from __future__ import annotations

import pytest

# ---------------------------------------------------------------------------
# difficulty parity: the same sentence with and without furigana
# ---------------------------------------------------------------------------

SENTENCE_VARIANTS = [
    ("犬が公園を走る。", ["犬[いぬ]が公園[こうえん]を走る。", "<ruby>犬<rt>いぬ</rt></ruby>が<ruby>公園<rt>こうえん</rt></ruby>を走る。"]),
    ("昨日、学校へ行った。", ["昨日[きのう]、学校[がっこう]へ行[い]った。", "昨日[きのう]、<ruby>学校<rt>がっこう</rt></ruby>へ行った。"]),
    ("私は本を読みます。", ["私[わたし]は本[ほん]を読[よ]みます。", "私は<ruby>本<rt>ほん</rt></ruby>を読みます。"]),
    ("猫は魚が好きだ。", ["猫[ねこ]は魚[さかな]が好き[すき]だ。", "<ruby>猫<rt>ねこ</rt></ruby>は<ruby>魚<rt>さかな</rt></ruby>が好きだ。"]),
]


@pytest.mark.parametrize("plain,annotated", SENTENCE_VARIANTS)
def test_furigana_does_not_change_difficulty(controller, plain, annotated):
    from src.get_diff import get_sentence_difficulty

    plain_diff, _ = get_sentence_difficulty(plain, [], [], controller)
    for annotated_sentence in annotated:
        annotated_diff, _ = get_sentence_difficulty(annotated_sentence, [], [], controller)
        assert annotated_diff == plain_diff, (plain, annotated_sentence)


@pytest.mark.parametrize("plain,annotated", SENTENCE_VARIANTS)
def test_furigana_does_not_change_morphs(controller, plain, annotated):
    from src.get_diff import get_sentence_headwords

    plain_headwords = get_sentence_headwords(plain, controller)
    for annotated_sentence in annotated:
        assert get_sentence_headwords(annotated_sentence, controller) == plain_headwords


# ---------------------------------------------------------------------------
# known words are recognised despite furigana
# ---------------------------------------------------------------------------


def test_known_words_are_not_counted_unknown(controller):
    from src.get_diff import get_sentence_difficulty

    mature = ["犬", "公園", "走る"]
    # all content words are known; particles が/を still count as unknown by
    # this add-on's simplified difficulty model.
    diff_bracket, fmt = get_sentence_difficulty("犬[いぬ]が公園[こうえん]を走る。", mature, [], controller)
    diff_plain, _ = get_sentence_difficulty("犬が公園を走る。", mature, [], controller)
    assert diff_bracket == diff_plain
    assert 'morph-status="known"' in fmt
    assert "犬[いぬ]" in fmt  # reading is kept inside the span
    assert fmt.count("unknown") == 2  # が and を
    assert diff_bracket == 1_003


def test_learning_word_and_length_penalties(controller):
    from src.get_diff import get_sentence_difficulty

    young = ["犬"]
    diff, fmt = get_sentence_difficulty("犬[いぬ]が走る。", [], young, controller)
    # Two distinct unknowns, one learning token, four total tokens.
    assert diff == 1_012
    assert 'morph-status="learning"' in fmt


@pytest.mark.parametrize(
    "sentence,mature,young,expected,status",
    [
        ("すべて", ["全て"], [], 0, "known"),
        ("りんご", ["林檎"], [], 0, "known"),
        ("ネコ", ["猫"], [], 0, "known"),
        ("全て", ["すべて"], [], 0, "known"),
        ("すべて", [], ["<b>全[すべ]て</b>"], 10, "learning"),
        ("すべて", ["全て"], ["すべて"], 10, "learning"),
        ("箸", ["橋"], [], 100, "unknown"),
        ("は", ["葉"], [], 100, "unknown"),
    ],
)
def test_familiarity_across_kana_and_kanji(controller, sentence, mature, young, expected, status):
    from src.get_diff import get_sentence_difficulty

    assert get_sentence_difficulty(sentence, mature, young, controller) == (
        expected, f'<span morph-status="{status}">{sentence}</span>'
    )


def test_mecab_batches_keep_expression_boundaries(controller):
    expressions = ["全て", "拗ら", "", "猫\nが", "すべて"] * 53
    expected = [controller.translate(expression) for expression in expressions]
    assert list(controller.translate_many(expressions)) == expected


def test_person_names_exclude_suffixes_places_and_unknown_nodes(controller):
    expr = "和栗薫子さんは東京へ。ABC"
    tokens = controller.translate(expr)
    assert [t.word for t in tokens if t.is_person_name] == ["和栗", "薫子"]
    assert list(controller.translate_many([expr])) == [tokens]
    assert tokens[-1].headword == "ABC"


def test_ignored_names_keep_readings_and_learning_status(controller):
    from src.get_diff import MorphFilters, get_sentence_difficulty

    options = dict(generate_furigana=True, filters=MorphFilters(ignore_names=True))
    score, html = get_sentence_difficulty("和栗薫子", [], [], controller, **options)
    assert score == 1
    assert html == "<ruby>和栗<rt>わぐり</rt></ruby><ruby>薫子<rt>かおるこ</rt></ruby>"
    score, html = get_sentence_difficulty("和栗薫子", ["和栗"], ["薫子"], controller, **options)
    assert score == 11
    assert 'morph-status="known"' in html and 'morph-status="learning"' in html


def test_single_character_filter_preserves_inflected_kanji_stems(controller):
    from src.get_diff import MorphFilters, get_sentence_difficulty

    score, html = get_sentence_difficulty(
        "見た", [], [], controller, filters=MorphFilters(single_character_filter="all")
    )
    assert score == 101
    assert html == '<span morph-status="unknown">見</span>た'


# ---------------------------------------------------------------------------
# am-highlighted keeps original markup 1:1
# ---------------------------------------------------------------------------


def test_highlight_keeps_markup_for_bracket_sentence(controller):
    from src.get_diff import get_sentence_difficulty

    sentence = "猫[ねこ]は魚[さかな]が好き[すき]だ。"
    _, fmt = get_sentence_difficulty(sentence, [], [], controller)
    assert "猫[ねこ]" in fmt
    assert "魚[さかな]" in fmt
    assert "好き[すき]" in fmt
    # no stray raw reading outside of span
    assert "ねこ" in fmt and fmt.count("ねこ") == 1


def test_highlight_keeps_ruby_markup(controller):
    from src.get_diff import get_sentence_difficulty

    sentence = "<ruby>猫<rt>ねこ</rt></ruby>は<ruby>魚<rt>さかな</rt></ruby>が好きだ。"
    _, fmt = get_sentence_difficulty(sentence, [], [], controller)
    assert "<ruby>猫<rt>ねこ</rt></ruby>" in fmt
    assert "<ruby>魚<rt>さかな</rt></ruby>" in fmt
    # ruby elements wrapped whole
    assert 'morph-status="unknown"><ruby>' in fmt


def test_highlight_does_not_break_on_symbols_and_numbers(controller):
    from src.get_diff import get_sentence_difficulty

    sentence = "りんごを2個買った。"
    diff, fmt = get_sentence_difficulty(sentence, [], [], controller)
    assert "2" in fmt
    assert isinstance(diff, int)


def test_highlight_no_furigana_plain_text(controller):
    from src.get_diff import get_sentence_difficulty

    sentence = "今日 は いい 天気 です。"
    diff, fmt = get_sentence_difficulty(sentence, [], [], controller)
    assert "今日" in fmt and "天気" in fmt
    assert diff == 15_003


@pytest.mark.parametrize("text,expected", [
    ("昨日、林檎を食べた。", '<span morph-status="learning"><ruby>食<rt>た</rt></ruby>べ</span>'),
    ("大人になった。", '<ruby>大人<rt>おとな</rt></ruby>'),
    ("取り戻す", '<ruby>取<rt>と</rt></ruby>り<ruby>戻<rt>もど</rt></ruby>す'),
    ("<b>犬</b>[sound:dog.mp3]", '<b><span morph-status="known"><ruby>犬<rt>いぬ</rt></ruby></span></b>[sound:dog.mp3]'),
])
def test_generated_furigana_preserves_text_and_score(controller, text, expected):
    from src.furigana import strip_furigana
    from src.get_diff import get_sentence_difficulty

    args = (text, ["犬"], ["食べる"], controller)
    original, plain = get_sentence_difficulty(*args)
    score, highlighted = get_sentence_difficulty(*args, generate_furigana=True)
    assert "<ruby>" not in plain
    assert score == original
    assert expected in highlighted
    assert strip_furigana(highlighted) == strip_furigana(text)


def test_generated_furigana_inside_formatted_adverb(controller):
    from src.get_diff import get_sentence_difficulty

    text = "～に何<b>度</b>か行ったことがある"
    args = (["に", "行く", "こと", "が", "ある"], ["何度か"], controller)
    score, html = get_sentence_difficulty(text, *args, generate_furigana=True)
    plain_score, plain_html = get_sentence_difficulty(
        "～に何度か行ったことがある", *args, generate_furigana=True
    )
    assert score == plain_score
    assert '<span morph-status="learning"><ruby>何<b>度</b><rt>なんど</rt></ruby>か</span>' in html
    assert html.replace("<b>度</b>", "度") == plain_html
    assert '<span morph-status="known"><ruby>行<rt>い</rt></ruby>っ</span>' in html


def test_generated_furigana_preserves_explicit_readings_and_kana(controller):
    from src.get_diff import get_sentence_difficulty

    text = "猫[にゃん]と<ruby>人<rt>じん</rt></ruby>を見た。 すべて"
    _, html = get_sentence_difficulty(text, [], [], controller, generate_furigana=True)
    assert "猫[にゃん]" in html and "<ruby>人<rt>じん</rt></ruby>" in html
    assert "<ruby>見<rt>み</rt></ruby>" in html and html.count("<ruby>") == 2
    assert " すべて" in html or ">すべて</span>" in html


def test_unknown_readings_are_not_guessed():
    from types import SimpleNamespace
    from src.get_diff import _token_ruby

    for word, reading in (("猫", None), ("犬", "*"), ("すべて", "スベテ"), ("猫<", "ネコ")):
        assert _token_ruby(SimpleNamespace(word=word, katakana_reading=reading)) is None


def test_furigana_from_reading_method_matches_plain_difficulty(controller):
    """
    mecab.reading() generates AJT/Migaku-style square-bracket furigana with
    okurigana split out (e.g. 食[た]べた) and spaces between tokens.  Analysing
    that annotated text must give the same difficulty as the plain sentence.
    """
    from src.get_diff import get_sentence_difficulty

    plain_sentences = [
        "犬が公園を走る。",
        "昨日、友達と映画を観た。",
        "私は本を読んだ。",
        "日本語を勉強しています。",
        "取って置きなさい。",
        "猫は魚が好きだ。",
    ]
    for plain in plain_sentences:
        annotated = controller.reading(plain)  # type: ignore[attr-defined]
        assert annotated != plain, plain
        plain_diff, _ = get_sentence_difficulty(plain, [], [], controller)
        annotated_diff, fmt = get_sentence_difficulty(annotated, [], [], controller)
        assert annotated_diff == plain_diff, (plain, annotated)
        assert "<span morph-status=" in fmt


def test_reading_method_output_round_trips_to_plain_chars(controller):
    """Annotated text minus readings equals plain text minus whitespace."""
    from src.furigana import strip_furigana

    plain = "相合い傘をさして歩いた。"
    annotated = controller.reading(plain)  # type: ignore[attr-defined]
    stripped = "".join(strip_furigana(annotated).split())
    assert stripped == plain


def test_migaku_sentences_difficulty_sorted_consistently(controller):
    """
    Sentences of differing difficulty keep their relative order whether or not
    they carry furigana.
    """
    from src.get_diff import get_sentence_difficulty

    easy_plain = "私は犬が好きだ。"
    hard_plain = "彼は化学の教科書を読んでいる。"
    easy_furi = controller.reading(easy_plain)  # type: ignore[attr-defined]
    hard_furi = controller.reading(hard_plain)  # type: ignore[attr-defined]
    d_easy = get_sentence_difficulty(easy_plain, [], [], controller)[0]
    d_hard = get_sentence_difficulty(hard_plain, [], [], controller)[0]
    assert d_easy < d_hard
    assert get_sentence_difficulty(easy_furi, [], [], controller)[0] == d_easy
    assert get_sentence_difficulty(hard_furi, [], [], controller)[0] == d_hard


def test_empty_sentence_does_not_crash(controller):
    from src.get_diff import get_sentence_difficulty

    diff, fmt = get_sentence_difficulty("", [], [], controller)
    assert diff == 0
    assert fmt == ""


def test_reading_output_with_spaces_matches_plain(controller):
    """
    mecab.reading() inserts a space before every token that got furigana, so
    the stripped annotated text still contains those spaces.  As long as the
    tokens themselves don't change, difficulty must be unaffected.
    """
    from src.get_diff import get_sentence_difficulty
    from src.furigana import strip_furigana

    plain = "彼は本を読んだ。"
    annotated = controller.reading(plain)  # e.g. ' 彼[かれ]は 本[ほん]を 読[よ]んだ。'
    # tokens of the plain and of the stripped annotated text must be the same
    plain_tokens = [t.word for t in controller.translate(plain)]
    stripped_tokens = [t.word for t in controller.translate(strip_furigana(annotated))]
    assert plain_tokens == stripped_tokens
    assert get_sentence_difficulty(plain, [], [], controller)[0] == get_sentence_difficulty(
        annotated, [], [], controller
    )[0]


def test_controller_caches_are_bounded_and_isolated(monkeypatch):
    from src.mecab_controller import MecabController

    first = MecabController(mecab_cmd=["first"], cache_max_size=2)
    second = MecabController(mecab_cmd=["second"], cache_max_size=2)
    calls = []

    def translate_first(expr):
        calls.append(expr)
        return (f"first: {expr}",)

    monkeypatch.setattr(first, "_translate", translate_first)
    monkeypatch.setattr(second, "_translate", lambda expr: (f"second: {expr}",))

    assert first.translate("犬") == ("first: 犬",)
    assert first.translate("猫") == ("first: 猫",)
    assert first.translate("犬") == ("first: 犬",)
    assert first.translate("魚") == ("first: 魚",)
    assert first.translate("猫") == ("first: 猫",)
    assert calls == ["犬", "猫", "魚", "猫"]
    assert second.translate("犬") == ("second: 犬",)
