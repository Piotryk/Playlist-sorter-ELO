import tests  # noqa: F401
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, call, patch

from models import PlaylistSummary
from ui.playlist_chooser import (
    CARD_BG,
    CARD_SEARCH_BG,
    CHOOSER_RESIZE_DELAY_MS,
    PlaylistChooser,
    playlist_search_name,
)
from ui.text_layout import normalize_search_text
from ui.theme import ACCENT, CARD_BORDER, LOSS, MUTED, TEXT


class _FakeVar:
    def __init__(self, value=""):
        self.value = value

    def get(self):
        return self.value

    def set(self, value):
        self.value = value


class _FakeEntry:
    def __init__(self, text="", cursor=0, selection=None):
        self.text = text
        self.cursor = cursor
        self.selection = selection

    def get(self):
        return self.text

    def index(self, which):
        if which == "insert":
            return self.cursor
        if which == "sel.first":
            return self.selection[0]
        if which == "sel.last":
            return self.selection[1]
        raise AssertionError(f"Unexpected index: {which}")

    def selection_present(self):
        return self.selection is not None

    def delete(self, start, end):
        self.text = self.text[:start] + self.text[end:]
        if self.selection is not None:
            self.selection = None

    def icursor(self, position):
        self.cursor = position


def make_summary(playlist_id, name):
    return PlaylistSummary(playlist_id, name, 10, "Owner", None)


def make_search_chooser(playlists, *, language="pl"):
    chooser = object.__new__(PlaylistChooser)
    chooser.language = language
    chooser.playlists = list(playlists)
    chooser._search_placeholder_active = False
    chooser._search_query = None
    chooser._search_match_id = None
    chooser._search_no_results = False
    chooser.cards = {}
    chooser.last_playlist_id = None
    chooser.search_var = _FakeVar("")
    chooser.search_entry = SimpleNamespace(configure=Mock())
    chooser._refresh_card_highlights = Mock()
    chooser._scroll_to_playlist = Mock()
    return chooser


class PlaylistSearchTextTests(unittest.TestCase):
    def test_search_text_is_normalized_playlist_name(self):
        summary = make_summary("PL1", "  Żółć   Nocą  ")
        self.assertEqual(playlist_search_name(summary), "żółć nocą")
        self.assertEqual(
            normalize_search_text("ŻÓŁĆ nocą"),
            playlist_search_name(summary),
        )

    def test_name_is_the_only_searchable_text(self):
        summary = make_summary("PL-OWNER-ID", "Moja Lista")
        haystack = playlist_search_name(summary)
        self.assertIn("lista", haystack)
        self.assertNotIn("owner", haystack)
        self.assertNotIn("pl-owner-id", haystack)

    def test_empty_name_falls_back_to_playlist_id(self):
        summary = make_summary("PL-42", "")
        self.assertEqual(playlist_search_name(summary), "pl-42")


