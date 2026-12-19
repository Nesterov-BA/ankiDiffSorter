"""Formatting of the Markdown subset in the bundled story export."""

import pytest

from src.stories import load_stories, render_story


def test_packaged_foot_story():
    rtk, koohii = load_stories()["足"]
    assert render_story(rtk).startswith("<em>Mouth</em> . . . <em>mending</em>.")
    html = render_story(koohii)
    assert html.startswith('1) <a href="http://kanji.koohii.com/profile/decamer0n">decamer0n</a>')
    assert html.count("<strong>leg</strong>") == 2
    assert "<em>mouth</em>" in html and "<em>mend</em>" in html
    assert "**" not in html and "[[" not in html


@pytest.mark.parametrize("text,expected", [
    ("**_A & B_**\nC < D", "<strong><em>A &amp; B</em></strong><br>C &lt; D"),
    (r"**old **country**** \- _map_ \+ **9 * 10**",
     "<strong>old country</strong> - <em>map</em> + <strong>9 * 10</strong>"),
    ("[[a_b_c](https://example.org/a_b_c?a=1&b=2)]",
     '<a href="https://example.org/a_b_c?a=1&amp;b=2">a_b_c</a>'),
    ("[word](../v4/999.html) [字](midori://search?text=字)", "word 字"),
    ('[go](javascript:bad) [x](https://example.org/"evil) <script>x</script>',
     "go x &lt;script&gt;x&lt;/script&gt;"),
    ("Unpaired **mark or _word", "Unpaired **mark or _word"),
])
def test_inline_markup(text, expected):
    assert render_story(text) == expected
