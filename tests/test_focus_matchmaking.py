import tests  # noqa: F401
import random
import unittest
from unittest.mock import patch

import defaults
import matcher
from matcher import (
    FOCUS_BOTTOM_BOTH_METHOD,
    FOCUS_BOTTOM_ONE_METHOD,
    FOCUS_MIDDLE_BOTH_METHOD,
    FOCUS_MIDDLE_ONE_METHOD,
    FOCUS_TOP_BOTH_METHOD,
    FOCUS_TOP_ONE_METHOD,
    PairCandidate,
    choose_pair,
    focus_band_indices,
    focus_probabilities,
)
from ui.translations import matchmaking_label


FOCUS_METHODS = (
    FOCUS_TOP_BOTH_METHOD,
    FOCUS_TOP_ONE_METHOD,
    FOCUS_BOTTOM_BOTH_METHOD,
    FOCUS_BOTTOM_ONE_METHOD,
    FOCUS_MIDDLE_BOTH_METHOD,
    FOCUS_MIDDLE_ONE_METHOD,
)


def make_candidates(count, start_rating=2000, step=7):
    return [
        PairCandidate(f"K{index}", start_rating - index * step, index % 5)
        for index in range(count)
    ]


def norm(a, b):
    return (a, b) if a <= b else (b, a)


class FocusDistributionTests(unittest.TestCase):
    def test_focus_defaults_are_centralized(self):
        self.assertEqual(defaults.FOCUS_BAND_FRACTION, 0.2)
        self.assertEqual(defaults.FOCUS_BAND_SHARE, 0.8)

    def test_top_distribution_has_requested_band_mass_and_positive_tail(self):
        probabilities = focus_probabilities(200, "top")
        self.assertAlmostEqual(sum(probabilities), 1.0, places=12)
        band = focus_band_indices(200, "top")
        self.assertAlmostEqual(
            sum(probabilities[index] for index in band),
            defaults.FOCUS_BAND_SHARE,
            places=9,
        )
        self.assertTrue(all(probability > 0.0 for probability in probabilities))
        self.assertGreater(probabilities[0], probabilities[39])
        self.assertGreater(probabilities[39], probabilities[-1])
        ratio = probabilities[0] / probabilities[-1]
        self.assertGreater(ratio, 10.0)

    def test_bottom_distribution_mirrors_top_distribution(self):
        top = focus_probabilities(50, "top")
        bottom = focus_probabilities(50, "bottom")
        self.assertEqual(bottom, tuple(reversed(top)))
        band = focus_band_indices(50, "bottom")
        self.assertAlmostEqual(
            sum(bottom[index] for index in band),
            defaults.FOCUS_BAND_SHARE,
            places=9,
        )
        self.assertGreater(bottom[-1], bottom[0])
        self.assertTrue(all(probability > 0.0 for probability in bottom))

    def test_middle_distribution_peaks_at_center_and_is_symmetric(self):
        probabilities = focus_probabilities(200, "middle")
        self.assertAlmostEqual(sum(probabilities), 1.0, places=12)
        band = focus_band_indices(200, "middle")
        self.assertEqual(band, tuple(range(80, 120)))
        self.assertAlmostEqual(
            sum(probabilities[index] for index in band),
            defaults.FOCUS_BAND_SHARE,
            places=9,
        )
        self.assertTrue(all(probability > 0.0 for probability in probabilities))
        self.assertAlmostEqual(probabilities[99], probabilities[100], places=12)
        self.assertAlmostEqual(probabilities[0], probabilities[-1], places=12)
        self.assertGreater(probabilities[99], probabilities[0])

    def test_small_playlist_uses_rounded_band_and_solver_adjusts(self):
        probabilities = focus_probabilities(8, "top")
        self.assertAlmostEqual(
            sum(probabilities[:2]), defaults.FOCUS_BAND_SHARE, places=9
        )
        self.assertEqual(focus_band_indices(8, "top"), (0, 1))
        self.assertEqual(focus_band_indices(8, "bottom"), (6, 7))
        self.assertTrue(all(probability > 0.0 for probability in probabilities))

    def test_fraction_and_share_are_configurable(self):
        wide = focus_probabilities(200, "top", fraction=0.5, share=0.5)
        self.assertAlmostEqual(sum(wide[:100]), 0.5, places=9)
        steep = focus_probabilities(200, "top", fraction=0.2, share=0.7)
        self.assertAlmostEqual(sum(steep[:40]), 0.7, places=9)
        self.assertTrue(all(probability > 0.0 for probability in steep))

    def test_defaults_module_values_are_used_by_focus_probabilities(self):
        with patch("matcher.FOCUS_BAND_SHARE", 0.7):
            probabilities = focus_probabilities(100, "top")
        self.assertAlmostEqual(sum(probabilities[:20]), 0.7, places=9)

    def test_uniform_when_share_is_not_above_uniform_band_mass(self):
        probabilities = focus_probabilities(10, "top", fraction=0.1, share=0.1)
        self.assertTrue(
            all(abs(probability - 0.1) < 1e-12 for probability in probabilities)
        )

    def test_unknown_focus_mode_is_rejected(self):
        with self.assertRaises(ValueError):
            focus_probabilities(5, "missing")
        with self.assertRaises(ValueError):
            focus_band_indices(5, "missing")

    def test_focus_band_size_rounds_and_has_at_least_one_track(self):
        self.assertEqual(focus_band_indices(2, "top"), (0,))
        self.assertEqual(focus_band_indices(20, "top"), tuple(range(4)))
        self.assertEqual(focus_band_indices(20, "bottom"), tuple(range(16, 20)))
        self.assertEqual(focus_band_indices(20, "middle"), tuple(range(8, 12)))
        self.assertEqual(focus_band_indices(0, "top"), ())