class PlaylistSearchNavigationTests(unittest.TestCase):
    def setUp(self):
        self.playlists = [
            make_summary("A", "Arch Enemy Greatest"),
            make_summary("B", "Metallica Live"),
            make_summary("C", "Archive 90s"),
            make_summary("D", "Arch Enemy Best"),
            make_summary("E", "Other"),
        ]
        self.chooser = make_search_chooser(self.playlists)

    def enter(self, query):
        self.chooser.search_var.set(query)
        return self.chooser._on_search_enter()

    def test_enter_cycles_matches_and_wraps_to_first(self):
        result = self.enter("  ARCH enemy ")
        self.assertEqual(result, "break")
        self.assertEqual(self.chooser._search_match_id, "A")
        self.assertEqual(self.chooser._search_query, "arch enemy")

        self.enter("arch enemy")
        self.assertEqual(self.chooser._search_match_id, "D")

        self.enter("arch enemy")
        self.assertEqual(self.chooser._search_match_id, "A")

        self.assertEqual(
            self.chooser._scroll_to_playlist.call_args_list,
            [call("A"), call("D"), call("A")],
        )
        self.assertEqual(self.chooser._refresh_card_highlights.call_count, 3)

    def test_shift_enter_starts_from_last_match_and_cycles_backwards(self):
        self.chooser.search_var.set("arch")
        self.assertEqual(self.chooser._on_search_shift_enter(), "break")
        self.assertEqual(self.chooser._search_match_id, "D")

        self.chooser._on_search_shift_enter()
        self.assertEqual(self.chooser._search_match_id, "C")

        self.chooser._on_search_shift_enter()
        self.assertEqual(self.chooser._search_match_id, "A")

        self.chooser._on_search_shift_enter()
        self.assertEqual(self.chooser._search_match_id, "D")
        self.assertEqual(
            self.chooser._scroll_to_playlist.call_args_list,
            [call("D"), call("C"), call("A"), call("D")],
        )

    def test_shift_enter_after_forward_enter_moves_to_previous_with_wrap(self):
        self.enter("arch")
        self.assertEqual(self.chooser._search_match_id, "A")
        self.chooser._on_search_shift_enter()
        self.assertEqual(self.chooser._search_match_id, "D")
        self.enter("arch")
        self.assertEqual(self.chooser._search_match_id, "A")

    def test_shift_enter_with_no_match_turns_border_red(self):
        self.chooser.search_var.set("nothing here")
        self.assertEqual(self.chooser._on_search_shift_enter(), "break")
        self.assertIsNone(self.chooser._search_match_id)
        self.assertTrue(self.chooser._search_no_results)
        self.chooser.search_entry.configure.assert_called_with(
            highlightcolor=LOSS, highlightbackground=LOSS
        )

    def test_shift_enter_on_placeholder_is_ignored(self):
        self.chooser._search_placeholder_active = True
        self.chooser.search_var.set("Szukaj w playlistach")
        self.assertEqual(self.chooser._on_search_shift_enter(), "break")
        self.assertIsNone(self.chooser._search_match_id)
        self.chooser._scroll_to_playlist.assert_not_called()
        self.chooser.search_entry.configure.assert_not_called()

    def test_search_matches_polish_characters_case_insensitively(self):
        self.chooser = make_search_chooser(
            [make_summary("Z", "Żółta Łąka"), make_summary("O", "Inna")]
        )
        self.enter("żółta")
        self.assertEqual(self.chooser._search_match_id, "Z")

    def test_changing_query_resets_search_to_first_match(self):
        self.enter("arch enemy")
        self.enter("arch enemy")
        self.assertEqual(self.chooser._search_match_id, "D")

        self.chooser.search_var.set("archive")
        self.chooser._on_search_text_changed()
        self.assertIsNone(self.chooser._search_match_id)
        self.assertIsNone(self.chooser._search_query)
        self.chooser._refresh_card_highlights.reset_mock()
        self.chooser._scroll_to_playlist.reset_mock()

        self.enter("archive")
        self.assertEqual(self.chooser._search_match_id, "C")
        self.chooser._scroll_to_playlist.assert_called_once_with("C")

    def test_editing_active_query_clears_highlight(self):
        self.enter("arch")
        self.chooser._refresh_card_highlights.reset_mock()
        self.chooser.search_var.set("arch e")
        self.chooser._on_search_text_changed()
        self.assertIsNone(self.chooser._search_match_id)
        self.assertIsNone(self.chooser._search_query)
        self.chooser._refresh_card_highlights.assert_called_once_with()

    def test_no_match_clears_previous_highlight_and_does_not_scroll(self):
        self.enter("arch")
        self.chooser._refresh_card_highlights.reset_mock()
        self.chooser._scroll_to_playlist.reset_mock()
        self.enter("not on this account")
        self.assertIsNone(self.chooser._search_match_id)
        self.assertEqual(self.chooser._search_query, "not on this account")
        self.chooser._refresh_card_highlights.assert_called_once_with()
        self.chooser._scroll_to_playlist.assert_not_called()

    def test_enter_keeps_first_match_without_previous_highlight(self):
        self.enter("arch")
        self.chooser._scroll_to_playlist.reset_mock()
        self.chooser._search_match_id = None
        self.chooser._search_query = "arch"
        self.enter("arch")
        self.chooser._scroll_to_playlist.assert_called_once_with("A")

    def test_placeholder_and_empty_query_are_not_searched(self):
        self.chooser._search_placeholder_active = True
        self.chooser.search_var.set("Szukaj w playlistach")
        self.assertEqual(self.chooser._on_search_enter(), "break")
        self.assertIsNone(self.chooser._search_match_id)
        self.chooser._scroll_to_playlist.assert_not_called()
        self.chooser._refresh_card_highlights.assert_not_called()

        self.chooser._search_placeholder_active = False
        self.chooser.search_var.set("   ")
        self.assertEqual(self.chooser._on_search_enter(), "break")
        self.assertIsNone(self.chooser._search_match_id)
        self.chooser._scroll_to_playlist.assert_not_called()


