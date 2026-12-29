import tests  # noqa: F401
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from elo import EloConfig, EloUpdate
from models import (
    UNDO_IMPORTED,
    UNDO_NO_COMPARISON,
    UNDO_OK,
    UNDO_STATE_CHANGED,
    UNDO_TOO_OLD,
    UNDO_UNAVAILABLE,
    PlaylistItem,
    UndoComparisonResult,
)
from repository import Repository
from sorter import SortSession
from ui.sort_view import SortView
from ui.translations import SUPPORTED_LANGUAGES, tr


def _item(position, key):
    return PlaylistItem(
        item_key=f"{key}#{position}",
        position=position,
        track_key=key,
        track_id=key,
        uri=f"spotify:track:{key}",
        name=f"Track {key}",
        artists="Artist",
        image_url=None,
        duration_ms=200000,
        is_local=False,
        is_duplicate=False,
    )


def _rating_value(repo, playlist_id, key):
    return float(
        repo.conn.execute(
            "SELECT rating FROM ratings WHERE playlist_id = ? AND track_key = ?",
            (playlist_id, key),
        ).fetchone()[0]
    )


def _vote(repo, playlist_id, left, right, winner, rating_left_after, rating_right_after, now):
    before_left = _rating_value(repo, playlist_id, left)
    before_right = _rating_value(repo, playlist_id, right)
    update = EloUpdate(
        rating_a=rating_left_after,
        rating_b=rating_right_after,
        k_a=20.0,
        k_b=20.0,
        expected_a=0.5,
        expected_b=0.5,
        score_a=1.0 if winner == left else 0.0 if winner == right else 0.5,
        score_b=1.0 if winner == right else 0.0 if winner == left else 0.5,
    )
    return repo.record_vote(
        playlist_id,
        left,
        right,
        winner,
        before_left,
        before_right,
        update,
        now=now,
    )


