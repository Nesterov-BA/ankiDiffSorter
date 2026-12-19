"""Read the local, headerless RTK and Koohii story table."""

import csv
import re
from html import escape, unescape
from pathlib import Path


STORIES_PATH = Path(__file__).resolve().parents[1] / "stories.csv"
STORY_FIELD_ALIASES = (
    ("KoohiStory1", "KoohiiStory1", "Koohi Story 1", "Koohii Story 1"),
    ("KoohiStory2", "KoohiiStory2", "Koohi Story 2", "Koohii Story 2"),
)
STORY_KEYS = ("rtk_story_field", "koohii_story_field")


def story_field_options(config: dict) -> tuple[tuple[str, ...], ...]:
    """An empty setting retains automatic detection on each note type."""
    enabled = config.get("stories_enabled", True)
    if not isinstance(enabled, bool):
        raise ValueError("stories_enabled must be true or false.")
    if not enabled:
        return ()
    options = []
    for key, aliases in zip(STORY_KEYS, STORY_FIELD_ALIASES):
        name = config.get(key, "")
        if not isinstance(name, str) or (name and not name.strip()):
            raise ValueError(f"Invalid story field setting: {key}")
        options.append((name,) if name else aliases)
    if set(options[0]).intersection(options[1]):
        raise ValueError("Choose different fields for RTK and Koohii stories.")
    return tuple(options)


def load_stories() -> dict[str, tuple[str, str]]:
    stories = {}
    try:
        with STORIES_PATH.open(encoding="utf-8-sig", newline="") as source:
            # Some RTK stories start with a literal quotation in the supplied export.
            for row in csv.reader(source, delimiter=";", quoting=csv.QUOTE_NONE):
                if len(row) < 3 or len(row[0].strip()) != 1:
                    continue
                kanji = row[0].strip()
                rtk = row[2].strip()
                # Column four describes the character as a primitive.
                koohii = next((value.strip() for value in row[4:] if value.strip()), "")
                stories[kanji] = (rtk, koohii)
    except (OSError, UnicodeError, csv.Error) as error:
        raise ValueError(f"Unable to read stories.csv. {error}") from error
    return stories


def _empty(value: str) -> bool:
    # Anki's editor can leave a line break or a non-breaking space.
    return not unescape(re.sub(r"<br\s*/?>", "", value, flags=re.IGNORECASE)).strip()


# The export wraps author links in an extra pair of square brackets.
_LINK = re.compile(r"(?P<outer>\[)?\[(?P<label>[^\[\]\n]+)\]\((?P<url>[^()\n]+)\)(?(outer)\])")
_EMPHASIS = re.compile(
    r"\*\*(?![\s*])(?P<bold>(?:[^*\n]|\*(?!\*))+?)(?<!\s)\*\*"
    r"|(?<!\w)_(?![\s_])(?P<italic>[^_\n]+?)(?<!\s)[ \t]*_(?!\w)"
)


def _plain_html(text: str) -> str:
    """Reproduce the original import exactly, including its HTML escaping."""
    return escape(text, quote=False).replace("\n", "<br>")


def _format_text(text: str) -> str:
    def emphasis(match):
        tag = "strong" if match["bold"] else "em"
        body = match["bold"] or match["italic"]
        return f"<{tag}>{_EMPHASIS.sub(emphasis, body)}</{tag}>"

    text = re.sub(r"\\([+-])", r"\1", text)
    # Some entries redundantly bold the last word, e.g. **old **country****.
    text = re.sub(r"\*\*([^*\n]+ )\*\*([^*\n]+)\*{4}", r"**\1\2**", text)
    return _EMPHASIS.sub(emphasis, _plain_html(text))


def render_story(text: str) -> str:
    """Render the CSV's inline Markdown without evaluating HTML or loading media."""
    parts = []
    start = 0
    for match in _LINK.finditer(text):
        parts.append(_format_text(text[start:match.start()]))
        label = _format_text(match["label"])
        url = match["url"]
        if re.fullmatch(r"""https?://[^\s"'<>]+""", url, re.IGNORECASE):
            parts.append(f'<a href="{escape(url, quote=True)}">{label}</a>')
        else:
            parts.append(label)
        start = match.end()
    parts.append(_format_text(text[start:]))
    return "".join(parts)


def story_candidates(note, options: tuple[tuple[str, ...], ...]) -> dict[str, tuple[int, str]]:
    """Keep the original nonempty value for comparison with the previous import."""
    fields = {}
    for index, aliases in enumerate(options):
        for name in aliases:
            if name in note:
                value = note[name]
                if _empty(value):
                    fields[name] = (index, "")
                elif any(marker in value for marker in ("**", "_", "](", "\\-", "\\+")):
                    fields[name] = (index, value)
                # Only one destination per story, even on mixed note types.
                break
    return fields


def story_updates(fields: dict[str, tuple[int, str]], stories: tuple[str, str]) -> dict[str, str]:
    updates = {}
    for field, (index, current) in fields.items():
        source = stories[index]
        if source and (not current or current == _plain_html(source)):
            rendered = render_story(source)
            if rendered != current:
                updates[field] = rendered
    return updates