class PlaylistSearchNoResultsBorderTests(unittest.TestCase):
    def make_chooser(self, *, placeholder_active=False):
        playlists = [
            make_summary("A", "Arch Enemy Greatest"),
            make_summary("B", "Metallica Live"),
        ]
        chooser = make_search_chooser(playlists)
        chooser._search_placeholder_active = placeholder_active
        return chooser

    def assert_border(self, chooser, highlight, background=None):
        chooser.search_entry.configure.assert_called_with(
            highlightcolor=highlight,
            highlightbackground=highlight if background is None else background,
        )

    def test_enter_without_matches_turns_border_red(self):
        chooser = self.make_chooser()
        chooser.search_var.set("nothing here")
        result = chooser._on_search_enter()
        self.assertEqual(result, "break")
        self.assertTrue(chooser._search_no_results)
        self.assert_border(chooser, LOSS)

    def test_enter_with_matches_restores_green_border(self):
        chooser = self.make_chooser()
        chooser.search_var.set("nothing here")
        chooser._on_search_enter()
        self.assertTrue(chooser._search_no_results)

        chooser.search_entry.configure.reset_mock()
        chooser.search_var.set("arch enemy")
        chooser._on_search_enter()
        self.assertFalse(chooser._search_no_results)
        self.assertEqual(chooser._search_match_id, "A")
        self.assert_border(chooser, ACCENT, CARD_BORDER)

    def test_editing_query_clears_red_border(self):
        chooser = self.make_chooser()
        chooser.search_var.set("nothing here")
        chooser._on_search_enter()
        self.assertTrue(chooser._search_no_results)

        chooser.search_entry.configure.reset_mock()
        chooser.search_var.set("nothing here!")
        chooser._on_search_text_changed()
        self.assertFalse(chooser._search_no_results)
        self.assert_border(chooser, ACCENT, CARD_BORDER)

    def test_empty_enter_clears_red_border(self):
        chooser = self.make_chooser()
        chooser.search_var.set("nothing here")
        chooser._on_search_enter()
        chooser.search_entry.configure.reset_mock()
        chooser.search_var.set("   ")
        chooser._on_search_enter()
        self.assertFalse(chooser._search_no_results)
        self.assert_border(chooser, ACCENT, CARD_BORDER)

    def test_placeholder_enter_does_not_turn_border_red(self):
        chooser = self.make_chooser(placeholder_active=True)
        chooser.search_var.set("Szukaj w playlistach")
        chooser._on_search_enter()
        self.assertFalse(chooser._search_no_results)
        chooser.search_entry.configure.assert_not_called()


