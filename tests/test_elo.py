import tests  # noqa: F401
import unittest

from elo import (
    EloConfig,
    expected_score,
    k_factor,
    round_rating,
    update_ratings,
)


class EloTest(unittest.TestCase):
    def setUp(self):
        self.config = EloConfig()

    def test_expected_score_equal_ratings(self):
        self.assertAlmostEqual(expected_score(1500, 1500), 0.5)

    def test_expected_score_symmetry(self):
        for a, b in [(1500, 1500), (1600, 1400), (1723.5, 1480.0), (990, 2100)]:
            self.assertAlmostEqual(expected_score(a, b) + expected_score(b, a), 1.0)

    def test_expected_score_higher_rating_is_favored(self):
        self.assertGreater(expected_score(1600, 1500), 0.5)
        self.assertLess(expected_score(1500, 1600), 0.5)

    def test_k_factor_thresholds(self):
        cfg = EloConfig(k_young=40.0, k_mid=20.0, k_old=10.0, young_until=10, mid_until=30)
        self.assertEqual(k_factor(0, cfg), 40.0)
        self.assertEqual(k_factor(9, cfg), 40.0)
        self.assertEqual(k_factor(10, cfg), 20.0)
        self.assertEqual(k_factor(29, cfg), 20.0)
        self.assertEqual(k_factor(30, cfg), 10.0)
        self.assertEqual(k_factor(1000, cfg), 10.0)

    def test_update_equal_ratings_winner_a(self):
        update = update_ratings(1500, 0, 1500, 0, winner_is_a=True, config=self.config)
        self.assertAlmostEqual(update.expected_a, 0.5)
        self.assertAlmostEqual(update.expected_b, 0.5)
        self.assertEqual(update.k_a, 40.0)
        self.assertEqual(update.k_b, 40.0)
        self.assertEqual(update.score_a, 1.0)
        self.assertEqual(update.score_b, 0.0)
        self.assertAlmostEqual(update.rating_a, 1520.0)
        self.assertAlmostEqual(update.rating_b, 1480.0)

    def test_update_equal_ratings_winner_b(self):
        update = update_ratings(1500, 0, 1500, 0, winner_is_a=False, config=self.config)
        self.assertAlmostEqual(update.rating_a, 1480.0)
        self.assertAlmostEqual(update.rating_b, 1520.0)
        self.assertEqual(update.score_a, 0.0)
        self.assertEqual(update.score_b, 1.0)

    def test_update_draw_moves_both_ratings_toward_each_other(self):
        update = update_ratings(1600, 0, 1400, 0, winner_is_a=None, config=self.config)

        self.assertEqual(update.score_a, 0.5)
        self.assertEqual(update.score_b, 0.5)
        self.assertLess(update.rating_a, 1600.0)
        self.assertGreater(update.rating_b, 1400.0)
        self.assertAlmostEqual(update.rating_a + update.rating_b, 3000.0)

    def test_draw_uses_each_player_k_factor(self):
        update = update_ratings(1600, 0, 1400, 40, winner_is_a=None, config=self.config)
        multiplier = self.config.draw_k_multiplier
        k_a = k_factor(0, self.config) * multiplier
        k_b = k_factor(40, self.config) * multiplier

        self.assertEqual(update.k_a, k_a)
        self.assertEqual(update.k_b, k_b)
        self.assertAlmostEqual(
            update.rating_a - 1600, k_a * (0.5 - update.expected_a)
        )
        self.assertAlmostEqual(
            update.rating_b - 1400, k_b * (0.5 - update.expected_b)
        )

    def test_draw_k_multiplier_scales_only_draws(self):
        plain_cfg = EloConfig(draw_k_multiplier=1.0)
        boosted_cfg = EloConfig(draw_k_multiplier=2.0)
        plain = update_ratings(1600, 0, 1400, 0, None, plain_cfg)
        boosted = update_ratings(1600, 0, 1400, 0, None, boosted_cfg)

        self.assertEqual(boosted.k_a, 80.0)
        self.assertEqual(boosted.k_b, 80.0)
        self.assertAlmostEqual(
            boosted.rating_a - 1600, 2.0 * (plain.rating_a - 1600)
        )
        self.assertAlmostEqual(
            boosted.rating_b - 1400, 2.0 * (plain.rating_b - 1400)
        )
        favorite_win = update_ratings(1600, 0, 1400, 0, True, boosted_cfg)
        base_win = update_ratings(1600, 0, 1400, 0, True, plain_cfg)
        self.assertEqual(favorite_win.k_a, 40.0)
        self.assertAlmostEqual(favorite_win.rating_a, base_win.rating_a)
        self.assertAlmostEqual(favorite_win.rating_b, base_win.rating_b)

    def test_draw_with_equal_ratings_does_not_change_rating(self):
        update = update_ratings(1500, 0, 1500, 0, None, self.config)
        expected_k = k_factor(0, self.config) * self.config.draw_k_multiplier

        self.assertEqual(update.rating_a, 1500.0)
        self.assertEqual(update.rating_b, 1500.0)
        self.assertEqual(update.k_a, expected_k)
        self.assertEqual(update.k_b, expected_k)

    def test_draw_rounded_diff_two_enforces_one_point_change(self):
        update = update_ratings(1500, 0, 1502, 0, None, self.config)

        self.assertEqual(update.rating_a, 1501.0)
        self.assertEqual(update.rating_b, 1501.0)

    def test_draw_minimum_preserves_sign_for_lower_first_rating(self):
        update = update_ratings(1501.51, 0, 1500.49, 0, None, self.config)

        self.assertAlmostEqual(update.rating_a, 1500.51)
        self.assertAlmostEqual(update.rating_b, 1501.49)

    def test_draw_minimum_uses_rounded_ratings(self):
        self.assertEqual(round_rating(1500.49), 1500)
        self.assertEqual(round_rating(1501.51), 1502)
        update = update_ratings(1500.49, 0, 1501.51, 0, None, self.config)

        self.assertAlmostEqual(update.rating_a, 1501.49)
        self.assertAlmostEqual(update.rating_b, 1500.51)

    def test_draw_below_rounded_diff_two_uses_formula_without_floor(self):
        self.assertEqual(round_rating(1499.6), 1500)
        self.assertEqual(round_rating(1501.4), 1501)
        update = update_ratings(1499.6, 0, 1501.4, 0, None, self.config)

        self.assertAlmostEqual(
            update.rating_a - 1499.6,
            update.k_a * (0.5 - update.expected_a),
        )
        self.assertAlmostEqual(
            update.rating_b - 1501.4,
            update.k_b * (0.5 - update.expected_b),
        )
        self.assertLess(abs(update.rating_a - 1499.6), 1.0)
        self.assertLess(abs(update.rating_b - 1501.4), 1.0)

    def test_draw_large_difference_keeps_formula_above_minimum(self):
        update = update_ratings(1600, 0, 1400, 0, None, self.config)

        self.assertAlmostEqual(
            update.rating_a - 1600,
            update.k_a * (0.5 - update.expected_a),
        )
        self.assertAlmostEqual(
            update.rating_b - 1400,
            update.k_b * (0.5 - update.expected_b),
        )
        self.assertLess(update.rating_a - 1600, -1.0)
        self.assertGreater(update.rating_b - 1400, 1.0)

    def test_old_track_draw_with_two_point_gap_still_gets_minimum_one_point(self):
        cfg = EloConfig(
            k_young=40.0,
            k_mid=20.0,
            k_old=10.0,
            young_until=20,
            mid_until=40,
            draw_k_multiplier=2.0,
            draw_min_rating_diff=2,
            draw_min_change=1.0,
        )
        update = update_ratings(1500, 40, 1502, 40, None, cfg)

        self.assertEqual(update.k_a, 20.0)
        self.assertEqual(update.k_b, 20.0)
        self.assertEqual(update.rating_a, 1501.0)
        self.assertEqual(update.rating_b, 1501.0)

    def test_draw_config_parameters_control_multiplier_and_threshold(self):
        cfg = EloConfig(
            draw_k_multiplier=3.0,
            draw_min_rating_diff=5,
            draw_min_change=2.0,
        )
        below_threshold = update_ratings(1500, 0, 1502, 0, None, cfg)
        self.assertEqual(below_threshold.k_a, 120.0)
        self.assertAlmostEqual(
            below_threshold.rating_a - 1500,
            below_threshold.k_a * (0.5 - below_threshold.expected_a),
        )
        at_threshold = update_ratings(1500, 0, 1505, 0, None, cfg)
        self.assertEqual(at_threshold.rating_a, 1502.0)
        self.assertEqual(at_threshold.rating_b, 1503.0)

    def test_non_draw_ignores_draw_multiplier_and_minimum(self):
        update = update_ratings(1500, 0, 1502, 0, True, self.config)

        self.assertEqual(update.k_a, 40.0)
        self.assertEqual(update.k_b, 40.0)
        self.assertAlmostEqual(
            update.rating_a - 1500, 40.0 * (1.0 - update.expected_a)
        )
        self.assertAlmostEqual(
            update.rating_b - 1502, 40.0 * (0.0 - update.expected_b)
        )

    def test_zero_sum_with_equal_k(self):
        update = update_ratings(1620.0, 3, 1380.0, 3, winner_is_a=True, config=self.config)
        self.assertAlmostEqual(
            update.rating_a + update.rating_b,
            1620.0 + 1380.0,
        )

    def test_upset_gives_more_points_than_favorite_win(self):
        favorite_wins = update_ratings(1600, 0, 1400, 0, winner_is_a=True, config=self.config)
        underdog_wins = update_ratings(1400, 0, 1600, 0, winner_is_a=True, config=self.config)
        favorite_gain = favorite_wins.rating_a - 1600
        underdog_gain = underdog_wins.rating_a - 1400
        self.assertGreater(underdog_gain, favorite_gain)
        self.assertGreater(underdog_gain, 0)
        self.assertLess(favorite_gain, 20)

    def test_each_player_uses_own_k_factor(self):
        update = update_ratings(1500, 0, 1500, 40, winner_is_a=True, config=self.config)
        self.assertEqual(update.k_a, 40.0)
        self.assertEqual(update.k_b, 10.0)
        self.assertAlmostEqual(update.rating_a - 1500, 40.0 * (1.0 - 0.5))
        self.assertAlmostEqual(update.rating_b - 1500, 10.0 * (0.0 - 0.5))


if __name__ == "__main__":
    unittest.main()
