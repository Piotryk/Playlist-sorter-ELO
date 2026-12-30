import tests  # noqa: F401
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

import defaults
from defaults import (
    MIN_TRACK_DURATION_FOR_MINUTE_SEEK_MS,
    PLAY_FROM_MINUTE_MS,
    VOTE_DEBOUNCE_SECONDS,
)
from ui.shortcuts import SHORTCUTS
from ui.sort_view import SortView, can_seek_from_minute


class _FakeWidget:
    def __init__(self):
        self.options = {}
        self.text = None

    def configure(self, **kwargs):
        self.options.update(kwargs)

    def cget(self, key):
        return self.options.get(key)

    def set_text(self, text, copy_text=None):
        self.text = text


class _FakeVar:
    def __init__(self, value=None):
        self.value = value

    def get(self):
        return self.value

    def set(self, value):
        self.value = value


class _FakeLanguageToggle:
    def set_enabled(self, enabled):
        self.enabled = bool(enabled)


def _track(key="T1", duration_ms=200000, **overrides):
    values = dict(
        track_key=key,
        track_id=key,
        uri=f"spotify:track:{key}",
        name=f"Song {key}",
        artists="Artist",
        duration_ms=duration_ms,
        is_local=False,
        marked_for_removal=False,
        rating=1500.0,
        games=0,
    )
    values.update(overrides)
    return SimpleNamespace(**values)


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


class MinuteSeekTimingTests(unittest.TestCase):
    def test_defaults_expose_playback_and_vote_timings(self):
        self.assertEqual(defaults.PLAY_FROM_START_MS, 0)
        self.assertEqual(PLAY_FROM_MINUTE_MS, 60_000)
        self.assertEqual(MIN_TRACK_DURATION_FOR_MINUTE_SEEK_MS, 75_000)
        self.assertEqual(VOTE_DEBOUNCE_SECONDS, 0.15)

    def test_shortcuts_use_defaults_offsets(self):
        self.assertEqual(
            SHORTCUTS["play_minute_left"].argument, ("left", PLAY_FROM_MINUTE_MS)
        )
        self.assertEqual(
            SHORTCUTS["play_minute_right"].argument, ("right", PLAY_FROM_MINUTE_MS)
        )
        self.assertEqual(
            SHORTCUTS["play_start_left"].argument,
            ("left", defaults.PLAY_FROM_START_MS),
        )

    def test_can_seek_from_minute_boundaries(self):
        cases = (
            (0, True),
            (-1, True),
            (None, True),
            (74_999, False),
            (75_000, True),
            (200_000, True),
        )
        for duration_ms, expected in cases:
            with self.subTest(duration_ms=duration_ms):
                track = SimpleNamespace(duration_ms=duration_ms)
                self.assertEqual(can_seek_from_minute(track), expected)
        self.assertFalse(can_seek_from_minute(None))

    def test_play_blocks_minute_seek_below_threshold_and_allows_boundary(self):
        app = object.__new__(SortView)
        app.language = "pl"
        app._publishing = False
        app.playback = SimpleNamespace(play=Mock())
        app._playback_pending = 0
        app._playback_active = False
        app.track_availability = {}
        app._set_playback_status = Mock()

        short_track = _track("T1", duration_ms=74_999)
        app.session = SimpleNamespace(left=short_track, right=None)
        SortView._play(app, "left", PLAY_FROM_MINUTE_MS)
        app.playback.play.assert_not_called()
        self.assertEqual(app._playback_pending, 0)

        app.session = SimpleNamespace(left=short_track, right=None)
        with patch("ui.sort_view.threading.Thread") as thread_cls:
            SortView._play(app, "left", PLAY_FROM_MINUTE_MS - 1)
        thread_cls.assert_called_once()
        thread_cls.return_value.start.assert_called_once_with()
        self.assertEqual(app._playback_pending, 1)

        app._playback_pending = 0
        boundary_track = _track("T1", duration_ms=75_000)
        app.session = SimpleNamespace(left=boundary_track, right=None)
        with patch("ui.sort_view.threading.Thread") as thread_cls:
            SortView._play(app, "left", PLAY_FROM_MINUTE_MS)
        thread_cls.assert_called_once()
        self.assertEqual(
            thread_cls.call_args.kwargs["args"],
            (boundary_track.name, boundary_track.uri, PLAY_FROM_MINUTE_MS),
        )
        thread_cls.return_value.start.assert_called_once_with()
        self.assertEqual(app._playback_pending, 1)

    def test_play_blocking_reads_threshold_from_defaults_module(self):
        app = object.__new__(SortView)
        app.language = "pl"
        app._publishing = False
        app.playback = SimpleNamespace(play=Mock())
        app._playback_pending = 0
        app._playback_active = False
        app.track_availability = {}
        app._set_playback_status = Mock()
        app.session = SimpleNamespace(
            left=_track("T1", duration_ms=80_000), right=None
        )

        with patch("ui.sort_view.MIN_TRACK_DURATION_FOR_MINUTE_SEEK_MS", 90_000):
            SortView._play(app, "left", PLAY_FROM_MINUTE_MS)

        self.assertEqual(app._playback_pending, 0)

    def test_render_card_minute_button_matches_threshold(self):
        app = object.__new__(SortView)
        app.language = "pl"
        app.playback = object()
        app.track_availability = {}
        app.cards = {"left": _card(), "right": _card()}
        app._fit_title = lambda title: title
        app._load_cover = Mock()
        app._refresh_tooltips_hover = Mock()

        SortView._render_card(app, "left", _track("T1", duration_ms=74_999))
        self.assertEqual(app.cards["left"]["play1"].cget("state"), "disabled")

        SortView._render_card(app, "left", _track("T1", duration_ms=75_000))
        self.assertEqual(app.cards["left"]["play1"].cget("state"), "normal")

        with patch("ui.sort_view.MIN_TRACK_DURATION_FOR_MINUTE_SEEK_MS", 90_000):
            SortView._render_card(app, "left", _track("T1", duration_ms=80_000))
        self.assertEqual(app.cards["left"]["play1"].cget("state"), "disabled")

    def test_controls_lock_minute_button_matches_threshold(self):
        app = object.__new__(SortView)
        app.playback = object()
        app.track_availability = {}
        app.session = SimpleNamespace(
            left=_track("T1", duration_ms=74_999),
            right=_track("T2", duration_ms=75_000),
        )
        app.cards = {"left": _card(), "right": _card()}
        app.pause_button = _FakeWidget()
        app.language_toggle = _FakeLanguageToggle()
        app.reset_button = _FakeWidget()
        app.reset_removal_button = _FakeWidget()
        app.draw_button = _FakeWidget()
        app.publish_button = _FakeWidget()
        app._publish_waiting_for_vote = False
        app._update_publish_button = Mock()

        SortView._set_controls_locked(app, False)

        self.assertEqual(app.cards["left"]["play1"].cget("state"), "disabled")
        self.assertEqual(app.cards["right"]["play1"].cget("state"), "normal")