class PlaylistSearchWordDeleteTests(unittest.TestCase):
    def make_chooser(self, text, cursor, selection=None, placeholder=False):
        chooser = make_search_chooser([])
        chooser._search_placeholder_active = placeholder
        chooser.search_entry = _FakeEntry(text, cursor, selection)
        return chooser

    def test_ctrl_backspace_deletes_word_to_the_left(self):
        chooser = self.make_chooser("metal arch enemy", 16)
        self.assertEqual(chooser._on_search_delete_word_left(), "break")
        self.assertEqual(chooser.search_entry.get(), "metal arch ")
        self.assertEqual(chooser.search_entry.cursor, 11)

    def test_ctrl_delete_deletes_word_to_the_right(self):
        chooser = self.make_chooser("metal arch enemy", 0)
        self.assertEqual(chooser._on_search_delete_word_right(), "break")
        self.assertEqual(chooser.search_entry.get(), "arch enemy")
        self.assertEqual(chooser.search_entry.cursor, 0)

    def test_ctrl_delete_inside_word_removes_its_remainder(self):
        chooser = self.make_chooser("metal arch", 7)
        chooser._on_search_delete_word_right()
        self.assertEqual(chooser.search_entry.get(), "metal a")

        chooser = self.make_chooser("metal arch", 5)
        chooser._on_search_delete_word_right()
        self.assertEqual(chooser.search_entry.get(), "metal")

    def test_word_delete_supports_polish_characters(self):
        chooser = self.make_chooser("Żółć gęślą", 11)
        chooser._on_search_delete_word_left()
        self.assertEqual(chooser.search_entry.get(), "Żółć ")
        self.assertEqual(chooser.search_entry.cursor, 5)

    def test_word_delete_removes_selection_first(self):
        chooser = self.make_chooser("metal arch", 10, selection=(0, 6))
        chooser._on_search_delete_word_left()
        self.assertEqual(chooser.search_entry.get(), "arch")
        self.assertEqual(chooser.search_entry.cursor, 0)

        chooser = self.make_chooser("metal arch", 10, selection=(5, 10))
        chooser._on_search_delete_word_right()
        self.assertEqual(chooser.search_entry.get(), "metal")
        self.assertEqual(chooser.search_entry.cursor, 5)

    def test_word_delete_does_nothing_on_placeholder(self):
        chooser = self.make_chooser(
            "Szukaj w playlistach", 5, placeholder=True
        )
        self.assertEqual(chooser._on_search_delete_word_left(), "break")
        self.assertEqual(chooser._on_search_delete_word_right(), "break")
        self.assertEqual(
            chooser.search_entry.get(), "Szukaj w playlistach"
        )


class PlaylistSearchBlurTests(unittest.TestCase):
    def make_chooser(self):
        entry = object()
        chooser = object.__new__(PlaylistChooser)
        chooser.search_entry = entry
        chooser.canvas = SimpleNamespace(focus_set=Mock())
        chooser.grid_frame = SimpleNamespace(focus_set=Mock())
        chooser._toplevel = SimpleNamespace(
            focus_get=Mock(return_value=entry), focus_set=Mock()
        )
        return chooser, entry

    def test_escape_blurs_search_field_to_canvas(self):
        chooser, _entry = self.make_chooser()
        result = PlaylistChooser._on_search_escape(chooser)
        self.assertEqual(result, "break")
        chooser.canvas.focus_set.assert_called_once_with()
        chooser._toplevel.focus_set.assert_not_called()

    def test_click_outside_search_field_blurs_it(self):
        chooser, _entry = self.make_chooser()
        clicked = SimpleNamespace(focus_set=Mock())
        PlaylistChooser._on_root_click(chooser, SimpleNamespace(widget=clicked))
        clicked.focus_set.assert_called_once_with()
        chooser.canvas.focus_set.assert_not_called()

    def test_click_inside_search_field_keeps_focus(self):
        chooser, entry = self.make_chooser()
        PlaylistChooser._on_root_click(chooser, SimpleNamespace(widget=entry))
        chooser.canvas.focus_set.assert_not_called()
        chooser._toplevel.focus_set.assert_not_called()

    def test_click_outside_does_nothing_when_search_not_focused(self):
        chooser, _entry = self.make_chooser()
        chooser._toplevel.focus_get.return_value = object()
        clicked = SimpleNamespace(focus_set=Mock())
        PlaylistChooser._on_root_click(chooser, SimpleNamespace(widget=clicked))
        clicked.focus_set.assert_not_called()
        chooser.canvas.focus_set.assert_not_called()

    def test_click_target_without_focus_set_falls_back_to_canvas(self):
        chooser, _entry = self.make_chooser()
        PlaylistChooser._on_root_click(chooser, SimpleNamespace(widget=object()))
        chooser.canvas.focus_set.assert_called_once_with()