class FocusSamplingTests(unittest.TestCase):
    def test_all_focus_methods_return_distinct_tracks(self):
        candidates = make_candidates(20)
        keys = {candidate.track_key for candidate in candidates}
        for method_key in FOCUS_METHODS:
            for seed in range(15):
                pair = choose_pair(
                    candidates,
                    rng=random.Random(seed),
                    method_key=method_key,
                )
                self.assertIsNotNone(pair)
                left, right = pair
                self.assertNotEqual(left, right)
                self.assertTrue({left, right} <= keys)

    def test_all_focus_methods_respect_exclude_pair_when_alternative_exists(self):
        candidates = make_candidates(20)
        for method_key in FOCUS_METHODS:
            for seed in range(25):
                pair = choose_pair(
                    candidates,
                    rng=random.Random(seed),
                    method_key=method_key,
                    exclude_pair=("K0", "K1"),
                )
                self.assertNotEqual(norm(*pair), norm("K0", "K1"))

    def test_focus_methods_fall_back_to_only_pair_when_two_tracks(self):
        candidates = [PairCandidate("A", 1500, 0), PairCandidate("B", 1400, 0)]
        for method_key in FOCUS_METHODS:
            pair = choose_pair(
                candidates,
                rng=random.Random(1),
                method_key=method_key,
                exclude_pair=("A", "B"),
            )
            self.assertEqual(set(pair), {"A", "B"})

    def test_focus_methods_return_none_with_fewer_than_two_tracks(self):
        for method_key in FOCUS_METHODS:
            self.assertIsNone(
                choose_pair([], rng=random.Random(1), method_key=method_key)
            )
            self.assertIsNone(
                choose_pair(
                    [PairCandidate("A", 1500, 0)],
                    rng=random.Random(1),
                    method_key=method_key,
                )
            )

    def test_top_both_weighted_band_frequency_matches_distribution(self):
        candidates = make_candidates(100)
        rng = random.Random(20261226)
        draws = 2500
        top_keys = {f"K{index}" for index in range(20)}
        top_slots = 0
        pairs_with_top = 0
        for _ in range(draws):
            pair = choose_pair(
                candidates,
                rng=rng,
                method_key=FOCUS_TOP_BOTH_METHOD,
            )
            top_slots += sum(1 for key in pair if key in top_keys)
            pairs_with_top += int(any(key in top_keys for key in pair))
        share = defaults.FOCUS_BAND_SHARE
        self.assertAlmostEqual(top_slots / (2 * draws), share, delta=0.04)
        self.assertAlmostEqual(
            pairs_with_top / draws, 1.0 - (1.0 - share) ** 2, delta=0.05
        )

    def test_top_one_method_picks_one_weighted_and_one_uniform_track(self):
        candidates = make_candidates(100)
        rng = random.Random(20261226)
        draws = 2500
        top_keys = {f"K{index}" for index in range(20)}
        pairs_with_top = 0
        for _ in range(draws):
            pair = choose_pair(
                candidates,
                rng=rng,
                method_key=FOCUS_TOP_ONE_METHOD,
            )
            pairs_with_top += int(any(key in top_keys for key in pair))
        share = defaults.FOCUS_BAND_SHARE
        expected = share + (1.0 - share) * len(top_keys) / (len(candidates) - 1)
        self.assertAlmostEqual(pairs_with_top / draws, expected, delta=0.045)

    def test_rank_order_comes_from_rating_descending_for_each_focus_mode(self):
        candidates = list(reversed(make_candidates(21)))
        by_key = {candidate.track_key: candidate for candidate in candidates}
        rng_seed = 777
        draws = 1500

        def counts(method_key):
            rng = random.Random(rng_seed)
            hits = {candidate.track_key: 0 for candidate in candidates}
            for _ in range(draws):
                for key in choose_pair(
                    candidates, rng=rng, method_key=method_key
                ):
                    hits[key] += 1
            return hits

        top_hits = counts(FOCUS_TOP_BOTH_METHOD)
        self.assertGreater(top_hits["K0"], top_hits["K20"])
        self.assertEqual(by_key["K0"].rating, 2000)

        bottom_hits = counts(FOCUS_BOTTOM_BOTH_METHOD)
        self.assertGreater(bottom_hits["K20"], bottom_hits["K0"])

        middle_hits = counts(FOCUS_MIDDLE_BOTH_METHOD)
        self.assertGreater(middle_hits["K10"], middle_hits["K0"])
        self.assertGreater(middle_hits["K10"], middle_hits["K20"])

    def test_focus_uses_matcher_defaults_patched_at_runtime(self):
        candidates = make_candidates(20)
        with patch.object(matcher, "FOCUS_BAND_FRACTION", 0.5):
            probabilities = focus_probabilities(20, "top")
        self.assertAlmostEqual(
            sum(probabilities[:10]), matcher.FOCUS_BAND_SHARE, places=9
        )