class RepositoryUndoTests(unittest.TestCase):
    NOW = "2026-12-29T12:00:00+00:00"

    def setUp(self):
        self.repo = Repository(":memory:")
        self.addCleanup(self.repo.close)
        self.playlist = "PL1"
        self.repo.sync_playlist(
            self.playlist,
            "Test",
            [_item(0, "A"), _item(1, "B"), _item(2, "C")],
            initial_rating=1500.0,
        )

    def _ratings(self, playlist=None):
        rows = self.repo.conn.execute(
            "SELECT track_key, rating, games, wins, losses, marked_for_removal "
            "FROM ratings WHERE playlist_id = ? ORDER BY track_key",
            (playlist or self.playlist,),
        ).fetchall()
        return {
            row["track_key"]: (
                row["rating"],
                row["games"],
                row["wins"],
                row["losses"],
                row["marked_for_removal"],
            )
            for row in rows
        }

    def _comparison_count(self, playlist=None):
        return self.repo.conn.execute(
            "SELECT COUNT(*) FROM comparisons WHERE playlist_id = ?",
            (playlist or self.playlist,),
        ).fetchone()[0]

    def test_win_restores_ratings_counters_and_deletes_comparison(self):
        _vote(self.repo, self.playlist, "A", "B", "A", 1510.0, 1490.0, self.NOW)

        result = self.repo.undo_last_comparison(
            self.playlist, now="2026-12-29T12:05:00+00:00"
        )

        self.assertEqual(result.status, UNDO_OK)
        self.assertEqual(result.track_a_key, "A")
        self.assertEqual(result.track_b_key, "B")
        ratings = self._ratings()
        self.assertEqual(ratings["A"][:4], (1500.0, 0, 0, 0))
        self.assertEqual(ratings["B"][:4], (1500.0, 0, 0, 0))
        self.assertEqual(ratings["C"][:4], (1500.0, 0, 0, 0))
        self.assertEqual(self._comparison_count(), 0)

    def test_draw_restores_ratings_and_games_but_not_win_loss(self):
        _vote(self.repo, self.playlist, "A", "B", None, 1505.0, 1495.0, self.NOW)

        result = self.repo.undo_last_comparison(
            self.playlist, now="2026-12-29T12:01:00+00:00"
        )

        self.assertEqual(result.status, UNDO_OK)
        ratings = self._ratings()
        self.assertEqual(ratings["A"][:4], (1500.0, 0, 0, 0))
        self.assertEqual(ratings["B"][:4], (1500.0, 0, 0, 0))

    def test_undo_restores_previous_counters_after_several_votes(self):
        _vote(self.repo, self.playlist, "A", "B", "A", 1510.0, 1490.0, self.NOW)
        _vote(
            self.repo,
            self.playlist,
            "C",
            "B",
            "C",
            1510.0,
            1480.0,
            "2026-12-29T12:00:10+00:00",
        )
        result = self.repo.undo_last_comparison(
            self.playlist, now="2026-12-29T12:01:00+00:00"
        )

        self.assertEqual(result.status, UNDO_OK)
        ratings = self._ratings()
        self.assertEqual(ratings["A"][:4], (1510.0, 1, 1, 0))
        self.assertEqual(ratings["B"][:4], (1490.0, 1, 0, 1))
        self.assertEqual(ratings["C"][:4], (1500.0, 0, 0, 0))
        self.assertEqual(self._comparison_count(), 1)

    def test_multiple_undos_walk_back_while_within_window(self):
        _vote(self.repo, self.playlist, "A", "B", "A", 1510.0, 1490.0, self.NOW)
        _vote(
            self.repo,
            self.playlist,
            "A",
            "C",
            "C",
            1500.0,
            1510.0,
            "2026-12-29T12:02:00+00:00",
        )

        first = self.repo.undo_last_comparison(
            self.playlist, now="2026-12-29T12:05:00+00:00"
        )
        second = self.repo.undo_last_comparison(
            self.playlist, now="2026-12-29T12:05:01+00:00"
        )

        self.assertEqual((first.status, second.status), (UNDO_OK, UNDO_OK))
        self.assertEqual(self._ratings()["A"][:4], (1500.0, 0, 0, 0))
        self.assertEqual(self._ratings()["B"][:4], (1500.0, 0, 0, 0))
        self.assertEqual(self._ratings()["C"][:4], (1500.0, 0, 0, 0))
        self.assertEqual(self._comparison_count(), 0)

    def test_too_old_comparison_is_rejected_without_changes(self):
        _vote(self.repo, self.playlist, "A", "B", "A", 1510.0, 1490.0, self.NOW)
        before = self._ratings()

        result = self.repo.undo_last_comparison(
            self.playlist, now="2026-12-29T12:10:01+00:00"
        )

        self.assertEqual(result.status, UNDO_TOO_OLD)
        self.assertEqual(self._ratings(), before)
        self.assertEqual(self._comparison_count(), 1)

    def test_exactly_window_minutes_is_still_allowed(self):
        _vote(self.repo, self.playlist, "A", "B", "A", 1510.0, 1490.0, self.NOW)

        result = self.repo.undo_last_comparison(
            self.playlist, now="2026-12-29T12:10:00+00:00"
        )

        self.assertEqual(result.status, UNDO_OK)

    def test_custom_window_minutes(self):
        _vote(self.repo, self.playlist, "A", "B", "A", 1510.0, 1490.0, self.NOW)

        result = self.repo.undo_last_comparison(
            self.playlist,
            now="2026-12-29T12:02:00+00:00",
            max_age_minutes=1,
        )

        self.assertEqual(result.status, UNDO_TOO_OLD)

    def test_no_comparison_is_rejected(self):
        result = self.repo.undo_last_comparison(self.playlist, now=self.NOW)
        self.assertEqual(result.status, UNDO_NO_COMPARISON)

    def test_invalid_timestamp_is_rejected(self):
        _vote(self.repo, self.playlist, "A", "B", "A", 1510.0, 1490.0, self.NOW)
        with self.repo.conn:
            self.repo.conn.execute(
                "UPDATE comparisons SET created_at = 'not-a-date' WHERE playlist_id = ?",
                (self.playlist,),
            )

        result = self.repo.undo_last_comparison(self.playlist, now=self.NOW)

        self.assertEqual(result.status, UNDO_TOO_OLD)
        self.assertEqual(self._comparison_count(), 1)

    def test_removed_or_inactive_track_is_rejected(self):
        _vote(self.repo, self.playlist, "A", "B", "A", 1510.0, 1490.0, self.NOW)
        self.repo.sync_playlist(
            self.playlist,
            "Test",
            [_item(0, "A"), _item(1, "C")],
            initial_rating=1500.0,
        )
        before = self._ratings()

        result = self.repo.undo_last_comparison(
            self.playlist, now="2026-12-29T12:01:00+00:00"
        )

        self.assertEqual(result.status, UNDO_UNAVAILABLE)
        self.assertEqual(self._ratings(), before)
        self.assertEqual(self._comparison_count(), 1)

    def test_alias_resolution_restores_current_key(self):
        _vote(self.repo, self.playlist, "A", "B", "A", 1510.0, 1490.0, self.NOW)
        with self.repo.conn:
            self.repo.conn.execute(
                "UPDATE ratings SET track_key = 'B2' "
                "WHERE playlist_id = ? AND track_key = 'B'",
                (self.playlist,),
            )
            self.repo.conn.execute(
                "INSERT INTO track_aliases (playlist_id, alias_key, canonical_key) "
                "VALUES (?, 'B', 'B2')",
                (self.playlist,),
            )

        result = self.repo.undo_last_comparison(
            self.playlist, now="2026-12-29T12:01:00+00:00"
        )

        self.assertEqual(result.status, UNDO_OK)
        self.assertEqual(result.track_a_key, "A")
        self.assertEqual(result.track_b_key, "B2")
        self.assertEqual(self._ratings()["A"][:4], (1500.0, 0, 0, 0))
        self.assertEqual(self._ratings()["B2"][:4], (1500.0, 0, 0, 0))
        self.assertEqual(self._comparison_count(), 0)

    def test_imported_latest_comparison_is_rejected(self):
        other = "PL2"
        self.repo.sync_playlist(
            other,
            "Other",
            [_item(0, "A"), _item(1, "B")],
            initial_rating=1500.0,
        )
        _vote(self.repo, other, "A", "B", "A", 1510.0, 1490.0, self.NOW)
        self.repo.import_comparisons(
            self.playlist,
            group_duplicates_by_name=False,
            now="2026-12-29T12:00:30+00:00",
        )
        before = self._ratings()

        result = self.repo.undo_last_comparison(
            self.playlist, now="2026-12-29T12:01:00+00:00"
        )

        self.assertEqual(result.status, UNDO_IMPORTED)
        self.assertEqual(self._ratings(), before)
        self.assertEqual(self._comparison_count(), 1)

    def test_changed_rating_after_vote_is_rejected(self):
        _vote(self.repo, self.playlist, "A", "B", "A", 1510.0, 1490.0, self.NOW)
        with self.repo.conn:
            self.repo.conn.execute(
                "UPDATE ratings SET rating = 1555.0 "
                "WHERE playlist_id = ? AND track_key = 'A'",
                (self.playlist,),
            )
        before = self._ratings()

        result = self.repo.undo_last_comparison(
            self.playlist, now="2026-12-29T12:01:00+00:00"
        )

        self.assertEqual(result.status, UNDO_STATE_CHANGED)
        self.assertEqual(self._ratings(), before)
        self.assertEqual(self._comparison_count(), 1)

    def test_removal_marks_are_not_changed_by_undo(self):
        update = EloUpdate(
            rating_a=1510.0,
            rating_b=1490.0,
            k_a=20.0,
            k_b=20.0,
            expected_a=0.5,
            expected_b=0.5,
            score_a=1.0,
            score_b=0.0,
        )
        self.repo.record_vote(
            self.playlist,
            "A",
            "B",
            "A",
            1500.0,
            1500.0,
            update,
            now=self.NOW,
            removal_marks={"A": True, "B": False},
        )

        result = self.repo.undo_last_comparison(
            self.playlist, now="2026-12-29T12:01:00+00:00"
        )

        self.assertEqual(result.status, UNDO_OK)
        ratings = self._ratings()
        self.assertEqual(ratings["A"][4], 1)
        self.assertEqual(ratings["B"][4], 0)
        self.assertEqual(ratings["A"][:4], (1500.0, 0, 0, 0))

    def test_undo_only_considers_current_playlist(self):
        other = "PL2"
        self.repo.sync_playlist(
            other,
            "Other",
            [_item(0, "A"), _item(1, "B")],
            initial_rating=1500.0,
        )
        _vote(self.repo, self.playlist, "A", "B", "A", 1510.0, 1490.0, self.NOW)
        _vote(
            self.repo,
            other,
            "A",
            "B",
            "B",
            1490.0,
            1510.0,
            "2026-12-29T12:00:05+00:00",
        )

        result = self.repo.undo_last_comparison(
            self.playlist, now="2026-12-29T12:01:00+00:00"
        )

        self.assertEqual(result.status, UNDO_OK)
        self.assertEqual(self._comparison_count(), 0)
        self.assertEqual(self._comparison_count(other), 1)
        self.assertEqual(self._ratings()["A"][:4], (1500.0, 0, 0, 0))
        self.assertEqual(self._ratings(other)["B"][:4], (1510.0, 1, 1, 0))


