import tests  # noqa: F401
import random
import unittest
from itertools import combinations
from unittest.mock import patch

from matcher import (
    MINI_TOURNAMENT_METHOD,
    NEW_TRACKS_METHOD,
    MatchmakingState,
    PairCandidate,
    choose_pair,
    round_robin_schedule,
)
from ui.translations import matchmaking_label


def norm_pair(pair):
    return tuple(sorted(pair))


def all_pairs(keys):
    return {norm_pair(pair) for pair in combinations(sorted(keys), 2)}


class NewTracksMethodTests(unittest.TestCase):
    def choose(self, candidates, seed=1, exclude_pair=None):
        return choose_pair(
            candidates,
            rng=random.Random(seed),
            method_key=NEW_TRACKS_METHOD,
            exclude_pair=exclude_pair,
        )

    def test_first_track_always_comes_from_minimum_games_pool(self):
        candidates = [
            PairCandidate("A", 1500, 5),
            PairCandidate("B", 1500, 0),
            PairCandidate("C", 1500, 3),
        ]
        opponents = set()
        for seed in range(60):
            pair = self.choose(candidates, seed=seed)
            self.assertEqual(len(pair), 2)
            self.assertNotEqual(pair[0], pair[1])
            self.assertIn("B", pair)
            opponents.add(next(key for key in pair if key != "B"))
        self.assertEqual(opponents, {"A", "C"})

    def test_minimum_games_tie_is_random_and_second_track_is_unrestricted(self):
        candidates = [
            PairCandidate("A", 1500, 0),
            PairCandidate("B", 1500, 0),
            PairCandidate("C", 1500, 5),
            PairCandidate("D", 1500, 8),
        ]
        seen = set()
        for seed in range(100):
            pair = self.choose(candidates, seed=seed)
            normalized = norm_pair(pair)
            self.assertTrue({"A", "B"} & set(pair))
            seen.add(normalized)
        self.assertTrue({norm_pair(pair) for pair in (("A", "C"), ("B", "C"))} <= seen)
        self.assertTrue({norm_pair(pair) for pair in (("A", "D"), ("B", "D"))} <= seen)

    def test_second_track_ignores_games_and_rating(self):
        candidates = [
            PairCandidate("NEW", 1000, 0),
            PairCandidate("OLD_LOW", 500, 100),
            PairCandidate("OLD_HIGH", 3000, 1),
        ]
        opponents = set()
        for seed in range(80):
            pair = self.choose(candidates, seed=seed)
            self.assertIn("NEW", pair)
            opponents.add(next(key for key in pair if key != "NEW"))
        self.assertEqual(opponents, {"OLD_LOW", "OLD_HIGH"})

    def test_single_minimum_games_track_is_selected_repeatedly(self):
        for games_played in range(8):
            candidates = [
                PairCandidate("NEW", 1500, games_played),
                PairCandidate("B", 1500, 10),
                PairCandidate("C", 1500, 12),
            ]
            pair = self.choose(candidates, seed=games_played)
            self.assertIn("NEW", pair)
            self.assertNotEqual(pair[0], pair[1])

    def test_exclude_pair_is_respected_when_alternative_exists(self):
        candidates = [
            PairCandidate("A", 1500, 0),
            PairCandidate("B", 1500, 1),
            PairCandidate("C", 1500, 2),
            PairCandidate("D", 1500, 3),
        ]
        for seed in range(30):
            pair = self.choose(
                candidates, seed=seed, exclude_pair=("A", "B")
            )
            self.assertNotEqual(norm_pair(pair), norm_pair(("A", "B")))
            self.assertIn("A", pair)

    def test_exclude_pair_falls_back_with_only_two_tracks(self):
        candidates = [
            PairCandidate("A", 1500, 0),
            PairCandidate("B", 1500, 1),
        ]
        pair = self.choose(candidates, seed=1, exclude_pair=("A", "B"))
        self.assertEqual(set(pair), {"A", "B"})

    def test_fewer_than_two_tracks_returns_none(self):
        self.assertIsNone(self.choose([]))
        self.assertIsNone(self.choose([PairCandidate("A", 1500, 0)]))

    def test_new_tracks_label_is_translated(self):
        self.assertEqual(matchmaking_label(NEW_TRACKS_METHOD, "en"), "New tracks")
        self.assertEqual(matchmaking_label(NEW_TRACKS_METHOD, "pl"), "Nowe utwory")


