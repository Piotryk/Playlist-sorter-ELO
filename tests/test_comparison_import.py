import tests  # noqa: F401
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from elo import EloConfig, update_ratings
from models import PlaylistItem
from repository import Repository
from sorter import SortSession
from ui.sort_view import SortView
from ui.theme import ACCENT, MUTED, WARN


def make_item(
    position,
    track_key,
    track_id=None,
    name=None,
    artists="Artysta",
    duration_ms=180000,
    alias_track_keys=(),
    occurrence=1,
):
    return PlaylistItem(
        item_key=f"{track_key}#{occurrence}",
        position=position,
        track_key=track_key,
        track_id=track_id if track_id is not None else track_key,
        uri=f"spotify:track:{track_id or track_key}",
        name=name or f"Song {track_key}",
        artists=artists,
        image_url=None,
        duration_ms=duration_ms,
        is_local=False,
        is_duplicate=occurrence > 1,
        alias_track_keys=alias_track_keys,
    )


def record_result(repo, playlist_id, left_key, right_key, winner_key, cfg=None):
    cfg = cfg or EloConfig()
    left = repo.get_track_rating(playlist_id, left_key)
    right = repo.get_track_rating(playlist_id, right_key)
    left_wins = None if winner_key is None else winner_key == left_key
    update = update_ratings(
        left.rating, left.games, right.rating, right.games, left_wins, cfg
    )
    return repo.record_vote(
        playlist_id,
        left_key,
        right_key,
        winner_key,
        left.rating,
        right.rating,
        update,
    )


