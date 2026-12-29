import tests  # noqa: F401
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

from elo import EloConfig
from models import PlaylistItem
from repository import Repository
from sorter import Progress, SortSession
from ui.sort_view import SortView, format_progress_percent


def make_item(position, key, *, occurrence=1, is_duplicate=False):
    return PlaylistItem(
        item_key=f"{key}#{occurrence}",
        position=position,
        track_key=key,
        track_id=key,
        uri=f"spotify:track:{key}",
        name=f"Song {key}",
        artists="Artysta",
        image_url=None,
        duration_ms=180000,
        is_local=False,
        is_duplicate=is_duplicate,
    )


class _FakeVar:
    def __init__(self):
        self.value = None

    def set(self, value):
        self.value = value


class ProgressCalculationTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.repo = Repository(Path(self.tmp.name) / "test.db")
        self.addCleanup(self.repo.close)
        self.playlist = "PL_TEST"
        self.elo_config = EloConfig(min_games=10)

    def sync(self, keys):
        return self.repo.sync_playlist(
            self.playlist,
            "Testy",
            [make_item(i, key) for i, key in enumerate(keys)],
            initial_rating=self.elo_config.initial_rating,
        )

    def set_games(self, games):
        with self.repo.conn:
            for key, count in games.items():
                self.repo.conn.execute(
                    "UPDATE ratings SET games = ?, wins = 0, losses = ? "
                    "WHERE playlist_id = ? AND track_key = ?",
                    (count, count, self.playlist, key),
                )

    def make_session(self, min_games=10):
        config = EloConfig(min_games=min_games)
        return SortSession(self.repo, self.playlist, elo_config=config)

    def test_empty_playlist_has_zero_progress_without_division_error(self):
        self.repo.sync_playlist(self.playlist, "Pusta", [])
        session = self.make_session()

        progress = session.progress
        self.assertEqual(progress.active_count, 0)
        self.assertEqual(progress.votes, 0)
        self.assertEqual(progress.min_games, 10)
        self.assertEqual(progress.games_floor, 0)
        self.assertEqual(progress.ready_count, 0)
        self.assertEqual(progress.percent, 0.0)
        self.assertFalse(progress.ready)
        self.assertIsNone(session.left)
        self.assertIsNone(session.right)

    def test_all_zero_games_is_zero_percent(self):
        self.sync(["A", "B", "C"])
        session = self.make_session()

        progress = session.progress
        self.assertEqual(progress.active_count, 3)
        self.assertEqual(progress.ready_count, 0)
        self.assertEqual(progress.games_floor, 0)
        self.assertEqual(progress.percent, 0.0)
        self.assertFalse(progress.ready)

    def test_all_tracks_exactly_at_target_is_ready_and_100_percent(self):
        self.sync(["A", "B", "C"])
        self.set_games({"A": 10, "B": 10, "C": 10})
        session = self.make_session()

        progress = session.progress
        self.assertEqual(progress.percent, 100.0)
        self.assertEqual(progress.ready_count, 3)
        self.assertEqual(progress.games_floor, 10)
        self.assertTrue(progress.ready)

    def test_games_above_target_are_capped_at_min_games(self):
        self.sync(["A", "B", "C"])
        self.set_games({"A": 10, "B": 25, "C": 100})
        session = self.make_session()

        progress = session.progress
        self.assertEqual(progress.percent, 100.0)
        self.assertEqual(progress.ready_count, 3)
        self.assertEqual(progress.games_floor, 10)
        self.assertTrue(progress.ready)

    def test_all_tracks_below_target_use_actual_games(self):
        self.sync(["A", "B"])
        self.set_games({"A": 2, "B": 5})
        session = self.make_session()

        progress = session.progress
        self.assertAlmostEqual(progress.percent, 35.0)
        self.assertEqual(progress.ready_count, 0)
        self.assertEqual(progress.games_floor, 2)
        self.assertFalse(progress.ready)

    def test_mixed_tracks_use_minimum_of_games_and_target(self):
        self.sync(["A", "B", "C", "D"])
        self.set_games({"A": 0, "B": 4, "C": 10, "D": 15})
        session = self.make_session()

        progress = session.progress
        # (0 + 4 + 10 + 10) / (4 * 10) = 24 / 40 = 60%.
        self.assertAlmostEqual(progress.percent, 60.0)
        self.assertEqual(progress.ready_count, 2)
        self.assertEqual(progress.games_floor, 0)
        self.assertFalse(progress.ready)

    def test_progress_uses_configured_min_games(self):
        self.sync(["A", "B", "C", "D"])
        self.set_games({"A": 1, "B": 2, "C": 4, "D": 8})
        session = self.make_session(min_games=4)

        progress = session.progress
        # (1 + 2 + 4 + 4) / (4 * 4) = 11 / 16 = 68.75%.
        self.assertAlmostEqual(progress.percent, 68.75)
        self.assertEqual(progress.ready_count, 2)
        self.assertEqual(progress.games_floor, 1)
        self.assertEqual(progress.min_games, 4)

    def test_duplicates_and_inactive_tracks_are_excluded_from_both_sides(self):
        items = [
            make_item(0, "A"),
            make_item(1, "A", occurrence=2, is_duplicate=True),
            make_item(2, "B"),
            make_item(3, "C"),
        ]
        self.repo.sync_playlist(self.playlist, "Testy", items)
        # C disappears from the playlist (deactivation keeps history), duplicate A stays.
        self.repo.sync_playlist(self.playlist, "Testy", items[:3])
        self.set_games({"A": 10, "B": 0, "C": 10})

        session = self.make_session()
        progress = session.progress
        # Active primaries: A (10/10) and B (0/10); duplicate A and inactive C do not count.
        self.assertEqual(progress.active_count, 2)
        self.assertEqual(progress.ready_count, 1)
        self.assertEqual(progress.games_floor, 0)
        self.assertAlmostEqual(progress.percent, 50.0)
        self.assertFalse(progress.ready)
        self.assertEqual({t.track_key for t in session.active_tracks}, {"A", "B"})


