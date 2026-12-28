import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from defaults import PLAY_QUARTER_START_PERCENT
from matcher import get_matchmaking_methods
from ui.sort_view import SortView


class _FakeWidget:
    def __init__(self):
        self.options = {}

    def configure(self, **kwargs):
        self.options.update(kwargs)

    def cget(self, key):
        return self.options.get(key)

    def set_text(self, text, copy_text=None):
        pass

    def set(self, value):
        pass


class _FakeVar:
    def __init__(self, value=None):
        self.value = value

    def get(self):
        return self.value

    def set(self, value):
        self.value = value


class _FakeLanguageToggle:
    def __init__(self):
        self.enabled = None

    def set_enabled(self, enabled):
        self.enabled = bool(enabled)

    def set_language(self, language):
        self.language = language


def _track(key="T1", uri=None, **overrides):
    values = dict(
        track_key=key,
        track_id=key,
        uri=uri if uri is not None else f"spotify:track:{key}",
        name=f"Song {key}",
        artists="Artist",
        duration_ms=200000,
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


class QuarterPositionTests(unittest.TestCase):
    def test_quarter_position_is_floor_of_duration_times_start_percent(self):
        self.assertEqual(SortView._quarter_position_ms(_track(duration_ms=200000)), 54000)
        self.assertEqual(SortView._quarter_position_ms(_track(duration_ms=200001)), 54000)
        self.assertEqual(SortView._quarter_position_ms(_track(duration_ms=18500)), 4995)
        self.assertEqual(SortView._quarter_position_ms(_track(duration_ms=3)), 0)

    def test_quarter_position_uses_defaults_start_percent(self):
        self.assertEqual(PLAY_QUARTER_START_PERCENT, 27)
        with patch("ui.sort_view.PLAY_QUARTER_START_PERCENT", 10):
            self.assertEqual(
                SortView._quarter_position_ms(_track(duration_ms=200000)), 20000
            )

    def test_unknown_or_missing_duration_falls_back_to_start(self):
        for duration_ms in (0, -1, None):
            with self.subTest(duration_ms=duration_ms):
                track = SimpleNamespace(duration_ms=duration_ms)
                self.assertEqual(SortView._quarter_position_ms(track), 0)
        self.assertEqual(
            SortView._quarter_position_ms(SimpleNamespace()), 0
        )

    def test_play_quarter_passes_left_or_right_quarter_position_to_play(self):
        app = object.__new__(SortView)
        app._play = Mock()
        app.session = SimpleNamespace(
            left=_track("L", duration_ms=200000),
            right=_track("R", duration_ms=120000),
        )

        SortView._play_quarter(app, "left")
        app._play.assert_called_once_with("left", 54000)

        app._play.reset_mock()
        SortView._play_quarter(app, "right")
        app._play.assert_called_once_with("right", 32400)

    def test_play_quarter_unknown_duration_starts_at_zero(self):
        app = object.__new__(SortView)
        app._play = Mock()
        app.session = SimpleNamespace(
            left=_track("L", duration_ms=0), right=None
        )

        SortView._play_quarter(app, "left")

        app._play.assert_called_once_with("left", 0)

    def test_play_quarter_does_nothing_without_track(self):
        app = object.__new__(SortView)
        app._play = Mock()
        app.session = SimpleNamespace(left=None, right=None)

        SortView._play_quarter(app, "left")
        SortView._play_quarter(app, "right")

        app._play.assert_not_called()


class QuarterPlaybackBlockingTests(unittest.TestCase):
    def _app_with_track(self, track):
        app = object.__new__(SortView)
        app.language = "pl"
        app._publishing = False
        app.playback = SimpleNamespace(play=Mock())
        app._playback_pending = 0
        app._playback_active = False
        app.track_availability = {}
        app.session = SimpleNamespace(left=track, right=None)
        app._set_playback_status = Mock()
        app._show_unavailable_warning = Mock()
        return app

    def test_play_quarter_blocks_unavailable_track_with_warning(self):
        track = _track("T1")
        app = self._app_with_track(track)
        app.track_availability = {"T1": False}

        SortView._play_quarter(app, "left")

        app._show_unavailable_warning.assert_called_once_with(auto_warning=True)
        app.playback.play.assert_not_called()
        self.assertEqual(app._playback_pending, 0)

    def test_play_quarter_blocks_local_track(self):
        track = _track("L1", uri="spotify:local:A:B:C:10", is_local=True)
        app = self._app_with_track(track)

        SortView._play_quarter(app, "left")

        app._set_playback_status.assert_called_once()
        self.assertIn("lokaln", app._set_playback_status.call_args.args[0])
        app.playback.play.assert_not_called()
        self.assertEqual(app._playback_pending, 0)

    def test_play_quarter_is_ignored_while_publishing(self):
        track = _track("T1")
        app = self._app_with_track(track)
        app._publishing = True

        SortView._play_quarter(app, "left")

        app._set_playback_status.assert_not_called()
        app.playback.play.assert_not_called()
        self.assertEqual(app._playback_pending, 0)

    def test_play_quarter_short_track_is_not_blocked(self):
        track = _track("T1", duration_ms=60000)
        app = self._app_with_track(track)

        with patch("ui.sort_view.threading.Thread") as thread_cls:
            SortView._play_quarter(app, "left")

        thread_cls.assert_called_once()
        self.assertEqual(
            thread_cls.call_args.kwargs["args"],
            (track.name, track.uri, 16200),
        )
        thread_cls.return_value.start.assert_called_once_with()
        self.assertEqual(app._playback_pending, 1)


class QuarterCardUiTests(unittest.TestCase):
    def _render_app(self, language):
        app = object.__new__(SortView)
        app.language = language
        app.playback = object()
        app.track_availability = {}
        app.cards = {"left": _card(), "right": _card()}
        app._load_cover = Mock()
        app._fit_title = lambda title: title
        return app

    def test_render_card_sets_quarter_label_in_both_languages(self):
        for language, expected in (
            ("pl", "▶  Od ¼ (Alt+←)"),
            ("en", "▶  From ¼ (Alt+←)"),
        ):
            with self.subTest(language=language):
                app = self._render_app(language)
                SortView._render_card(app, "left", _track("T1"))
                card = app.cards["left"]
                self.assertEqual(card["play_quarter"].cget("text"), expected)
                self.assertEqual(card["play_quarter"].cget("state"), "normal")

    def test_render_card_disables_quarter_for_local_track_and_empty_card(self):
        app = self._render_app("en")
        SortView._render_card(
            app,
            "left",
            _track("L1", uri="spotify:local:A:B:C:10", is_local=True),
        )
        self.assertEqual(
            app.cards["left"]["play_quarter"].cget("state"), "disabled"
        )

        SortView._render_card(app, "right", None)
        self.assertEqual(
            app.cards["right"]["play_quarter"].cget("state"), "disabled"
        )

    def test_controls_lock_disables_quarter_buttons(self):
        app = object.__new__(SortView)
        app.playback = object()
        app.session = SimpleNamespace(left=_track("T1"), right=_track("T2"))
        app.track_availability = {}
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
        self.assertEqual(
            app.cards["left"]["play_quarter"].cget("state"), "normal"
        )
        self.assertEqual(
            app.cards["right"]["play_quarter"].cget("state"), "normal"
        )

        SortView._set_controls_locked(app, True)
        self.assertEqual(
            app.cards["left"]["play_quarter"].cget("state"), "disabled"
        )
        self.assertEqual(
            app.cards["right"]["play_quarter"].cget("state"), "disabled"
        )

    def test_set_language_updates_quarter_label_on_both_cards(self):
        app = object.__new__(SortView)
        app.language = "en"
        app.playlist_name = "PL"
        app.root = SimpleNamespace(title=Mock())
        app.language_toggle = _FakeLanguageToggle()
        app.matchmaking_selector = _FakeWidget()
        app.matchmaking_var = _FakeVar()
        app._matchmaking_key = get_matchmaking_methods()[0].key
        app.back_button = _FakeWidget()
        app.auto_open_checkbox = _FakeWidget()
        app.import_button = _FakeWidget()
        app.matchmaking_label = _FakeWidget()
        app.auto_pause_checkbox = _FakeWidget()
        app.pause_button = _FakeWidget()
        app.draw_button = _FakeWidget()
        app.publish_button = _FakeWidget()
        app.reset_button = _FakeWidget()
        app.reset_removal_button = _FakeWidget()
        app.ranking_title_label = _FakeWidget()
        app.cards = {"left": _card(), "right": _card()}
        app.last_vote_var = _FakeVar()
        app.publish_status_var = _FakeVar()
        app.reset_status_var = _FakeVar()
        app.import_status_var = _FakeVar()
        app._notice_source = object()
        app.session = SimpleNamespace(left=None, right=None)
        app._render_pair = Mock()
        app._render_ranking = Mock()
        app._refresh_playback_status_language = Mock()
        app._update_controls = Mock()

        SortView.set_language(app, "pl")
        for side, key_hint in (("left", "←"), ("right", "→")):
            self.assertEqual(
                app.cards[side]["play_quarter"].cget("text"),
                f"▶  Od ¼ (Alt+{key_hint})",
            )

        SortView.set_language(app, "en")
        for side, key_hint in (("left", "←"), ("right", "→")):
            self.assertEqual(
                app.cards[side]["play_quarter"].cget("text"),
                f"▶  From ¼ (Alt+{key_hint})",
            )


if __name__ == "__main__":
    unittest.main()