class ComparisonImportRepositoryTest(unittest.TestCase):
    def setUp(self):
        self.repo = Repository(":memory:")
        self.addCleanup(self.repo.close)
        self.source = "SOURCE"
        self.target = "TARGET"
        self.cfg = EloConfig()

    def sync(self, playlist_id, items):
        self.repo.sync_playlist(
            playlist_id,
            name=playlist_id,
            items=items,
            snapshot_id=f"{playlist_id}-1",
        )

    def test_import_replays_outcome_on_target_current_ratings_and_isolates_source(self):
        self.sync(
            self.source,
            [
                make_item(0, "A"),
                make_item(1, "B"),
                make_item(2, "C"),
            ],
        )
        self.sync(
            self.target,
            [
                make_item(0, "A"),
                make_item(1, "B"),
            ],
        )
        # Historia zrodla: B wygrywa z A.
        record_result(self.repo, self.source, "A", "B", "B", self.cfg)
        # Target history: A beats B (different ratings than in the source).
        record_result(self.repo, self.target, "A", "B", "A", self.cfg)

        source_a_before = self.repo.get_track_rating(self.source, "A")
        source_b_before = self.repo.get_track_rating(self.source, "B")
        target_a_before = self.repo.get_track_rating(self.target, "A")
        target_b_before = self.repo.get_track_rating(self.target, "B")
        expected = update_ratings(
            target_a_before.rating,
            target_a_before.games,
            target_b_before.rating,
            target_b_before.games,
            False,
            self.cfg,
        )
        target_items_before = self.repo.get_playlist_items(self.target)
        source_rows_before = self.repo.conn.execute(
            "SELECT * FROM comparisons WHERE playlist_id = ? ORDER BY id",
            (self.source,),
        ).fetchall()

        result = self.repo.import_comparisons(
            self.target, elo_config=self.cfg, create_backup=False
        )

        self.assertEqual(result.imported, 1)
        self.assertEqual(result.imported_sources, 1)
        self.assertEqual(result.source_playlists, 1)
        self.assertEqual(result.skipped_unmatched, 0)
        self.assertEqual(result.skipped_self, 0)
        self.assertEqual(result.already_imported, 0)

        target_a = self.repo.get_track_rating(self.target, "A")
        target_b = self.repo.get_track_rating(self.target, "B")
        self.assertAlmostEqual(target_a.rating, expected.rating_a)
        self.assertAlmostEqual(target_b.rating, expected.rating_b)
        self.assertEqual(target_a.games, 2)
        self.assertEqual(target_b.games, 2)
        self.assertEqual((target_a.wins, target_a.losses), (1, 1))
        self.assertEqual((target_b.wins, target_b.losses), (1, 1))

        # Zrodlo pozostaje bez zmian, pozycje i sklad celu tez.
        source_a_after = self.repo.get_track_rating(self.source, "A")
        source_b_after = self.repo.get_track_rating(self.source, "B")
        self.assertEqual(source_a_after.rating, source_a_before.rating)
        self.assertEqual(source_b_after.rating, source_b_before.rating)
        self.assertEqual(
            self.repo.get_playlist_items(self.target), target_items_before
        )
        source_rows_after = self.repo.conn.execute(
            "SELECT * FROM comparisons WHERE playlist_id = ? ORDER BY id",
            (self.source,),
        ).fetchall()
        self.assertEqual(
            [tuple(row) for row in source_rows_after],
            [tuple(row) for row in source_rows_before],
        )

        imported_row = self.repo.conn.execute(
            """
            SELECT * FROM comparisons
            WHERE playlist_id = ?
              AND id IN (
                  SELECT target_comparison_id FROM comparison_imports
                  WHERE target_playlist_id = ?
              )
            """,
            (self.target, self.target),
        ).fetchone()
        self.assertEqual(imported_row["track_a_key"], "A")
        self.assertEqual(imported_row["track_b_key"], "B")
        self.assertEqual(imported_row["winner_key"], "B")
        self.assertAlmostEqual(
            imported_row["rating_a_before"], target_a_before.rating
        )
        self.assertAlmostEqual(
            imported_row["rating_b_before"], target_b_before.rating
        )

    def test_draw_and_multiple_source_playlists_are_imported_chronologically(self):
        self.sync(self.source, [make_item(0, "A"), make_item(1, "B")])
        self.sync("SOURCE2", [make_item(0, "A"), make_item(1, "B")])
        self.sync(self.target, [make_item(0, "A"), make_item(1, "B")])

        first_id = record_result(
            self.repo, self.source, "A", "B", None, self.cfg
        )
        second_id = record_result(
            self.repo, "SOURCE2", "A", "B", "A", self.cfg
        )
        self.repo.conn.execute(
            "UPDATE comparisons SET created_at = ? WHERE id = ?",
            ("2026-01-01T10:00:00+00:00", first_id),
        )
        self.repo.conn.execute(
            "UPDATE comparisons SET created_at = ? WHERE id = ?",
            ("2026-01-02T10:00:00+00:00", second_id),
        )
        self.repo.conn.commit()

        target_a_before = self.repo.get_track_rating(self.target, "A")
        target_b_before = self.repo.get_track_rating(self.target, "B")
        after_draw = update_ratings(
            target_a_before.rating,
            target_a_before.games,
            target_b_before.rating,
            target_b_before.games,
            None,
            self.cfg,
        )
        after_win = update_ratings(
            after_draw.rating_a,
            target_a_before.games + 1,
            after_draw.rating_b,
            target_b_before.games + 1,
            True,
            self.cfg,
        )

        result = self.repo.import_comparisons(
            self.target, elo_config=self.cfg, create_backup=False
        )

        self.assertEqual(result.imported, 2)
        self.assertEqual(result.imported_sources, 2)
        self.assertEqual(result.source_playlists, 2)
        target_a = self.repo.get_track_rating(self.target, "A")
        target_b = self.repo.get_track_rating(self.target, "B")
        self.assertAlmostEqual(target_a.rating, after_win.rating_a)
        self.assertAlmostEqual(target_b.rating, after_win.rating_b)
        self.assertEqual(target_a.games, 2)
        self.assertEqual(target_b.games, 2)
        self.assertEqual((target_a.wins, target_a.losses), (1, 0))
        self.assertEqual((target_b.wins, target_b.losses), (0, 1))

        rows = self.repo.conn.execute(
            """
            SELECT winner_key, created_at FROM comparisons
            WHERE playlist_id = ? ORDER BY id
            """,
            (self.target,),
        ).fetchall()
        self.assertEqual([row["winner_key"] for row in rows], [None, "A"])
        self.assertEqual(
            [row["created_at"] for row in rows],
            ["2026-01-01T10:00:00+00:00", "2026-01-02T10:00:00+00:00"],
        )

    def test_unmatched_and_self_collapsing_comparisons_are_skipped(self):
        self.sync(
            self.source,
            [
                make_item(0, "A"),
                make_item(1, "B"),
                make_item(2, "MISSING"),
            ],
        )
        self.sync(self.target, [make_item(0, "A"), make_item(1, "B")])
        record_result(self.repo, self.source, "A", "B", "A", self.cfg)
        record_result(self.repo, self.source, "A", "MISSING", "MISSING", self.cfg)

        result = self.repo.import_comparisons(
            self.target, elo_config=self.cfg, create_backup=False
        )

        self.assertEqual(result.imported, 1)
        self.assertEqual(result.skipped_unmatched, 1)
        self.assertEqual(result.skipped_self, 0)
        self.assertEqual(
            self.repo.get_comparison_count(self.target), 1
        )

    def test_alias_and_duplicate_item_identity_match_source_keys(self):
        self.sync(
            self.target,
            [
                make_item(0, "A", alias_track_keys=("OLD_A",)),
                make_item(1, "A", track_id="ALT_A", occurrence=2),
                make_item(2, "B"),
            ],
        )
        self.sync(
            self.source,
            [
                make_item(0, "OLD_A"),
                make_item(1, "B"),
                make_item(2, "ALT_A"),
            ],
        )
        record_result(self.repo, self.source, "OLD_A", "B", "OLD_A", self.cfg)
        record_result(self.repo, self.source, "ALT_A", "B", "B", self.cfg)

        result = self.repo.import_comparisons(
            self.target, elo_config=self.cfg, create_backup=False
        )

        self.assertEqual(result.imported, 2)
        self.assertEqual(result.skipped_unmatched, 0)
        rows = self.repo.conn.execute(
            """
            SELECT track_a_key, track_b_key, winner_key
            FROM comparisons WHERE playlist_id = ? ORDER BY id
            """,
            (self.target,),
        ).fetchall()
        self.assertEqual(
            [tuple(row) for row in rows],
            [("A", "B", "A"), ("A", "B", "B")],
        )

    def test_name_duplicate_grouping_can_be_enabled_or_disabled(self):
        self.sync(
            self.source,
            [
                make_item(
                    0,
                    "SRC_1",
                    name="Shared Song",
                    artists="Artist",
                    duration_ms=200000,
                ),
                make_item(
                    1,
                    "SRC_2",
                    name="Shared Song",
                    artists="Artist",
                    duration_ms=200000,
                ),
                make_item(2, "B", name="Other", artists="Artist"),
            ],
        )
        self.sync(
            self.target,
            [
                make_item(
                    0,
                    "TGT_1",
                    name="Shared Song",
                    artists="Artist",
                    duration_ms=200000,
                ),
                make_item(1, "B", name="Other", artists="Artist"),
            ],
        )
        record_result(self.repo, self.source, "SRC_1", "B", "SRC_1", self.cfg)
        # SRC_1 i SRC_2 to po grupowaniu po nazwie ten sam utwor celu.
        record_result(self.repo, self.source, "SRC_1", "SRC_2", "SRC_2", self.cfg)

        without_names = self.repo.import_comparisons(
            self.target,
            group_duplicates_by_name=False,
            elo_config=self.cfg,
            create_backup=False,
        )
        self.assertEqual(without_names.imported, 0)
        self.assertEqual(without_names.skipped_unmatched, 2)

        with_names = self.repo.import_comparisons(
            self.target,
            group_duplicates_by_name=True,
            elo_config=self.cfg,
            create_backup=False,
        )
        self.assertEqual(with_names.imported, 1)
        self.assertEqual(with_names.skipped_self, 1)
        self.assertEqual(with_names.skipped_unmatched, 0)
        self.assertEqual(self.repo.get_comparison_count(self.target), 1)
        target_shared = self.repo.get_track_rating(self.target, "TGT_1")
        self.assertEqual(target_shared.games, 1)
        self.assertEqual(target_shared.wins, 1)

    def test_repeated_import_is_idempotent_and_creates_backup(self):
        self.sync(self.source, [make_item(0, "A"), make_item(1, "B")])
        self.sync(self.target, [make_item(0, "A"), make_item(1, "B")])
        record_result(self.repo, self.source, "A", "B", "A", self.cfg)

        with tempfile.TemporaryDirectory() as tmp:
            first = self.repo.import_comparisons(
                self.target,
                elo_config=self.cfg,
                backup_dir=tmp,
                create_backup=True,
            )
            self.assertEqual(first.imported, 1)
            self.assertIsNotNone(first.backup_path)
            self.assertTrue(Path(first.backup_path).exists())
            self.assertEqual(Path(first.backup_path).parent, Path(tmp))

            ratings_after_first = (
                self.repo.get_track_rating(self.target, "A").rating,
                self.repo.get_track_rating(self.target, "B").rating,
            )
            second = self.repo.import_comparisons(
                self.target,
                elo_config=self.cfg,
                backup_dir=tmp,
                create_backup=True,
            )

        self.assertEqual(second.imported, 0)
        self.assertEqual(second.already_imported, 1)
        self.assertIsNone(second.backup_path)
        self.assertEqual(
            (
                self.repo.get_track_rating(self.target, "A").rating,
                self.repo.get_track_rating(self.target, "B").rating,
            ),
            ratings_after_first,
        )
        self.assertEqual(self.repo.get_comparison_count(self.target), 1)

        # Reset celu czysci proweniencje importu, wiec swiadomy ponowny import
        # from the stable source works again.
        self.repo.reset_ratings(self.target)
        after_reset = self.repo.import_comparisons(
            self.target, elo_config=self.cfg, create_backup=False
        )
        self.assertEqual(after_reset.imported, 1)
        self.assertEqual(self.repo.get_comparison_count(self.target), 1)

    def test_session_import_reloads_progress_and_uses_grouping_flag(self):
        self.sync(self.source, [make_item(0, "A"), make_item(1, "B")])
        self.sync(self.target, [make_item(0, "A"), make_item(1, "B")])
        record_result(self.repo, self.source, "A", "B", "A", self.cfg)

        session = SortSession(
            self.repo,
            self.target,
            elo_config=self.cfg,
            group_duplicates_by_name=False,
        )
        original_import = self.repo.import_comparisons
        self.repo.import_comparisons = Mock(side_effect=original_import)
        self.addCleanup(setattr, self.repo, "import_comparisons", original_import)

        with tempfile.TemporaryDirectory() as tmp:
            result = session.import_comparisons(backup_dir=tmp)

        self.repo.import_comparisons.assert_called_once_with(
            self.target,
            group_duplicates_by_name=False,
            elo_config=self.cfg,
            backup_dir=tmp,
            create_backup=True,
        )
        self.assertEqual(result.imported, 1)
        self.assertEqual(result.progress.votes, 1)
        self.assertEqual(session.progress.votes, 1)
        self.assertIsNotNone(session.left)
        self.assertIsNotNone(session.right)


