import tests  # noqa: F401
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, call, patch

from ui.sort_view import (
    CARD_ELO_BOTTOM_PAD,
    CARD_PLAY_ROW_TOP_PAD,
    CARD_VOTE_BUTTON_PAD_Y,
    DEFAULT_WINDOW_HEIGHT,
    DEFAULT_WINDOW_WIDTH,
    MIN_CARD_COVER_SIZE,
    MIN_WINDOW_HEIGHT,
    MIN_WINDOW_WIDTH,
    SortView,
    fit_cover_size,
    fit_window_size,
)


class CoverSizingTest(unittest.TestCase):
    def test_cover_keeps_max_size_when_card_has_room(self):
        self.assertEqual(fit_cover_size(398, 566, 238, 300), 300)

    def test_cover_shrinks_with_available_height(self):
        # 454 px inner minus 238 px stalych elementow = 216 px na okladke.
        self.assertEqual(fit_cover_size(299, 454, 238, 300), 216)

    def test_cover_shrinks_with_available_width(self):
        self.assertEqual(fit_cover_size(150, 800, 238, 300), 150)

    def test_cover_respects_minimum_and_caps_at_configured_max(self):
        self.assertEqual(fit_cover_size(50, 50, 238, 300), MIN_CARD_COVER_SIZE)
        self.assertEqual(fit_cover_size(500, 500, 238, 80), 80)

    def test_window_fits_smaller_screen(self):
        self.assertEqual(
            fit_window_size(1920, 1080),
            (DEFAULT_WINDOW_WIDTH, DEFAULT_WINDOW_HEIGHT),
        )
        self.assertEqual(fit_window_size(1366, 768), (1342, 680))

    def test_window_never_shrinks_below_minimum(self):
        self.assertEqual(
            fit_window_size(1024, 600),
            (MIN_WINDOW_WIDTH, MIN_WINDOW_HEIGHT),
        )

    def test_window_fits_1280_screen_with_lower_minimum(self):
        width, height = fit_window_size(1280, 720)
        self.assertEqual(width, 1280 - 24)
        self.assertEqual(height, MIN_WINDOW_HEIGHT)
        self.assertLessEqual(width, 1280)
        self.assertLessEqual(height, 720)
        self.assertGreaterEqual(width, MIN_WINDOW_WIDTH)
        self.assertLess(MIN_WINDOW_WIDTH, 1320)


class ResponsiveCoverTest(unittest.TestCase):
    def _fake_widget(self, height):
        return SimpleNamespace(winfo_reqheight=lambda: height)

    def test_responsive_cover_size_uses_card_space_and_chrome(self):
        heights = {
            "header_row": 25,
            "title": 62,
            "artist": 48,
            "meta": 21,
            "elo": 21,
            "button": 43,
            "play_row": 15,
        }
        card = {
            "inner": SimpleNamespace(
                winfo_width=lambda: 299,
                winfo_height=lambda: 454,
            )
        }
        for key, height in heights.items():
            card[key] = self._fake_widget(height)
        view = object.__new__(SortView)
        view.cards = {"left": card}
        view.img_size = 300
        view._base_img_size = 300
        chrome = (
            sum(heights.values())
            + CARD_ELO_BOTTOM_PAD
            + CARD_PLAY_ROW_TOP_PAD
            + 2 * CARD_VOTE_BUTTON_PAD_Y
        )
        expected = fit_cover_size(299, 454, chrome, 300, MIN_CARD_COVER_SIZE)
        self.assertEqual(SortView._responsive_cover_size(view), expected)

    def test_responsive_cover_chrome_includes_vote_button_vertical_padding(self):
        heights = {
            "header_row": 23,
            "title": 62,
            "artist": 23,
            "meta": 21,
            "elo": 21,
            "button": 37,
            "play_row": 25,
        }
        card = {
            "inner": SimpleNamespace(
                winfo_width=lambda: 400,
                winfo_height=lambda: 454,
            )
        }
        for key, height in heights.items():
            card[key] = self._fake_widget(height)
        view = object.__new__(SortView)
        view.cards = {"left": card}
        view.img_size = 300
        view._base_img_size = 300
        # 227 px of fixed elements (including 10 px vertical vote button padding)
        # leaves 227 px for the cover at an inner card height of 454 px.
        self.assertEqual(SortView._responsive_cover_size(view), 227)

    def test_apply_resize_updates_size_clears_cache_and_reloads_cards(self):
        view = object.__new__(SortView)
        view._shutdown = False
        view._cover_resize_job = "job"
        view.img_size = 300
        view._placeholder_photos = {("Brak okładki", 300): object()}
        left_track = object()
        right_track = object()
        view.cards = {"left": {}, "right": {}}
        view._displayed_track = {"left": left_track, "right": right_track}
        view._responsive_cover_size = Mock(return_value=180)
        view._load_cover = Mock()

        SortView._apply_responsive_cover_size(view)

        self.assertIsNone(view._cover_resize_job)
        self.assertEqual(view.img_size, 180)
        self.assertEqual(view._placeholder_photos, {})
        view._load_cover.assert_has_calls(
            [call("left", left_track), call("right", right_track)]
        )

    def test_apply_resize_does_nothing_when_size_is_unchanged(self):
        view = object.__new__(SortView)
        view._shutdown = False
        view._cover_resize_job = "job"
        view.img_size = 216
        view._placeholder_photos = {("", 216): object()}
        view.cards = {"left": {}, "right": {}}
        view._displayed_track = {"left": None, "right": None}
        view._responsive_cover_size = Mock(return_value=216)
        view._load_cover = Mock()

        SortView._apply_responsive_cover_size(view)

        self.assertEqual(view.img_size, 216)
        self.assertEqual(len(view._placeholder_photos), 1)
        view._load_cover.assert_not_called()

    def test_cover_resize_timer_waits_while_mouse_button_is_down(self):
        view = object.__new__(SortView)
        view._shutdown = False
        view._cover_resize_job = "job"
        view.root = Mock()
        view.root.after.return_value = "job2"
        view._apply_responsive_cover_size = Mock()

        with patch(
            "ui.sort_view.primary_mouse_button_down", return_value=True
        ):
            SortView._on_cover_resize_timer(view)
        self.assertEqual(view._cover_resize_job, "job2")
        view._apply_responsive_cover_size.assert_not_called()

        with patch(
            "ui.sort_view.primary_mouse_button_down", return_value=False
        ):
            SortView._on_cover_resize_timer(view)
        view._apply_responsive_cover_size.assert_called_once_with()

    def test_resize_trailing_debounce_cancels_and_reschedules_job(self):
        view = object.__new__(SortView)
        view._shutdown = False
        view._cover_resize_job = None
        view.root = Mock()
        view.root.after.side_effect = ["job1", "job2"]

        SortView._schedule_cover_resize(view)
        SortView._schedule_cover_resize(view)

        self.assertEqual(view.root.after.call_count, 2)
        view.root.after_cancel.assert_called_once_with("job1")
        self.assertEqual(view._cover_resize_job, "job2")


if __name__ == "__main__":
    unittest.main()