class PlaylistSearchFocusTests(unittest.TestCase):
    def setUp(self):
        self.chooser = object.__new__(PlaylistChooser)
        self.chooser.language = "pl"
        self.chooser._search_placeholder_active = True
        self.chooser._search_no_results = False
        self.chooser.search_var = _FakeVar("Szukaj w playlistach")
        self.chooser.search_entry = SimpleNamespace(configure=Mock())

    def test_focus_in_clears_placeholder_and_focus_out_restores_it(self):
        PlaylistChooser._on_search_focus_in(self.chooser)
        self.assertFalse(self.chooser._search_placeholder_active)
        self.assertEqual(self.chooser.search_var.get(), "")
        self.chooser.search_entry.configure.assert_called_with(fg=TEXT)

        self.chooser.search_entry.configure.reset_mock()
        PlaylistChooser._on_search_focus_out(self.chooser)
        self.assertTrue(self.chooser._search_placeholder_active)
        self.assertEqual(
            self.chooser.search_var.get(), "Szukaj w playlistach"
        )
        self.chooser.search_entry.configure.assert_called_with(fg=MUTED)

    def test_focus_out_keeps_typed_query(self):
        self.chooser._search_placeholder_active = False
        self.chooser.search_var.set("arch enemy")
        PlaylistChooser._on_search_focus_out(self.chooser)
        self.assertFalse(self.chooser._search_placeholder_active)
        self.assertEqual(self.chooser.search_var.get(), "arch enemy")
        self.chooser.search_entry.configure.assert_not_called()

    def test_focus_out_clears_red_border_when_field_becomes_empty(self):
        self.chooser._search_placeholder_active = False
        self.chooser._search_no_results = True
        self.chooser.search_var.set("")
        PlaylistChooser._on_search_focus_out(self.chooser)
        self.assertFalse(self.chooser._search_no_results)
        self.chooser.search_entry.configure.assert_any_call(
            highlightcolor=ACCENT, highlightbackground=CARD_BORDER
        )


class PlaylistSearchScrollTests(unittest.TestCase):
    def make_chooser(self, *, view_height=300, content_height=900, row_top=420, row_height=100):
        chooser = object.__new__(PlaylistChooser)
        frame = SimpleNamespace(
            winfo_y=Mock(return_value=row_top),
            winfo_height=Mock(return_value=row_height),
        )
        chooser.cards = {"A": {"frame": frame}}
        chooser.canvas = SimpleNamespace(
            winfo_height=Mock(return_value=view_height),
            yview_moveto=Mock(),
        )
        chooser.grid_frame = SimpleNamespace(
            winfo_reqheight=Mock(return_value=content_height)
        )
        return chooser

    def test_matching_card_is_centered(self):
        chooser = self.make_chooser()
        PlaylistChooser._scroll_to_playlist(chooser, "A")
        chooser.canvas.yview_moveto.assert_called_once()
        fraction = chooser.canvas.yview_moveto.call_args.args[0]
        self.assertAlmostEqual(fraction, 320 / 900)

    def test_first_and_last_positions_are_clamped_to_edges(self):
        chooser = self.make_chooser(row_top=0, row_height=100)
        PlaylistChooser._scroll_to_playlist(chooser, "A")
        chooser.canvas.yview_moveto.assert_called_once_with(0.0)

        chooser = self.make_chooser(row_top=800, row_height=100)
        PlaylistChooser._scroll_to_playlist(chooser, "A")
        fraction = chooser.canvas.yview_moveto.call_args.args[0]
        self.assertAlmostEqual(fraction, 600 / 900)

    def test_short_list_scrolls_to_top(self):
        chooser = self.make_chooser(view_height=300, content_height=200)
        PlaylistChooser._scroll_to_playlist(chooser, "A")
        chooser.canvas.yview_moveto.assert_called_once_with(0.0)

    def test_unknown_playlist_does_not_scroll(self):
        chooser = self.make_chooser()
        PlaylistChooser._scroll_to_playlist(chooser, "MISSING")
        chooser.canvas.yview_moveto.assert_not_called()


