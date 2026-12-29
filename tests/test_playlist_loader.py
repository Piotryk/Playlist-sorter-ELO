import tests  # noqa: F401
import unittest

from models import PlaylistData, PlaylistItem
from playlist_loader import build_track_availability, load_playlist
from repository import Repository


def make_item(position, key):
    return PlaylistItem(
        item_key=f"{key}#1",
        position=position,
        track_key=key,
        track_id=key,
        uri=f"spotify:track:{key}",
        name=f"Song {key}",
        artists="Artist",
        image_url=None,
        duration_ms=200000,
        is_local=False,
        is_duplicate=False,
    )


class FakeService:
    def __init__(self, items_by_playlist):
        self.items_by_playlist = items_by_playlist
        self.calls = []
        self.fetch_kwargs = []

    def fetch_playlist(
        self, playlist_id, on_progress=None, match_duplicates_by_name=True
    ):
        self.calls.append(playlist_id)
        self.fetch_kwargs.append(
            {"match_duplicates_by_name": match_duplicates_by_name}
        )
        if on_progress is not None:
            on_progress(0, len(self.items_by_playlist[playlist_id]))
            on_progress(len(self.items_by_playlist[playlist_id]), len(self.items_by_playlist[playlist_id]))
        items = tuple(self.items_by_playlist[playlist_id])
        return PlaylistData(
            playlist_id=playlist_id,
            name=f"Lista {playlist_id}",
            snapshot_id="SNAP",
            items=items,
        )


