import tests  # noqa: F401
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from matcher import get_matchmaking_methods
from models import UNDO_OK, UndoComparisonResult
from ui.sort_view import SortView


class _FakeVar:
    def __init__(self, value=False):
        self.value = value
        self.callbacks = []

    def get(self):
        return self.value

    def set(self, value):
        self.value = value
        for callback in list(self.callbacks):
            callback(None, None, None)


class _FakeWidget:
    def __init__(self):
        self.options = {}
        self.text = None
        self.copy_text = None

    def configure(self, **kwargs):
        self.options.update(kwargs)

    def cget(self, key):
        return self.options.get(key)

    def set_text(self, text, copy_text=None):
        self.text = text
        self.copy_text = copy_text


class _FakeLanguageToggle:
    def set_language(self, language):
        self.language = language


def _track(key="A", marked=False):
    return SimpleNamespace(
        track_key=key,
        track_id=key,
        uri=f"spotify:track:{key}",
        name=f"Song {key}",
        artists="Artist",
        duration_ms=200000,
        is_local=False,
        marked_for_removal=marked,
        rating=1500.0,
        games=0,
    )


def _card():
    return {
        "title": _FakeWidget(),
        "artist": _FakeWidget(),
        "meta": _FakeWidget(),
        "elo": _FakeWidget(),
        "remove_var": _FakeVar(False),
        "remove_checkbox": _FakeWidget(),
        "button": _FakeWidget(),
        "play0": _FakeWidget(),
        "play_quarter": _FakeWidget(),
        "play1": _FakeWidget(),
    }