class PlaylistSearchHighlightTests(unittest.TestCase):
    def make_chooser(self):
        chooser = object.__new__(PlaylistChooser)
        chooser._search_match_id = None
        chooser.last_playlist_id = None
        chooser.cards = {}
        for pid in ("A", "B"):
            chooser.cards[pid] = {
                "frame": SimpleNamespace(configure=Mock()),
                "cover": SimpleNamespace(configure=Mock()),
                "name": SimpleNamespace(configure=Mock()),
                "meta": SimpleNamespace(configure=Mock()),
            }
        return chooser

    def test_matched_card_gets_search_background_others_stay_default(self):
        chooser = self.make_chooser()
        chooser._search_match_id = "A"
        PlaylistChooser._refresh_card_highlights(chooser)

        chooser.cards["A"]["frame"].configure.assert_called_once_with(
            bg=CARD_SEARCH_BG,
            highlightbackground=CARD_BORDER,
            highlightcolor=CARD_BORDER,
        )
        chooser.cards["B"]["frame"].configure.assert_called_once_with(
            bg=CARD_BG,
            highlightbackground=CARD_BORDER,
            highlightcolor=CARD_BORDER,
        )
        for key in ("cover", "name", "meta"):
            chooser.cards["A"][key].configure.assert_called_once_with(
                bg=CARD_SEARCH_BG
            )
            chooser.cards["B"][key].configure.assert_called_once_with(bg=CARD_BG)

    def test_selected_playlist_keeps_accent_border_on_match(self):
        chooser = self.make_chooser()
        chooser.last_playlist_id = "A"
        chooser._search_match_id = "A"
        PlaylistChooser._refresh_card_highlights(chooser)
        chooser.cards["A"]["frame"].configure.assert_called_once_with(
            bg=CARD_SEARCH_BG,
            highlightbackground=ACCENT,
            highlightcolor=ACCENT,
        )

    def test_selected_playlist_gets_accent_border(self):
        chooser = self.make_chooser()
        chooser.last_playlist_id = "B"
        PlaylistChooser._refresh_card_highlights(chooser)
        chooser.cards["B"]["frame"].configure.assert_called_once_with(
            bg=CARD_BG,
            highlightbackground=ACCENT,
            highlightcolor=ACCENT,
        )
        chooser.cards["A"]["frame"].configure.assert_called_once_with(
            bg=CARD_BG,
            highlightbackground=CARD_BORDER,
            highlightcolor=CARD_BORDER,
        )