class PlaylistLoaderTest(unittest.TestCase):
    def setUp(self):
        self.repo = Repository(":memory:")
        self.addCleanup(self.repo.close)
        self.items = [
            make_item(0, "A"),
            make_item(1, "B"),
            make_item(2, "C"),
            make_item(3, "D"),
        ]
        self.service = FakeService({"PL": self.items})

    def ratings(self, playlist_id="PL"):
        return {
            t.track_key: t.rating
            for t in self.repo.get_active_tracks(playlist_id)
        }

    def test_fresh_playlist_with_presorted_seed(self):
        data, seeded = load_playlist(self.repo, self.service, "PL", True)
        self.assertEqual(data.name, "Lista PL")
        self.assertTrue(seeded)
        self.assertEqual(
            self.ratings(), {"A": 1502.0, "B": 1501.0, "C": 1500.0, "D": 1499.0}
        )
        self.assertEqual(self.repo.get_playlist_rating_mode("PL"), "presorted")
        self.assertEqual(self.repo.get_playlist("PL")["name"], "Lista PL")

    def test_progress_callback_is_forwarded_to_service(self):
        events = []
        load_playlist(
            self.repo,
            self.service,
            "PL",
            True,
            on_progress=lambda loaded, total: events.append((loaded, total)),
        )
        self.assertEqual(events, [(0, 4), (4, 4)])

    def test_fresh_playlist_without_seed_stays_flat(self):
        _, seeded = load_playlist(self.repo, self.service, "PL", False)
        self.assertFalse(seeded)
        self.assertEqual(
            self.ratings(), {"A": 1500.0, "B": 1500.0, "C": 1500.0, "D": 1500.0}
        )
        self.assertEqual(self.repo.get_playlist_rating_mode("PL"), "default")

    def test_zero_history_already_synced_still_honors_checkbox(self):
        load_playlist(self.repo, self.service, "PL", True)
        # Selecting an already synchronized playlist without history changes the mode.
        _, seeded = load_playlist(self.repo, self.service, "PL", False)
        self.assertFalse(seeded)
        self.assertEqual({v for v in self.ratings().values()}, {1500.0})
        self.assertEqual(self.repo.get_playlist_rating_mode("PL"), "default")

        _, seeded = load_playlist(self.repo, self.service, "PL", True)
        self.assertTrue(seeded)
        self.assertEqual(self.ratings()["A"], 1502.0)

    def test_playlist_with_history_ignores_checkbox_and_keeps_ratings(self):
        load_playlist(self.repo, self.service, "PL", False)
        from elo import EloConfig, update_ratings

        cfg = EloConfig()
        left = self.repo.get_track_rating("PL", "A")
        right = self.repo.get_track_rating("PL", "B")
        update = update_ratings(
            left.rating, left.games, right.rating, right.games, True, cfg
        )
        self.repo.record_vote(
            "PL", "A", "B", "A", left.rating, right.rating, update
        )
        before = {
            t.track_key: (t.rating, t.games, t.wins, t.losses)
            for t in self.repo.get_active_tracks("PL")
        }
        _, seeded = load_playlist(self.repo, self.service, "PL", True)
        self.assertFalse(seeded)
        after = {
            t.track_key: (t.rating, t.games, t.wins, t.losses)
            for t in self.repo.get_active_tracks("PL")
        }
        self.assertEqual(after, before)
        self.assertEqual(self.repo.get_playlist_rating_mode("PL"), "default")
        self.assertEqual(self.repo.get_comparison_count("PL"), 1)

    def test_zero_history_reopen_reapplies_seed_to_current_order(self):
        load_playlist(self.repo, self.service, "PL", True)
        self.service.items_by_playlist["PL"] = [
            make_item(0, "B"),
            make_item(1, "NEW"),
            make_item(2, "A"),
        ]
        _, seeded = load_playlist(self.repo, self.service, "PL", True)
        self.assertTrue(seeded)
        self.assertEqual(
            self.ratings(), {"A": 1499.0, "B": 1501.0, "NEW": 1500.0}
        )

    def test_sync_new_track_gets_base_rating_when_history_exists(self):
        load_playlist(self.repo, self.service, "PL", True)
        from elo import EloConfig, update_ratings

        cfg = EloConfig()
        left = self.repo.get_track_rating("PL", "A")
        right = self.repo.get_track_rating("PL", "B")
        update = update_ratings(
            left.rating, left.games, right.rating, right.games, True, cfg
        )
        self.repo.record_vote(
            "PL", "A", "B", "A", left.rating, right.rating, update
        )
        a_before = self.repo.get_track_rating("PL", "A").rating
        b_before = self.repo.get_track_rating("PL", "B").rating
        self.service.items_by_playlist["PL"] = [
            make_item(0, "A"),
            make_item(1, "B"),
            make_item(2, "NEW"),
        ]
        load_playlist(self.repo, self.service, "PL", True)
        ratings = self.ratings()
        self.assertEqual(ratings["A"], a_before)
        self.assertEqual(ratings["B"], b_before)
        self.assertEqual(ratings["NEW"], 1500.0)
        self.assertEqual(self.repo.get_playlist_rating_mode("PL"), "presorted")


    def test_group_duplicates_flag_is_forwarded_to_service(self):
        load_playlist(self.repo, self.service, "PL", False)
        self.assertEqual(
            self.service.fetch_kwargs[-1],
            {"match_duplicates_by_name": True},
        )
        load_playlist(
            self.repo,
            self.service,
            "PL",
            False,
            group_duplicates_by_name=False,
        )
        self.assertEqual(
            self.service.fetch_kwargs[-1],
            {"match_duplicates_by_name": False},
        )

    def test_remove_missing_flag_deletes_missing_track_and_keeps_remaining_rating(self):
        from elo import EloConfig, update_ratings

        load_playlist(self.repo, self.service, "PL", False)
        cfg = EloConfig()
        left = self.repo.get_track_rating("PL", "A")
        right = self.repo.get_track_rating("PL", "B")
        update = update_ratings(
            left.rating, left.games, right.rating, right.games, True, cfg
        )
        self.repo.record_vote(
            "PL", "A", "B", "A", left.rating, right.rating, update
        )
        b_before = self.repo.get_track_rating("PL", "B")
        self.service.items_by_playlist["PL"] = [
            make_item(0, "B"),
            make_item(1, "C"),
            make_item(2, "D"),
        ]

        _, seeded = load_playlist(
            self.repo, self.service, "PL", True, remove_missing=True
        )

        self.assertFalse(seeded)
        self.assertIsNone(self.repo.get_track_rating("PL", "A"))
        self.assertEqual(self.repo.get_comparison_count("PL"), 0)
        b_after = self.repo.get_track_rating("PL", "B")
        self.assertEqual(b_after.rating, b_before.rating)
        self.assertEqual(b_after.games, b_before.games)

    def test_remove_missing_default_soft_deactivates_missing_track(self):
        from elo import EloConfig, update_ratings

        load_playlist(self.repo, self.service, "PL", False)
        left = self.repo.get_track_rating("PL", "A")
        right = self.repo.get_track_rating("PL", "B")
        update = update_ratings(
            left.rating, left.games, right.rating, right.games, True, EloConfig()
        )
        self.repo.record_vote(
            "PL", "A", "B", "A", left.rating, right.rating, update
        )
        self.service.items_by_playlist["PL"] = [
            make_item(0, "B"),
            make_item(1, "C"),
            make_item(2, "D"),
        ]

        load_playlist(self.repo, self.service, "PL", False)

        missing = self.repo.get_track_rating("PL", "A")
        self.assertIsNotNone(missing)
        self.assertFalse(missing.active)


class TrackAvailabilityMapTest(unittest.TestCase):
    def test_builds_map_and_omits_unknown_signal(self):
        from dataclasses import replace

        items = [
            replace(make_item(0, "A"), is_playable=False, restriction_reason="market"),
            replace(make_item(1, "B"), is_playable=True),
            make_item(2, "C"),
            # Duplikat A z innym sygnalem: niedostepnosc ma pierwszenstwo.
            replace(make_item(3, "A"), is_playable=True),
        ]

        self.assertEqual(
            build_track_availability(items),
            {"A": False, "B": True},
        )


if __name__ == "__main__":
    unittest.main()
