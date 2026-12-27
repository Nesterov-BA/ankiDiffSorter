"""Cross-check the incremental queue against recomputing every priority."""

from collections import Counter
from random import Random

from src.ranking import Ranked, Target, rank_targets


def test_dynamic_order_matches_full_recalculation():
    rng = Random(31)
    words = list("犬猫鳥人木水火土山海空")
    for _ in range(60):
        sets = {str(i): set(rng.sample(words, rng.randrange(6))) for i in range(22)}
        counts = Counter({word: rng.randrange(9) for word in words})
        targets = [Target(rng.choice(words), i, "", rng.choice(list(sets))) for i in range(18)]
        original = {key: items.copy() for key, items in sets.items()}
        actual = list(rank_targets("dynamic", targets, counts, sets, set()))
        assert sets == original
        learned = set()
        expected = []
        while targets:
            remaining = {key: items - learned for key, items in sets.items()}
            gains = Counter(word for items in remaining.values() if len(items) == 2 for word in items)
            choice = min(targets, key=lambda t: (
                t.word in learned, remaining[t.key] != {t.word}, -gains[t.word],
                len(remaining[t.key]), -counts[t.word], t.word, t.note_id,
            ))
            expected.append(Ranked(choice, len(remaining[choice.key]), gains[choice.word]))
            learned.add(choice.word)
            targets.remove(choice)
        assert actual == expected