class SessionUndoTests(unittest.TestCase):
    NOW = "2026-12-29T12:00:00+00:00"

    def setUp(self):
        self.repo = Repository(":memory:")
        self.addCleanup(self.repo.close)
        self.playlist = "PL1"
        self.repo.sync_playlist(
            self.playlist,
            "Test",
            [_item(0, "A"), _item(1, "B"), _item(2, "C")],
            initial_rating=1500.0,
        )

    def test_undo_restores_previous_pair_and_progress(self):
        session = SortSession(self.repo, self.playlist, elo_config=EloConfig())
        left_before = session.left.track_key
        right_before = session.right.track_key

        session.record_vote("left")

        self.assertEqual(session._matchmaking_state.tournament_games_played, 1)
        self.assertEqual(session.progress.votes, 1)

        result = session.undo_last_vote(now="2026-12-29T12:01:00+00:00")

        self.assertEqual(result.status, UNDO_OK)
        self.assertEqual((session.left.track_key, session.right.track_key), (left_before, right_before))
        self.assertEqual(session.progress.votes, 0)
        self.assertEqual(session.progress.games_floor, 0)
        self.assertEqual(session.progress.ready_count, 0)
        self.assertEqual(session._matchmaking_state.tournament_games_played, 0)
        ratings = {track.track_key: track for track in session.active_tracks}
        self.assertEqual(ratings[left_before].rating, 1500.0)
        self.assertEqual(ratings[right_before].rating, 1500.0)
        self.assertEqual(ratings[left_before].games, 0)
        self.assertEqual(ratings[right_before].games, 0)

    def test_tournament_counter_decrements_without_going_below_zero(self):
        session = SortSession(self.repo, self.playlist, elo_config=EloConfig())
        session.record_vote("left")
        session.record_vote("right")
        self.assertEqual(session._matchmaking_state.tournament_games_played, 2)

        session.undo_last_vote(now="2026-12-29T12:01:00+00:00")
        self.assertEqual(session._matchmaking_state.tournament_games_played, 1)
        session.undo_last_vote(now="2026-12-29T12:01:01+00:00")
        self.assertEqual(session._matchmaking_state.tournament_games_played, 0)
        session._matchmaking_state.tournament_games_played = 0
        session.record_vote("left")
        session.undo_last_vote(now="2026-12-29T12:01:02+00:00")
        self.assertEqual(session._matchmaking_state.tournament_games_played, 0)

    def test_failed_undo_does_not_change_pair_or_progress(self):
        session = SortSession(self.repo, self.playlist, elo_config=EloConfig())
        left_before = session.left
        right_before = session.right

        result = session.undo_last_vote(now="2026-12-29T12:01:00+00:00")

        self.assertEqual(result.status, UNDO_NO_COMPARISON)
        self.assertIs(session.left, left_before)
        self.assertIs(session.right, right_before)
        self.assertEqual(session.progress.votes, 0)

    def test_undo_works_after_session_restart(self):
        first = SortSession(self.repo, self.playlist, elo_config=EloConfig())
        left_before = first.left.track_key
        right_before = first.right.track_key
        # Reconstruct through the repository to control created_at.
        _vote(self.repo, self.playlist, left_before, right_before, None, 1500.0, 1500.0, self.NOW)
        second = SortSession(self.repo, self.playlist, elo_config=EloConfig())

        result = second.undo_last_vote(now="2026-12-29T12:01:00+00:00")

        self.assertEqual(result.status, UNDO_OK)
        self.assertEqual((second.left.track_key, second.right.track_key), (left_before, right_before))
        self.assertEqual(second.progress.votes, 0)


