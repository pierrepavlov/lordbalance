import itertools
import random
import unittest

from tests.fakeql import plugin


def check(ratings, exact, r):
    n = len(ratings)
    opts = plugin.find_team_splits(ratings)
    assert opts
    if exact:
        sums = sum(ratings)
        legal = []
        for c in itertools.combinations(range(1, n), n // 2 - 1):
            t = (0,) + c
            if 1 in t or (n > 2 and len(set(t) & set(range(4))) != 2):
                continue
            gap = abs(sums - 2 * sum(ratings[i] for i in t)) / (n // 2)
            others = [i for i in range(n) if i not in t]
            level = sum(abs(ratings[i] - ratings[j]) for i, j in zip(t, others)) / (n // 2)
            legal.append((t, gap, level))
        best = min(item[1] for item in legal)
        legal = [x for x in legal if x[1] <= (5 if best <= 5 else best + 1)]
        limit = min(item[2] for item in legal) + 5
        assert set(opts) == {x for x in legal if x[2] <= limit}
    for t, _, _ in opts:
        assert len(t) == len(set(t)) == n // 2 and 0 in t and 1 not in t
        assert max(t) < n and (n == 2 or len(set(t) & set(range(4))) == 2)
    sids = list(range(n))
    current = {i: r.choice(["red", "blue"]) for i in sids}
    previous = {i: r.choice(["red", "blue"]) for i in sids}
    for mode in ("mix", "keep", "random"):
        result, gap, level = plugin.choose_team_split(
            opts, sids, ratings, mode, current, previous, rng=r
        )
        assert sorted(result) == sids and list(result.values()).count("red") == n // 2
        # One of the splits, by rating: in keep mode equally rated players stay put.
        red = sorted(ratings[i] for i in sids if result[i] == "red")
        assert any(
            red in (sorted(ratings[i] for i in t), sorted(ratings[i] for i in sids if i not in t))
            for t, _, _ in opts
        )
        assert (
            abs(sum((1 if result[i] == "red" else -1) * ratings[i] for i in sids) / (n // 2)) == gap
        )


class Splits(unittest.TestCase):
    def test_splits(self):
        """Check 398 inputs against all legal splits and 352 larger ones against team rules."""
        rng = random.Random(222)
        for size in range(2, 65, 2):
            samples = 55 if size <= 14 else 1 if size <= 20 else 15
            for sample in range(samples + 1):
                with self.subTest(size=size, sample=sample):
                    ratings = [900] * size
                    if sample:
                        ratings = sorted(
                            (rng.randrange(400, 2001) for _ in range(size)), reverse=True
                        )
                    check(ratings, size <= 20, rng)

    def test_empty_and_odd_sizes_have_no_legal_split(self):
        for size in [0, *range(1, 65, 2)]:
            self.assertEqual(plugin.find_team_splits([900] * size), [])