class VoteDebounceTimingTests(unittest.TestCase):
    def _vote_app(self):
        app = object.__new__(SortView)
        app.root = object()
        app.language = "pl"
        app._publishing = False
        app._playback_active = False
        app.auto_pause_var = _FakeVar(False)
        app._last_vote_ts = 100.0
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
            "right": {"remove_var": _FakeVar(False)},
        }
        left = SimpleNamespace(track_key="A", name="Left", marked_for_removal=False)
        right = SimpleNamespace(track_key="B", name="Right", marked_for_removal=False)
        result = SimpleNamespace(
            is_draw=True,
            winner_rating_before=1500.0,
            winner_rating_after=1500.0,
            loser_rating_before=1500.0,
            loser_rating_after=1500.0,
            left=left,
            right=right,
        )
        app.session = SimpleNamespace(
            left=left,
            right=right,
            record_vote=Mock(return_value=result),
        )
        return app

    def test_vote_inside_debounce_window_is_ignored(self):
        app = self._vote_app()

        with patch(
            "ui.sort_view.time.monotonic",
            return_value=100.0 + VOTE_DEBOUNCE_SECONDS - 0.001,
        ):
            SortView._vote(app, "left")

        app.session.record_vote.assert_not_called()
        self.assertEqual(app._last_vote_ts, 100.0)

    def test_vote_at_debounce_boundary_is_recorded(self):
        app = self._vote_app()

        with patch(
            "ui.sort_view.time.monotonic",
            return_value=100.0 + VOTE_DEBOUNCE_SECONDS,
        ):
            SortView._vote(app, "left")

        app.session.record_vote.assert_called_once_with(
            "left", removal_marks={"A": False, "B": False}
        )

    def test_vote_debounce_reads_constant_from_module(self):
        app = self._vote_app()

        with patch("ui.sort_view.VOTE_DEBOUNCE_SECONDS", 0.5), patch(
            "ui.sort_view.time.monotonic", return_value=100.2
        ):
            SortView._vote(app, "left")

        app.session.record_vote.assert_not_called()


if __name__ == "__main__":
    unittest.main()