class _FakeVar:
    def __init__(self, value=""):
        self.value = value

    def get(self):
        return self.value

    def set(self, value):
        self.value = value


class SortViewUndoTests(unittest.TestCase):
    def _view(self, result):
        app = object.__new__(SortView)
        app.language = "pl"
        app._publishing = False
        app._publish_waiting_for_vote = True
        app._undo_blocked_until_vote = False
        app._ranking_highlights = {"A": "#f0b232"}
        app.last_vote_var = _FakeVar("last")
        app.undo_status_var = _FakeVar("")
        app._last_vote_ts = 123.0
        app.session = SimpleNamespace(
            undo_last_vote=Mock(return_value=result),
            left="LEFT",
            right="RIGHT",
        )
        app._set_undo_status = Mock()
        app._update_undo_button = Mock()
        app._render_pair = Mock()
        app._render_ranking = Mock()
        app._update_controls = Mock()
        return app

    def test_successful_undo_clears_highlights_unlocks_publish_and_rerenders(self):
        result = UndoComparisonResult(UNDO_OK, comparison_id=7)
        app = self._view(result)

        SortView._undo(app)

        app.session.undo_last_vote.assert_called_once_with()
        app._render_pair.assert_called_once_with("LEFT", "RIGHT")
        app._render_ranking.assert_called_once_with()
        app._update_controls.assert_called_once_with()
        app._update_undo_button.assert_called_once_with()
        self.assertFalse(app._publish_waiting_for_vote)
        self.assertFalse(app._undo_blocked_until_vote)
        self.assertEqual(app._ranking_highlights, {})
        self.assertEqual(app.last_vote_var.get(), "")
        self.assertEqual(app._last_vote_ts, 0.0)
        app._set_undo_status.assert_called_once_with(
            tr("sort.undo_success", "pl"), "#1DB954"
        )

    def test_failed_undo_shows_message_and_blocks_until_next_vote(self):
        cases = (
            (UNDO_NO_COMPARISON, "undo.no_comparison"),
            (UNDO_TOO_OLD, "undo.too_old"),
            (UNDO_IMPORTED, "undo.imported"),
            (UNDO_UNAVAILABLE, "undo.unavailable"),
            (UNDO_STATE_CHANGED, "undo.changed"),
        )
        for status, key in cases:
            with self.subTest(status=status):
                app = self._view(UndoComparisonResult(status))
                SortView._undo(app)
                self.assertTrue(app._undo_blocked_until_vote)
                app._update_undo_button.assert_called_once_with()
                app._render_pair.assert_not_called()
                app._update_controls.assert_not_called()
                text, color = app._set_undo_status.call_args.args
                self.assertIn(tr(key, "pl", minutes=10).split(":")[0], text)
                self.assertEqual(color, "#f0b232")

    def test_blocked_undo_is_ignored_until_next_vote(self):
        app = self._view(UndoComparisonResult(UNDO_OK))
        app._undo_blocked_until_vote = True

        SortView._undo(app)

        app.session.undo_last_vote.assert_not_called()
        app._set_undo_status.assert_not_called()

    def test_undo_during_publish_is_ignored(self):
        app = self._view(UndoComparisonResult(UNDO_OK))
        app._publishing = True

        SortView._undo(app)

        app.session.undo_last_vote.assert_not_called()
        app._update_undo_button.assert_not_called()

    def test_undo_button_enabled_state_respects_lock_and_block(self):
        app = object.__new__(SortView)
        app.undo_button = Mock()
        app._refresh_tooltips_hover = Mock()
        app._publishing = False
        app._undo_blocked_until_vote = False
        SortView._update_undo_button(app)
        app.undo_button.configure.assert_called_with(state="normal")
        app._refresh_tooltips_hover.assert_called_once_with()

        app._publishing = True
        app.undo_button.configure.reset_mock()
        SortView._update_undo_button(app)
        app.undo_button.configure.assert_called_with(state="disabled")

        app._publishing = False
        app._undo_blocked_until_vote = True
        app.undo_button.configure.reset_mock()
        SortView._update_undo_button(app)
        app.undo_button.configure.assert_called_with(state="disabled")


class UndoTranslationTests(unittest.TestCase):
    def test_undo_translations_exist_in_both_languages(self):
        keys = (
            "sort.undo",
            "sort.tip_undo",
            "sort.undo_success",
            "undo.no_comparison",
            "undo.too_old",
            "undo.imported",
            "undo.unavailable",
            "undo.changed",
            "undo.unknown",
        )
        for language in SUPPORTED_LANGUAGES:
            for key in keys:
                with self.subTest(language=language, key=key):
                    self.assertTrue(tr(key, language).strip())
            self.assertIn("Ctrl+Z", tr("sort.tip_undo", language, shortcut="Ctrl+Z"))
            self.assertIn("10", tr("undo.too_old", language, minutes=10))

    def test_matchmaking_help_mentions_mini_tournament_undo_caveat(self):
        for language in SUPPORTED_LANGUAGES:
            with self.subTest(language=language):
                help_text = tr("sort.matchmaking_help", language).lower()
                self.assertIn("undo" if language == "en" else "cofani", help_text)
                self.assertIn("mini-tournament" if language == "en" else "mini-turniej", help_text)


if __name__ == "__main__":
    unittest.main()