class RemovalPendingMarkTests(unittest.TestCase):
    def make_app(self, left=None, right=None, pending=None):
        app = object.__new__(SortView)
        app.language = "pl"
        app.playback = None
        app.track_availability = {}
        app.cards = {"left": _card(), "right": _card()}
        app.session = SimpleNamespace(
            left=left if left is not None else _track("A"),
            right=right if right is not None else _track("B"),
        )
        app._pending_removal_marks = {} if pending is None else dict(pending)
        app._card_track_keys = {"left": None, "right": None}
        app._rendering_removal_cards = False
        app._fit_title = lambda title: title
        app._load_cover = Mock()
        app._refresh_tooltips_hover = Mock()
        for side in ("left", "right"):
            app.cards[side]["remove_var"].callbacks.append(
                lambda *_args, card_side=side: SortView._on_removal_toggled(
                    app, card_side
                )
            )
        return app

    def test_programmatic_render_does_not_record_pending_marks(self):
        app = self.make_app(
            left=_track("A", marked=True),
            right=_track("B", marked=False),
        )

        SortView._render_pair(app, app.session.left, app.session.right)

        self.assertEqual(app._pending_removal_marks, {})
        self.assertTrue(app.cards["left"]["remove_var"].get())
        self.assertFalse(app.cards["right"]["remove_var"].get())

    def test_pending_marks_survive_rerender_and_vote_uses_them(self):
        app = self.make_app(
            left=_track("A", marked=True),
            right=_track("B", marked=False),
        )
        SortView._render_pair(app, app.session.left, app.session.right)

        app.cards["left"]["remove_var"].set(False)
        app.cards["right"]["remove_var"].set(True)
        self.assertEqual(app._pending_removal_marks, {"A": False, "B": True})

        SortView._render_pair(app, app.session.left, app.session.right)

        self.assertFalse(app.cards["left"]["remove_var"].get())
        self.assertTrue(app.cards["right"]["remove_var"].get())
        self.assertEqual(app._pending_removal_marks, {"A": False, "B": True})

    def test_language_change_keeps_unsaved_removal_marks(self):
        app = self.make_app(
            left=_track("A", marked=True),
            right=_track("B", marked=False),
        )
        app.playlist_name = "PL"
        app.root = SimpleNamespace(title=Mock())
        app.language_toggle = _FakeLanguageToggle()
        app.matchmaking_selector = _FakeWidget()
        app.matchmaking_var = _FakeVar()
        app._matchmaking_key = get_matchmaking_methods()[0].key
        app.matchmaking_label = _FakeWidget()
        app.auto_pause_checkbox = _FakeWidget()
        app.pause_button = _FakeWidget()
        app.draw_button = _FakeWidget()
        app.publish_button = _FakeWidget()
        app.reset_button = _FakeWidget()
        app.reset_removal_button = _FakeWidget()
        app.ranking_title_label = _FakeWidget()
        app.last_vote_var = _FakeVar("")
        app.publish_status_var = _FakeVar("")
        app.reset_status_var = _FakeVar("")
        app.import_status_var = _FakeVar("")
        app._render_ranking = Mock()
        app._refresh_playback_status_language = Mock()
        app._update_controls = Mock()

        SortView._render_pair(app, app.session.left, app.session.right)
        app.cards["left"]["remove_var"].set(False)
        app.cards["right"]["remove_var"].set(True)

        SortView.set_language(app, "en")

        app._render_ranking.assert_called_once_with()
        self.assertEqual(app.language, "en")
        self.assertFalse(app.cards["left"]["remove_var"].get())
        self.assertTrue(app.cards["right"]["remove_var"].get())
        self.assertEqual(app._pending_removal_marks, {"A": False, "B": True})

    def test_clearing_pending_marks_is_noop_when_attribute_missing(self):
        app = object.__new__(SortView)

        SortView._clear_pending_removal_marks(app)

    def _make_vote_app(self, pending, vote_error=None):
        app = object.__new__(SortView)
        app.root = object()
        app.language = "pl"
        app._publishing = False
        app._playback_active = False
        app.auto_pause_var = _FakeVar(False)
        app._last_vote_ts = 0.0
        app._publish_waiting_for_vote = True
        app._undo_blocked_until_vote = False
        app._ranking_highlights = {}
        app.reset_status_var = _FakeVar("")
        app._set_reset_status = Mock()
        app.last_vote_var = _FakeVar("")
        app._render_pair = Mock()
        app._render_ranking = Mock()
        app._update_controls = Mock()
        app._update_undo_button = Mock()
        app._request_pause = Mock()
        app.cards = {
            "left": {"remove_var": _FakeVar(False)},
            "right": {"remove_var": _FakeVar(True)},
        }
        app._pending_removal_marks = dict(pending)
        left = SimpleNamespace(track_key="A", name="Left")
        right = SimpleNamespace(track_key="B", name="Right")
        result = SimpleNamespace(
            is_draw=True,
            winner_key=None,
            loser_key=None,
            winner_name=None,
            loser_name=None,
            winner_rating_before=1500.0,
            winner_rating_after=1500.0,
            loser_rating_before=1500.0,
            loser_rating_after=1500.0,
            left=left,
            right=right,
        )
        if vote_error is not None:
            record_vote = Mock(side_effect=vote_error)
        else:
            record_vote = Mock(return_value=result)
        app.session = SimpleNamespace(left=left, right=right, record_vote=record_vote)
        return app

    def test_successful_vote_saves_marks_and_clears_pending_state(self):
        app = self._make_vote_app({"A": False, "B": True})

        SortView._vote(app, "left")

        app.session.record_vote.assert_called_once_with(
            "left", removal_marks={"A": False, "B": True}
        )
        self.assertEqual(app._pending_removal_marks, {})

    def test_failed_vote_keeps_pending_marks(self):
        app = self._make_vote_app({"A": False}, vote_error=RuntimeError("db"))

        with patch("ui.sort_view.showwarning"):
            SortView._vote(app, "left")

        self.assertEqual(app._pending_removal_marks, {"A": False})
        app._render_pair.assert_not_called()

    def test_successful_undo_clears_pending_marks(self):
        app = object.__new__(SortView)
        app.language = "pl"
        app._publishing = False
        app._publish_waiting_for_vote = True
        app._undo_blocked_until_vote = False
        app._ranking_highlights = {}
        app._pending_removal_marks = {"A": True, "B": False}
        app.last_vote_var = _FakeVar("")
        app.undo_status_var = _FakeVar("")
        app._last_vote_ts = 123.0
        app._set_undo_status = Mock()
        app._update_undo_button = Mock()
        app._render_pair = Mock()
        app._render_ranking = Mock()
        app._update_controls = Mock()
        app.session = SimpleNamespace(
            undo_last_vote=Mock(return_value=UndoComparisonResult(UNDO_OK)),
            left="LEFT",
            right="RIGHT",
        )

        SortView._undo(app)

        self.assertEqual(app._pending_removal_marks, {})
        app._render_pair.assert_called_once_with("LEFT", "RIGHT")

    def test_reset_removal_marks_clears_pending_marks(self):
        app = object.__new__(SortView)
        app.root = object()
        app.language = "pl"
        app._publishing = False
        app._pending_removal_marks = {"A": True}
        app._set_reset_status = Mock()
        app._render_pair = Mock()
        app._render_ranking = Mock()
        app.session = SimpleNamespace(
            playlist_id="PL",
            repo=SimpleNamespace(reset_removal_marks=Mock(return_value=1)),
            left=_track("A", marked=False),
            right=_track("B", marked=False),
            refresh_current_pair=Mock(),
        )

        with patch("ui.sort_view.ask_ok_cancel", return_value=True):
            SortView._reset_removal_marks(app)

        self.assertEqual(app._pending_removal_marks, {})
        app._render_pair.assert_called_once()

    def test_finish_publish_clears_pending_marks_after_reload(self):
        app = object.__new__(SortView)
        app.root = object()
        app.language = "pl"
        app._pending_removal_marks = {"A": True}
        app._publish_waiting_for_vote = False
        app._publish_local_marked_count = 0
        app._set_controls_locked = Mock()
        app._render_pair = Mock()
        app._render_ranking = Mock()
        app._update_controls = Mock()
        app._set_publish_status = Mock()
        app.session = SimpleNamespace(
            left=None,
            right=None,
            reload=Mock(),
        )

        SortView._finish_publish(
            app, result=None, error_code="unknown", error_detail="API error"
        )

        self.assertEqual(app._pending_removal_marks, {})
        app.session.reload.assert_called_once_with()
        app._render_pair.assert_called_once_with(None, None)


if __name__ == "__main__":
    unittest.main()