class RoundRobinScheduleTests(unittest.TestCase):
    def test_even_and_odd_lineups_cover_every_pair_once_without_byes(self):
        for keys in (["A", "B"], ["A", "B", "C"], ["A", "B", "C", "D"], list("ABCDEFG")):
            schedule = round_robin_schedule(keys)
            self.assertEqual(len(schedule), len(all_pairs(keys)))
            self.assertEqual(set(schedule), all_pairs(keys))
            self.assertTrue(
                all(left != right for left, right in schedule)
            )
            self.assertTrue(
                all(left in keys and right in keys for left, right in schedule)
            )

    def test_fewer_than_two_tracks_has_empty_schedule(self):
        self.assertEqual(round_robin_schedule([]), ())
        self.assertEqual(round_robin_schedule(["A"]), ())


class RoundRobinTournamentTests(unittest.TestCase):
    def make_candidates(self, keys, games=0):
        return [
            PairCandidate(key, 1500.0, games) for key in sorted(keys)
        ]

    def provider(self, counts):
        return lambda pairs: {
            norm_pair(pair): counts.get(norm_pair(pair), 0) for pair in pairs
        }

    def play(
        self,
        candidates,
        state,
        rng,
        counts=None,
        exclude_pair=None,
    ):
        provider = self.provider(counts) if counts is not None else None
        pair = choose_pair(
            candidates,
            pair_count_provider=provider,
            rng=rng,
            method_key=MINI_TOURNAMENT_METHOD,
            exclude_pair=exclude_pair,
            state=state,
        )
        state.tournament_games_played += 1
        if counts is not None and pair is not None:
            normalized = norm_pair(pair)
            counts[normalized] = counts.get(normalized, 0) + 1
        return pair

    def test_even_lineup_plays_all_unique_pairs_round_robin(self):
        keys = list("ABCD")
        candidates = self.make_candidates(keys)
        state = MatchmakingState()
        rng = random.Random(7)
        with patch("matcher.MINI_TOURNAMENT_TRACK_COUNT", 4), patch(
            "matcher.MINI_TOURNAMENT_GAMES", 6
        ):
            pairs = [
                norm_pair(self.play(candidates, state, rng))
                for _ in range(6)
            ]
        self.assertEqual(len(pairs), 6)
        self.assertEqual(len(set(pairs)), 6)
        self.assertEqual(set(pairs), all_pairs(keys))
        self.assertEqual(state.tournament_track_keys, frozenset(keys))

    def test_odd_lineup_skips_bye_and_plays_all_unique_pairs(self):
        keys = list("ABCDE")
        candidates = self.make_candidates(keys)
        state = MatchmakingState()
        rng = random.Random(11)
        with patch("matcher.MINI_TOURNAMENT_TRACK_COUNT", 5), patch(
            "matcher.MINI_TOURNAMENT_GAMES", 10
        ):
            pairs = [
                norm_pair(self.play(candidates, state, rng))
                for _ in range(10)
            ]
        self.assertEqual(len(pairs), 10)
        self.assertEqual(len(set(pairs)), 10)
        self.assertEqual(set(pairs), all_pairs(keys))
        self.assertEqual(state.tournament_track_keys, frozenset(keys))

    def test_more_games_than_unique_pairs_repeats_in_same_lineup(self):
        keys = list("ABCD")
        candidates = self.make_candidates(keys)
        state = MatchmakingState()
        counts = {}
        rng = random.Random(13)
        lineup = None
        with patch("matcher.MINI_TOURNAMENT_TRACK_COUNT", 8), patch(
            "matcher.MINI_TOURNAMENT_GAMES", 16
        ):
            pairs = []
            for _ in range(16):
                pair = self.play(candidates, state, rng, counts=counts)
                pairs.append(norm_pair(pair))
                if lineup is None:
                    lineup = state.tournament_track_keys
                self.assertEqual(state.tournament_track_keys, lineup)
            self.assertEqual(lineup, frozenset(keys))
            self.assertEqual(set(pairs[:6]), all_pairs(keys))
            self.assertTrue(set(pairs) <= all_pairs(keys))
            self.assertEqual(len(pairs), 16)
            self.assertTrue(all(counts[pair] >= 2 for pair in all_pairs(keys)))
            self.assertEqual(state.tournament_games_played, 16)
            self.play(candidates, state, rng, counts=counts)
        self.assertEqual(state.tournament_games_played, 1)
        self.assertEqual(state.tournament_track_keys, frozenset(keys))

    def test_two_track_playlist_repeats_only_pair_without_rotation_error(self):
        keys = ["A", "B"]
        candidates = self.make_candidates(keys)
        state = MatchmakingState()
        counts = {}
        rng = random.Random(17)
        with patch("matcher.MINI_TOURNAMENT_TRACK_COUNT", 8), patch(
            "matcher.MINI_TOURNAMENT_GAMES", 3
        ):
            for _ in range(6):
                pair = self.play(
                    candidates,
                    state,
                    rng,
                    counts=counts,
                    exclude_pair=("A", "B"),
                )
                self.assertEqual(set(pair), {"A", "B"})
        self.assertEqual(state.tournament_games_played, 3)
        self.assertEqual(state.tournament_schedule, (("A", "B"),))
        self.assertEqual(counts, {("A", "B"): 6})

    def test_history_prevents_duplicate_pairs_across_tournaments_until_all_played(self):
        keys = list("ABCDEFGH")
        candidates = self.make_candidates(keys)
        state = MatchmakingState()
        counts = {}
        rng = random.Random(23)
        previous_pair = None
        with patch("matcher.MINI_TOURNAMENT_TRACK_COUNT", 8), patch(
            "matcher.MINI_TOURNAMENT_GAMES", 4
        ):
            pairs = []
            for _ in range(28):
                pair = self.play(
                    candidates,
                    state,
                    rng,
                    counts=counts,
                    exclude_pair=previous_pair,
                )
                previous_pair = pair
                pairs.append(norm_pair(pair))
            self.assertEqual(len(set(pairs)), 28)
            self.assertEqual(set(pairs), all_pairs(keys))
            self.play(
                candidates,
                state,
                rng,
                counts=counts,
                exclude_pair=previous_pair,
            )
        self.assertEqual(len(set(pairs)), 28)
        self.assertIn(norm_pair(pair), all_pairs(keys))

    def test_exclude_pair_rotates_schedule_without_losing_unique_pairs(self):
        keys = list("ABC")
        candidates = self.make_candidates(keys)
        state = MatchmakingState()
        rng = random.Random(29)
        first_scheduled = round_robin_schedule(keys)[0]
        with patch("matcher.MINI_TOURNAMENT_TRACK_COUNT", 3), patch(
            "matcher.MINI_TOURNAMENT_GAMES", 3
        ):
            first = self.play(
                candidates,
                state,
                rng,
                exclude_pair=first_scheduled,
            )
            self.assertNotEqual(norm_pair(first), norm_pair(first_scheduled))
            pairs = [norm_pair(first)]
            for _ in range(2):
                pairs.append(
                    norm_pair(self.play(candidates, state, rng))
                )
        self.assertEqual(len(pairs), 3)
        self.assertEqual(set(pairs), all_pairs(keys))

    def test_reset_tournament_clears_schedule_and_counter(self):
        state = MatchmakingState(
            tournament_track_keys=frozenset({"A", "B"}),
            tournament_games_played=4,
            tournament_schedule=(("A", "B"),),
        )
        state.reset_tournament()
        self.assertIsNone(state.tournament_track_keys)
        self.assertEqual(state.tournament_games_played, 0)
        self.assertIsNone(state.tournament_schedule)


if __name__ == "__main__":
    unittest.main()