class FocusLabelTests(unittest.TestCase):
    def test_focus_matchmaking_labels_are_translated(self):
        expected = {
            FOCUS_TOP_BOTH_METHOD: (
                "Focus top (both weighted)",
                "Głównie top (oba z rozkładu)",
            ),
            FOCUS_TOP_ONE_METHOD: (
                "Focus top (one + random)",
                "Głównie top (jeden + losowy)",
            ),
            FOCUS_BOTTOM_BOTH_METHOD: (
                "Focus bottom (both weighted)",
                "Głównie dół (oba z rozkładu)",
            ),
            FOCUS_BOTTOM_ONE_METHOD: (
                "Focus bottom (one + random)",
                "Głównie dół (jeden + losowy)",
            ),
            FOCUS_MIDDLE_BOTH_METHOD: (
                "Focus middle (both weighted)",
                "Głównie środek (oba z rozkładu)",
            ),
            FOCUS_MIDDLE_ONE_METHOD: (
                "Focus middle (one + random)",
                "Głównie środek (jeden + losowy)",
            ),
        }
        for method_key, (english, polish) in expected.items():
            self.assertEqual(matchmaking_label(method_key, "en"), english)
            self.assertEqual(matchmaking_label(method_key, "pl"), polish)


if __name__ == "__main__":
    unittest.main()