class ProgressUiTest(unittest.TestCase):
    def _make_view(self, progress):
        view = object.__new__(SortView)
        view.language = "pl"
        view._publishing = False
        view.session = SimpleNamespace(
            progress=progress,
            elo_config=SimpleNamespace(min_games=progress.min_games),
            left=object(),
            right=object(),
            playlist_id="PL",
        )
        for name in (
            "progress_var",
            "percent_var",
            "progress_text_var",
            "ready_text_var",
            "stats_text_var",
            "header_stats_var",
        ):
            setattr(view, name, _FakeVar())
        view.ready_label = Mock()
        view.draw_button = Mock()
        view._update_publish_button = Mock()
        return view

    def test_format_progress_percent_floors_and_clamps(self):
        self.assertEqual(format_progress_percent(0.0), "0%")
        self.assertEqual(format_progress_percent(0.9), "0%")
        self.assertEqual(format_progress_percent(8.0), "8%")
        self.assertEqual(format_progress_percent(66.666), "66%")
        self.assertEqual(format_progress_percent(2.5), "2%")
        self.assertEqual(format_progress_percent(99.5), "99%")
        self.assertEqual(format_progress_percent(99.999), "99%")
        self.assertEqual(format_progress_percent(100.0), "100%")
        self.assertEqual(format_progress_percent(-5.0), "0%")
        self.assertEqual(format_progress_percent(150.0), "100%")

    def test_update_controls_formats_progress_from_session(self):
        progress = Progress(
            active_count=4,
            votes=5,
            min_games=10,
            games_floor=3,
            ready_count=2,
            percent=62.5,
            ready=False,
            local_count=0,
        )
        view = self._make_view(progress)

        SortView._update_controls(view)

        self.assertEqual(view.progress_var.value, 62.5)
        self.assertEqual(view.percent_var.value, "62%")
        self.assertIn("2/4", view.progress_text_var.value)
        self.assertIn("min. gier: 3", view.progress_text_var.value)
        view.draw_button.configure.assert_called_once_with(state="normal")
        view._update_publish_button.assert_called_once_with()

    def test_update_controls_counts_tracks_without_available_playback(self):
        progress = Progress(
            active_count=5,
            votes=5,
            min_games=10,
            games_floor=3,
            ready_count=2,
            percent=62.5,
            ready=False,
            local_count=1,
        )
        view = self._make_view(progress)
        view.track_availability = {"T2": False, "T5": False}
        view.session.active_tracks = [
            SimpleNamespace(
                track_key="T1",
                track_id="T1",
                uri="spotify:track:T1",
                artists="Artist",
                is_local=False,
            ),
            # Niedostepny w rynku Spotify (is_playable=False).
            SimpleNamespace(
                track_key="T2",
                track_id="T2",
                uri="spotify:track:T2",
                artists="Artist",
                is_local=False,
            ),
            # Klasyczny plik lokalny.
            SimpleNamespace(
                track_key="L1",
                track_id=None,
                uri="spotify:local:A:B:C:10",
                artists="Artist",
                is_local=True,
            ),
            # Brak URI do odtworzenia.
            SimpleNamespace(
                track_key="T4",
                track_id="T4",
                uri=None,
                artists="Artist",
                is_local=False,
            ),
            # Modern "Local Files" (episode) is playable.
            SimpleNamespace(
                track_key="EP1",
                track_id="EP1",
                uri="spotify:episode:EP1",
                artists="Local Files",
                is_local=False,
            ),
        ]

        SortView._update_controls(view)

        stats = view.stats_text_var.value
        self.assertIn("Porównania: 5", stats)
        self.assertIn("aktywne utwory: 5", stats)
        self.assertIn("pliki lokalne: 1", stats)
        self.assertTrue(stats.endswith("• nieaktywne: 3"))

    def test_update_controls_stats_in_english(self):
        progress = Progress(
            active_count=2,
            votes=1,
            min_games=10,
            games_floor=0,
            ready_count=0,
            percent=5.0,
            ready=False,
        )
        view = self._make_view(progress)
        view.language = "en"

        SortView._update_controls(view)

        self.assertTrue(view.stats_text_var.value.endswith("• inactive: 0"))

    def test_update_controls_clamps_progress_percent_to_0_100(self):
        for raw, expected_value, expected_text in (
            (-10.0, 0.0, "0%"),
            (250.0, 100.0, "100%"),
        ):
            with self.subTest(raw=raw):
                progress = Progress(
                    active_count=2,
                    votes=0,
                    min_games=10,
                    games_floor=0,
                    ready_count=0,
                    percent=raw,
                    ready=False,
                )
                view = self._make_view(progress)

                SortView._update_controls(view)

                self.assertEqual(view.progress_var.value, expected_value)
                self.assertEqual(view.percent_var.value, expected_text)


if __name__ == "__main__":
    unittest.main()