class PlaylistChooserResizeDebounceTests(unittest.TestCase):
    def _chooser(self):
        chooser = object.__new__(PlaylistChooser)
        chooser._resize_job = None
        chooser._pending_canvas_width = None
        chooser._pending_canvas_height = None
        chooser._window_id = 7
        chooser.canvas = Mock()
        chooser._wrap_names = Mock()
        chooser._update_scrollregion = Mock()
        chooser.after = Mock(side_effect=["job1", "job2"])
        chooser.after_cancel = Mock()
        return chooser

    def test_canvas_configure_reschedules_trailing_debounce_without_layout(self):
        chooser = self._chooser()

        PlaylistChooser._on_canvas_configure(
            chooser, SimpleNamespace(width=800, height=600)
        )
        self.assertEqual(chooser._pending_canvas_width, 800)
        self.assertEqual(chooser._pending_canvas_height, 600)
        self.assertEqual(chooser._resize_job, "job1")
        self.assertEqual(chooser.after.call_args.args[0], CHOOSER_RESIZE_DELAY_MS)
        chooser.after.assert_called_once()
        chooser.after_cancel.assert_not_called()
        chooser.canvas.itemconfigure.assert_not_called()
        chooser._wrap_names.assert_not_called()
        chooser._update_scrollregion.assert_not_called()

        PlaylistChooser._on_canvas_configure(
            chooser, SimpleNamespace(width=900, height=650)
        )
        self.assertEqual(chooser._pending_canvas_width, 900)
        self.assertEqual(chooser._pending_canvas_height, 650)
        self.assertEqual(chooser.after.call_count, 2)
        chooser.after_cancel.assert_called_once_with("job1")
        self.assertEqual(chooser._resize_job, "job2")
        chooser.canvas.itemconfigure.assert_not_called()
        chooser._wrap_names.assert_not_called()
        chooser._update_scrollregion.assert_not_called()

    def test_resize_timer_defers_layout_while_mouse_button_is_down(self):
        chooser = self._chooser()
        chooser._pending_canvas_width = 900
        chooser._pending_canvas_height = 650
        chooser._resize_job = "job"

        with patch(
            "ui.playlist_chooser.primary_mouse_button_down", return_value=True
        ):
            PlaylistChooser._on_resize_timer(chooser)

        self.assertEqual(chooser._resize_job, "job1")
        chooser.after.assert_called_once()
        chooser.canvas.itemconfigure.assert_not_called()
        chooser._wrap_names.assert_not_called()

        with patch(
            "ui.playlist_chooser.primary_mouse_button_down", return_value=False
        ):
            PlaylistChooser._on_resize_timer(chooser)

        self.assertIsNone(chooser._resize_job)
        chooser.canvas.itemconfigure.assert_called_once_with(7, width=900)
        chooser._wrap_names.assert_called_once_with(900)
        chooser._update_scrollregion.assert_called_once_with(650)

    def test_apply_responsive_layout_updates_width_wrap_and_scrollregion(self):
        chooser = self._chooser()
        chooser._resize_job = "job2"
        chooser._pending_canvas_width = 900
        chooser._pending_canvas_height = 650

        PlaylistChooser._apply_responsive_layout(chooser)

        self.assertIsNone(chooser._resize_job)
        chooser.canvas.itemconfigure.assert_called_once_with(7, width=900)
        chooser._wrap_names.assert_called_once_with(900)
        chooser._update_scrollregion.assert_called_once_with(650)

    def test_apply_responsive_layout_without_pending_size_does_nothing(self):
        chooser = self._chooser()
        PlaylistChooser._apply_responsive_layout(chooser)
        chooser.canvas.itemconfigure.assert_not_called()
        chooser._wrap_names.assert_not_called()
        chooser._update_scrollregion.assert_not_called()

    def test_destroy_cancels_pending_resize_job(self):
        chooser = object.__new__(PlaylistChooser)
        chooser._poll_job = None
        chooser._resize_job = "resize-job"
        chooser.after_cancel = Mock()
        chooser._root_click_bound = False
        chooser._root_escape_bound = False
        chooser._toplevel = SimpleNamespace(unbind=Mock())
        with patch("ui.playlist_chooser.tk.Frame.destroy"):
            chooser.destroy()
        chooser.after_cancel.assert_called_once_with("resize-job")
        self.assertIsNone(chooser._resize_job)


class PlaylistChooserDestroyTests(unittest.TestCase):
    def test_destroy_unbinds_root_click_when_bound(self):
        chooser = object.__new__(PlaylistChooser)
        chooser._poll_job = None
        chooser._root_click_bound = True
        chooser._toplevel = SimpleNamespace(unbind=Mock())
        with patch("ui.playlist_chooser.tk.Frame.destroy"):
            chooser.destroy()
        chooser._toplevel.unbind.assert_called_once_with("<Button-1>")
        self.assertFalse(chooser._root_click_bound)

    def test_destroy_does_not_unbind_when_never_bound(self):
        chooser = object.__new__(PlaylistChooser)
        chooser._poll_job = None
        chooser._root_click_bound = False
        chooser._toplevel = SimpleNamespace(unbind=Mock())
        with patch("ui.playlist_chooser.tk.Frame.destroy"):
            chooser.destroy()
        chooser._toplevel.unbind.assert_not_called()


if __name__ == "__main__":
    unittest.main()