class _FakeVar:
    def __init__(self, value=False):
        self.value = value

    def get(self):
        return self.value

    def set(self, value):
        self.value = value


class ComparisonImportUiTest(unittest.TestCase):
    def make_app(self, result=None, error=None):
        app = object.__new__(SortView)
        app.root = object()
        app.language = "pl"
        app._publishing = False
        app._playback_active = False
        app._publish_waiting_for_vote = False
        app._ranking_highlights = {"A": ACCENT}
        app.auto_pause_var = _FakeVar(False)
        app.last_vote_var = _FakeVar("last")
        app.backup_dir = Path("data") / "backups"
        app._set_import_status = Mock()
        app._set_publish_status = Mock()
        app._set_reset_status = Mock()
        app._render_pair = Mock()
        app._render_ranking = Mock()
        app._update_controls = Mock()
        app.session = SimpleNamespace(
            playlist_id="PL",
            left=object(),
            right=object(),
            import_comparisons=(
                Mock(side_effect=error)
                if error is not None
                else Mock(return_value=result)
            ),
        )
        return app

    def test_confirmed_import_refreshes_view_and_shows_summary(self):
        backup = Path("data") / "backups" / "backup.db"
        app = self.make_app(
            result=SimpleNamespace(
                imported=3,
                already_imported=1,
                skipped_unmatched=2,
                skipped_self=4,
                imported_sources=2,
                backup_path=backup,
            )
        )

        with patch("ui.sort_view.ask_ok_cancel", return_value=True):
            SortView._import_comparisons(app)

        app.session.import_comparisons.assert_called_once_with(
            backup_dir=app.backup_dir
        )
        app._render_pair.assert_called_once_with(app.session.left, app.session.right)
        app._render_ranking.assert_called_once_with()
        app._update_controls.assert_called_once_with()
        app._set_publish_status.assert_called_once_with("", MUTED)
        app._set_reset_status.assert_called_once_with("", MUTED)
        app._set_import_status.assert_called_once()
        text, color = app._set_import_status.call_args.args
        self.assertIn("Zaimportowano porównań: 3", text)
        self.assertIn("źródłowe playlisty: 2", text)
        self.assertIn("już zaimportowanych", text)
        self.assertIn("bez obu utworów", text)
        self.assertIn("zwiniętych do tego samego utworu", text)
        self.assertIn(str(backup), text)
        self.assertEqual(color, ACCENT)
        self.assertEqual(app.last_vote_var.get(), "")

    def test_import_without_new_rows_does_not_reload_pair(self):
        app = self.make_app(
            result=SimpleNamespace(
                imported=0,
                already_imported=5,
                skipped_unmatched=1,
                skipped_self=0,
                imported_sources=0,
                backup_path=None,
            )
        )

        with patch("ui.sort_view.ask_ok_cancel", return_value=True):
            SortView._import_comparisons(app)

        app._render_pair.assert_not_called()
        app._render_ranking.assert_not_called()
        app._update_controls.assert_not_called()
        app._set_import_status.assert_called_once()
        text, color = app._set_import_status.call_args.args
        self.assertIn("Brak nowych porównań", text)
        self.assertEqual(color, MUTED)

    def test_cancelled_import_does_nothing(self):
        app = self.make_app()

        with patch("ui.sort_view.ask_ok_cancel", return_value=False):
            SortView._import_comparisons(app)

        app.session.import_comparisons.assert_not_called()
        app._set_import_status.assert_not_called()

    def test_import_error_is_reported(self):
        app = self.make_app(error=RuntimeError("db locked"))

        with patch("ui.sort_view.ask_ok_cancel", return_value=True):
            SortView._import_comparisons(app)

        app._set_import_status.assert_called_once()
        text, color = app._set_import_status.call_args.args
        self.assertIn("Nie udało się zaimportować porównań", text)
        self.assertIn("db locked", text)
        self.assertEqual(color, WARN)
        app._render_pair.assert_not_called()

    def test_import_is_ignored_while_publishing(self):
        app = self.make_app()
        app._publishing = True

        with patch("ui.sort_view.ask_ok_cancel") as askokcancel:
            SortView._import_comparisons(app)

        askokcancel.assert_not_called()
        app.session.import_comparisons.assert_not_called()


if __name__ == "__main__":
    unittest.main()
