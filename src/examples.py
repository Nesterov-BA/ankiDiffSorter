"""Build kanji examples from the vocabulary notes already in scope."""

import re
from html import escape, unescape

from .furigana import strip_furigana, word_reading
from .mecab_controller.format import format_output
from .mecab_controller.kana_conv import to_hiragana


MAX_EXAMPLES = 5
_OPEN = '<span style="color:lightgreen">'
# Only the complete layout emitted by the old script or this add-on is replaceable.
_GENERATED = re.compile(r'<br>(?:' + re.escape(_OPEN) + r'[^<>]+</span>(?:: [^<>]+)?<br>)+')
_GLOSSARY = re.compile(
    r"""<ul\b[^>]*\bdata-sc-content\s*=\s*["']glossary["'][^>]*>(.*?)</ul\s*>""", re.I | re.S,
)
_ITEM = re.compile(r"<li\b[^>]*>(.*?)</li\s*>", re.I | re.S)


def can_fill_examples(value: str) -> bool:
    blank = not unescape(re.sub(r"<br\s*/?>", "", value, flags=re.I)).strip()
    return blank or bool(_GENERATED.fullmatch(value.strip()))


def _text(html: str) -> str:
    html = re.sub(r"<(script|style)\b[^>]*>.*?</\1\s*>", "", html, flags=re.I | re.S)
    html = re.sub(r"<br\s*/?>|</(?:p|div)>", " ", html, flags=re.I)
    html = re.sub(r"<[^>]*>|\[sound:[^\]]*\]", "", html, flags=re.I)
    return " ".join(unescape(html).split())


def first_definition(html: str) -> str:
    """Use only the first nonempty Yomitan glossary, without tags or example sentences."""
    for match in _GLOSSARY.finditer(html):
        items = [_text(item) for item in _ITEM.findall(match[1])]
        if gloss := "; ".join(filter(None, items)):
            return gloss
    if "data-sc-content" in html:
        return ""
    return _text(html)


def _display_word(note, word_field: str, word: str) -> str:
    for name in (word_field + "Reading", word_field + "ReadingHiragana", word_field):
        if name not in note or not note[name]:
            continue
        value = _text(note[name])
        # Anki separates annotated parts of a compound with spaces.
        if "[" in value and strip_furigana(value).replace(" ", "") == word.replace(" ", ""):
            return value
        reading = word_reading(note[name], word)
        if reading:
            return format_output(word, to_hiragana(reading)).strip()
    return word


def add_example(examples: dict[str, dict[str, str]], note, word_field: str, word: str) -> None:
    """Store each word once per matching character, in source note order."""
    matches = [
        examples[c] for c in set(word)
        if c in examples and word not in examples[c]
    ]
    if not matches:
        return
    display = _display_word(note, word_field, word)
    definition = first_definition(note["PrimaryDefinition"]) if "PrimaryDefinition" in note else ""
    row = f"{_OPEN}{escape(display, quote=False)}</span>"
    if definition:
        row += ": " + escape(definition, quote=False)
    for words in matches:
        words[word] = row + "<br>"
