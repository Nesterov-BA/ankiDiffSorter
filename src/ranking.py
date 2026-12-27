"""Rank vocabulary targets without changing the learner's real review state."""

from collections import Counter, defaultdict
from collections.abc import Iterator
from heapq import heappop, heappush
from typing import NamedTuple
from unicodedata import name as unicode_name


SENTENCE_ORDERS = ("difficulty", "word_frequency", "combined", "known_kanji", "dynamic")
EXAMPLE_ORDERS = ("known_frequency", "frequency", "added")


def is_kanji(char: str) -> bool:
    return len(char) == 1 and (
        char == "〇"
        or unicode_name(char, "").startswith(("CJK UNIFIED IDEOGRAPH-", "CJK COMPATIBILITY IDEOGRAPH-"))
    )


class Target(NamedTuple):
    word: str
    note_id: int
    sentence: str
    key: str


class Ranked(NamedTuple):
    target: Target
    unknowns: int | None = None
    metric: int | None = None


def rank_targets(
    mode: str, targets: list[Target], counts: Counter[str],
    unknowns: dict[str, set[str]], known_kanji: set[str],
) -> Iterator[Ranked]:
    def frequency(t: Target):
        return -counts[t.word], t.word, t.note_id

    if mode == "word_frequency":
        for t in sorted(targets, key=frequency):
            yield Ranked(t)
        return

    def combined(t: Target):
        words = unknowns[t.key]
        # Only a sentence teaching its own sole unknown is a ready 1T card.
        return (words != {t.word}, len(words), *frequency(t))

    if mode == "dynamic":
        yield from _dynamic(targets, counts, unknowns)
        return

    def unfamiliar(t: Target):
        return sum(is_kanji(c) and c not in known_kanji for c in set(t.word))

    if mode == "known_kanji":
        for t in sorted(targets, key=lambda t: (unfamiliar(t), *combined(t))):
            yield Ranked(t, len(unknowns[t.key]), unfamiliar(t))
    elif mode == "combined":
        for t in sorted(targets, key=combined):
            yield Ranked(t, len(unknowns[t.key]))
    else:
        raise ValueError(f"Unknown order: {mode}")


def _dynamic(
    targets: list[Target], counts: Counter[str], unknowns: dict[str, set[str]],
) -> Iterator[Ranked]:
    """Update only sentences and candidates affected by the last choice."""
    remaining = {key: words.copy() for key, words in unknowns.items()}
    containing = defaultdict(set)
    gains: Counter[str] = Counter()
    for key, words in remaining.items():
        for word in words:
            containing[word].add(key)
        if len(words) == 2:
            gains.update(words)

    active = {t.note_id: t for t in targets}
    by_word = defaultdict(set)
    by_sentence = defaultdict(set)
    heap: list[tuple[bool, bool, int, int, int, str, int]] = []
    learned = set()

    def priority(t: Target):
        words = remaining[t.key]
        return (t.word in learned, words != {t.word}, -gains[t.word],
                len(words), -counts[t.word], t.word, t.note_id)

    for candidate in targets:
        by_word[candidate.word].add(candidate.note_id)
        by_sentence[candidate.key].add(candidate.note_id)
        heappush(heap, priority(candidate))

    while heap:
        entry = heappop(heap)
        t = active.get(entry[-1])
        if t is None or priority(t) != entry:
            continue
        del active[t.note_id]
        yield Ranked(t, len(remaining[t.key]), gains[t.word])
        if t.word in learned:
            continue
        learned.add(t.word)
        changed = by_word[t.word].copy()
        for sentence in containing[t.word]:
            words = remaining[sentence]
            changed.update(by_sentence[sentence])
            if len(words) == 2:
                gains.subtract(words)
                for word in words:
                    changed.update(by_word[word])
            words.remove(t.word)
            if len(words) == 2:
                gains.update(words)
                for word in words:
                    changed.update(by_word[word])
        for nid in changed:
            if nid in active:
                heappush(heap, priority(active[nid]))
