import tests  # noqa: F401
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, call

from models import Rating
from ui.sort_view import (
    RANKING_ROW_HEIGHT,
    RANKING_SEARCH_ROW_BG,
    SortView,
    ranking_search_text,
)
from ui.text_layout import (
    normalize_search_text,
    search_word_left_boundary,
    search_word_right_boundary,
)
from ui.theme import ACCENT, CARD_BORDER, LOSS, MUTED, TEXT


class _FakeVar:
    def __init__(self, value=""):
        self.value = value

    def get(self):
        return self.value

    def set(self, value):
        self.value = value


def make_track(key, artists, name, **overrides):
    data = {
        "track_key": key,
        "track_id": key,
        "uri": f"spotify:track:{key}",
        "name": name,
        "artists": artists,
        "image_url": None,
        "duration_ms": 200000,
        "is_local": False,
        "rating": 1500.0,
        "games": 0,
        "wins": 0,
        "losses": 0,
        "marked_for_removal": False,
    }
    data.update(overrides)
    return Rating(**data)


def make_search_view(tracks, *, view_height=280, language="pl"):
    view = object.__new__(SortView)
    view.language = language
    view._ranking_tracks = list(tracks)
    view._ranking_content_height = len(tracks) * RANKING_ROW_HEIGHT
    view._search_placeholder_active = False
    view._search_query = None
    view._search_match_key = None
    view.search_var = _FakeVar("")
    view.ranking_canvas = Mock()
    view.ranking_canvas.winfo_height.return_value = view_height
    view.root = SimpleNamespace(focus_get=lambda: None)
    view._render_ranking = Mock()
    view._scroll_ranking_to_index = Mock()
    return view


class RankingSearchTextTests(unittest.TestCase):
    def test_search_text_is_artist_title_without_hyphen_and_case_insensitive(self):
        track = make_track("A", "Arch Enemy", "War Eternal")
        haystack = ranking_search_text(track)
        self.assertEqual(haystack, "arch enemy war eternal")
        self.assertIn("enemy war", haystack)
        self.assertNotIn(" - ", haystack)
        self.assertEqual(
            ranking_search_text(track, "en"),
            "arch enemy war eternal",
        )

    def test_search_text_handles_polish_characters_and_whitespace(self):
        track = make_track("A", "Żółć", "Łódź   Nocą")
        haystack = ranking_search_text(track)
        self.assertEqual(haystack, "żółć łódź nocą")
        self.assertIn(normalize_search_text("  ŻÓŁĆ łó "), haystack)
        self.assertIn("łódź n", haystack)

    def test_search_text_uses_all_artists_and_visible_title(self):
        track = make_track("A", "Artysta A, Artysta B", "Piosenka (Radio Edit)")
        haystack = ranking_search_text(track)
        self.assertEqual(haystack, "artysta a artysta b piosenka")
        self.assertIn("artysta b", haystack)

    def test_search_text_handles_comma_in_artist_name(self):
        track = make_track(
            "A",
            "Tyler, The Creator",
            "See You Again",
            primary_artist="Tyler, The Creator",
        )
        haystack = ranking_search_text(track)
        self.assertEqual(haystack, "tyler the creator see you again")
        self.assertIn(normalize_search_text("tyler the creator"), haystack)
        self.assertIn(normalize_search_text("Tyler, The Creator"), haystack)

        view = make_search_view([track])
        view.search_var.set("tyler the creator")
        self.assertEqual(view._on_search_enter(), "break")
        self.assertEqual(view._search_match_key, "A")
        view._search_match_key = None
        view.search_var.set("Tyler, The Creator")
        self.assertEqual(view._on_search_enter(), "break")
        self.assertEqual(view._search_match_key, "A")


class RankingSearchSecondArtistTests(unittest.TestCase):
    def test_search_navigation_matches_second_artist(self):
        track = make_track(
            "A",
            "Artysta A, Artysta B",
            "Piosenka",
            primary_artist="Artysta A",
        )
        view = make_search_view([track])
        view.search_var.set("artysta b")
        self.assertEqual(view._on_search_enter(), "break")
        self.assertEqual(view._search_match_key, "A")


class RankingSearchNavigationTests(unittest.TestCase):
    def setUp(self):
        self.tracks = [
            make_track("A", "Arch Enemy", "War Eternal"),
            make_track("B", "Metallica", "War Pigs"),
            make_track("C", "Archive", "Enemy"),
            make_track("D", "Arch Enemy", "War Eternal Part 2"),
            make_track("E", "Other", "Song"),
        ]
        self.view = make_search_view(self.tracks)

    def enter(self, query):
        self.view.search_var.set(query)
        return self.view._on_search_enter()

    def shift_enter(self, query):
        self.view.search_var.set(query)
        return self.view._on_search_shift_enter()

    def test_enter_cycles_matches_and_wraps_to_first(self):
        self.enter("Enemy War")
        self.assertEqual(self.view._search_match_key, "A")
        self.assertEqual(self.view._search_query, "enemy war")

        self.enter("Enemy War")
        self.assertEqual(self.view._search_match_key, "D")

        self.enter("Enemy War")
        self.assertEqual(self.view._search_match_key, "A")

        self.assertEqual(
            self.view._scroll_ranking_to_index.call_args_list,
            [call(0), call(3), call(0)],
        )
        self.assertEqual(self.view._render_ranking.call_count, 3)

    def test_changing_query_resets_search_to_first_match(self):
        self.enter("war")
        self.enter("war")
        self.assertEqual(self.view._search_match_key, "B")

        self.view.search_var.set("archive")
        self.view._on_search_text_changed()
        self.assertIsNone(self.view._search_match_key)
        self.assertIsNone(self.view._search_query)
        self.view._render_ranking.reset_mock()
        self.view._scroll_ranking_to_index.reset_mock()

        self.enter("archive")
        self.assertEqual(self.view._search_match_key, "C")
        self.view._scroll_ranking_to_index.assert_called_once_with(2)

    def test_editing_active_query_clears_highlight(self):
        self.enter("war")
        self.view._render_ranking.reset_mock()
        self.view.search_var.set("war z")
        self.view._on_search_text_changed()
        self.assertIsNone(self.view._search_match_key)
        self.assertIsNone(self.view._search_query)
        self.view._render_ranking.assert_called_once_with()

    def test_no_match_clears_previous_highlight_and_does_not_scroll(self):
        self.enter("war")
        self.view._render_ranking.reset_mock()
        self.view._scroll_ranking_to_index.reset_mock()
        self.enter("not on this playlist")
        self.assertIsNone(self.view._search_match_key)
        self.assertEqual(self.view._search_query, "not on this playlist")
        self.view._render_ranking.assert_called_once_with()
        self.view._scroll_ranking_to_index.assert_not_called()

    def test_placeholder_is_not_treated_as_query(self):
        self.view._search_placeholder_active = True
        self.view.search_var.set("Szukaj w utworach")
        result = self.view._on_search_enter()
        self.assertEqual(result, "break")
        self.assertIsNone(self.view._search_match_key)
        self.view._render_ranking.assert_not_called()
        self.view._scroll_ranking_to_index.assert_not_called()

    def test_enter_keeps_first_match_without_previous_highlight(self):
        self.enter("war")
        self.view._scroll_ranking_to_index.assert_called_once_with(0)
        self.view._scroll_ranking_to_index.reset_mock()
        self.view._search_match_key = None
        self.view._search_query = "war"
        self.enter("war")
        self.view._scroll_ranking_to_index.assert_called_once_with(0)

    def test_shift_enter_starts_from_last_match_and_cycles_backward(self):
        self.shift_enter("Enemy War")
        self.assertEqual(self.view._search_match_key, "D")
        self.assertEqual(self.view._search_query, "enemy war")

        self.shift_enter("Enemy War")
        self.assertEqual(self.view._search_match_key, "A")

        self.shift_enter("Enemy War")
        self.assertEqual(self.view._search_match_key, "D")

        self.assertEqual(
            self.view._scroll_ranking_to_index.call_args_list,
            [call(3), call(0), call(3)],
        )
        self.assertEqual(self.view._render_ranking.call_count, 3)

    def test_shift_enter_after_enter_moves_previous_with_wrap(self):
        self.enter("Enemy War")
        self.assertEqual(self.view._search_match_key, "A")
        self.enter("Enemy War")
        self.assertEqual(self.view._search_match_key, "D")

        result = self.shift_enter("Enemy War")
        self.assertEqual(result, "break")
        self.assertEqual(self.view._search_match_key, "A")

        self.shift_enter("Enemy War")
        self.assertEqual(self.view._search_match_key, "D")

    def test_changing_query_resets_shift_enter_to_last_match(self):
        self.enter("war")
        self.view.search_var.set("archive")
        self.view._on_search_text_changed()
        self.view._scroll_ranking_to_index.reset_mock()

        self.shift_enter("archive")
        self.assertEqual(self.view._search_match_key, "C")
        self.view._scroll_ranking_to_index.assert_called_once_with(2)

    def test_shift_enter_without_matches_clears_previous_highlight(self):
        self.enter("war")
        self.view._render_ranking.reset_mock()
        self.view._scroll_ranking_to_index.reset_mock()

        result = self.shift_enter("not on this playlist")
        self.assertEqual(result, "break")
        self.assertIsNone(self.view._search_match_key)
        self.assertEqual(self.view._search_query, "not on this playlist")
        self.view._render_ranking.assert_called_once_with()
        self.view._scroll_ranking_to_index.assert_not_called()

    def test_shift_enter_on_placeholder_does_nothing(self):
        self.view._search_placeholder_active = True
        self.view.search_var.set("Szukaj w utworach")
        result = self.view._on_search_shift_enter()
        self.assertEqual(result, "break")
        self.assertIsNone(self.view._search_match_key)
        self.view._render_ranking.assert_not_called()
        self.view._scroll_ranking_to_index.assert_not_called()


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


class RankingSearchWordDeleteHelperTests(unittest.TestCase):
    def test_left_boundary_deletes_previous_word_and_skips_spaces(self):
        text = "foo bar baz"
        self.assertEqual(search_word_left_boundary(text, len(text)), 8)
        self.assertEqual(search_word_left_boundary(text, 8), 4)
        self.assertEqual(search_word_left_boundary(text, 4), 0)
        self.assertEqual(search_word_left_boundary(text, 0), 0)

    def test_left_boundary_inside_word_and_with_multiple_spaces(self):
        self.assertEqual(search_word_left_boundary("foo bar", 5), 4)
        self.assertEqual(search_word_left_boundary("foo   bar", 6), 0)
        self.assertEqual(search_word_left_boundary("Żółć gęślą", 11), 5)

    def test_right_boundary_deletes_next_word_with_trailing_spaces(self):
        text = "foo bar baz"
        self.assertEqual(search_word_right_boundary(text, 0), 4)
        self.assertEqual(search_word_right_boundary(text, 4), 8)
        self.assertEqual(search_word_right_boundary(text, 8), 11)
        self.assertEqual(search_word_right_boundary(text, 11), 11)

    def test_right_boundary_inside_word_skips_leading_spaces(self):
        self.assertEqual(search_word_right_boundary("foo bar", 5), 7)
        self.assertEqual(search_word_right_boundary("foo bar", 3), 7)
        self.assertEqual(search_word_right_boundary("foo   bar", 3), 9)
        self.assertEqual(search_word_right_boundary("Żółć gęślą", 0), 5)


class RankingSearchWordDeleteTests(unittest.TestCase):
    def make_view(self, text, cursor, selection=None):
        view = make_search_view([])
        view._search_placeholder_active = False
        view.search_entry = _FakeEntry(text, cursor, selection)
        return view

    def test_ctrl_backspace_deletes_word_to_the_left(self):
        view = self.make_view("enemy war eternal", 17)
        result = view._on_search_delete_word_left()
        self.assertEqual(result, "break")
        self.assertEqual(view.search_entry.get(), "enemy war ")
        self.assertEqual(view.search_entry.cursor, 10)

    def test_ctrl_delete_deletes_word_to_the_right(self):
        view = self.make_view("enemy war eternal", 0)
        result = view._on_search_delete_word_right()
        self.assertEqual(result, "break")
        self.assertEqual(view.search_entry.get(), "war eternal")
        self.assertEqual(view.search_entry.cursor, 0)

    def test_ctrl_delete_inside_word_removes_its_remainder(self):
        view = self.make_view("enemy war", 7)
        view._on_search_delete_word_right()
        self.assertEqual(view.search_entry.get(), "enemy w")

        view = self.make_view("enemy war", 8)
        view._on_search_delete_word_right()
        self.assertEqual(view.search_entry.get(), "enemy wa")

    def test_word_delete_supports_polish_characters(self):
        view = self.make_view("Żółć gęślą", 11)
        view._on_search_delete_word_left()
        self.assertEqual(view.search_entry.get(), "Żółć ")
        self.assertEqual(view.search_entry.cursor, 5)

    def test_word_delete_removes_selection_first(self):
        view = self.make_view("enemy war", 8, selection=(0, 5))
        view._on_search_delete_word_left()
        self.assertEqual(view.search_entry.get(), " war")
        self.assertEqual(view.search_entry.cursor, 0)

        view = self.make_view("enemy war", 8, selection=(5, 9))
        view._on_search_delete_word_right()
        self.assertEqual(view.search_entry.get(), "enemy")
        self.assertEqual(view.search_entry.cursor, 5)

    def test_word_delete_does_nothing_on_placeholder(self):
        view = self.make_view("Szukaj w utworach", 5)
        view._search_placeholder_active = True
        self.assertEqual(view._on_search_delete_word_left(), "break")
        self.assertEqual(view.search_entry.get(), "Szukaj w utworach")
        self.assertEqual(view._on_search_delete_word_right(), "break")
        self.assertEqual(view.search_entry.get(), "Szukaj w utworach")


class RankingSearchBlurTests(unittest.TestCase):
    def make_view(self):
        entry = object()
        view = object.__new__(SortView)
        view.search_entry = entry
        view.ranking_canvas = SimpleNamespace(focus_set=Mock())
        view.container = SimpleNamespace(focus_set=Mock())
        view.root = SimpleNamespace(
            focus_get=Mock(return_value=entry), focus_set=Mock()
        )
        return view

    def test_escape_blurs_search_field_to_ranking(self):
        view = self.make_view()
        result = SortView._on_search_escape(view)
        self.assertEqual(result, "break")
        view.ranking_canvas.focus_set.assert_called_once_with()
        view.root.focus_set.assert_not_called()

    def test_click_outside_search_field_blurs_it(self):
        view = self.make_view()
        clicked = SimpleNamespace(focus_set=Mock())
        SortView._on_root_click(view, SimpleNamespace(widget=clicked))
        clicked.focus_set.assert_called_once_with()
        view.ranking_canvas.focus_set.assert_not_called()

    def test_click_inside_search_field_keeps_focus(self):
        view = self.make_view()
        SortView._on_root_click(view, SimpleNamespace(widget=view.search_entry))
        view.ranking_canvas.focus_set.assert_not_called()
        view.root.focus_set.assert_not_called()

    def test_click_outside_does_nothing_when_search_not_focused(self):
        view = self.make_view()
        view.root.focus_get.return_value = object()
        clicked = SimpleNamespace(focus_set=Mock())
        SortView._on_root_click(view, SimpleNamespace(widget=clicked))
        clicked.focus_set.assert_not_called()
        view.ranking_canvas.focus_set.assert_not_called()

    def test_click_target_without_focus_set_falls_back_to_ranking(self):
        view = self.make_view()
        SortView._on_root_click(view, SimpleNamespace(widget=object()))
        view.ranking_canvas.focus_set.assert_called_once_with()


class RankingSearchNoResultsBorderTests(unittest.TestCase):
    def make_view(self, *, placeholder_active=False):
        tracks = [
            make_track("A", "Arch Enemy", "War Eternal"),
            make_track("B", "Metallica", "War Pigs"),
        ]
        view = make_search_view(tracks)
        view._search_placeholder_active = placeholder_active
        view._search_no_results = False
        view.search_entry = SimpleNamespace(configure=Mock())
        return view

    def assert_border(self, view, highlight, background=None):
        view.search_entry.configure.assert_called_with(
            highlightcolor=highlight,
            highlightbackground=highlight if background is None else background,
        )

    def test_enter_without_matches_turns_border_red(self):
        view = self.make_view()
        view.search_var.set("nothing here")
        result = view._on_search_enter()
        self.assertEqual(result, "break")
        self.assertTrue(view._search_no_results)
        self.assert_border(view, LOSS)

    def test_enter_with_matches_restores_green_border(self):
        view = self.make_view()
        view.search_var.set("nothing here")
        view._on_search_enter()
        self.assertTrue(view._search_no_results)

        view.search_entry.configure.reset_mock()
        view.search_var.set("enemy war")
        view._on_search_enter()
        self.assertFalse(view._search_no_results)
        self.assertEqual(view._search_match_key, "A")
        self.assert_border(view, ACCENT, CARD_BORDER)

    def test_editing_query_clears_red_border(self):
        view = self.make_view()
        view.search_var.set("nothing here")
        view._on_search_enter()
        self.assertTrue(view._search_no_results)

        view.search_entry.configure.reset_mock()
        view.search_var.set("nothing here!")
        view._on_search_text_changed()
        self.assertFalse(view._search_no_results)
        self.assert_border(view, ACCENT, CARD_BORDER)

    def test_empty_enter_or_valid_edit_clears_red_border(self):
        view = self.make_view()
        view.search_var.set("nothing here")
        view._on_search_enter()
        view.search_entry.configure.reset_mock()
        view.search_var.set("   ")
        view._on_search_enter()
        self.assertFalse(view._search_no_results)
        self.assert_border(view, ACCENT, CARD_BORDER)

    def test_placeholder_enter_does_not_turn_border_red(self):
        view = self.make_view(placeholder_active=True)
        view.search_var.set("Szukaj w utworach")
        view._on_search_enter()
        self.assertFalse(view._search_no_results)
        view.search_entry.configure.assert_not_called()


class RankingSearchScrollTests(unittest.TestCase):
    def make_view(self, count, view_height):
        tracks = [make_track(str(i), "Artist", f"Song {i}") for i in range(count)]
        return make_search_view(tracks, view_height=view_height)

    def test_middle_row_is_centered(self):
        view = self.make_view(20, 280)
        SortView._scroll_ranking_to_index(view, 10)
        view.ranking_canvas.yview_moveto.assert_called_once()
        fraction = view.ranking_canvas.yview_moveto.call_args.args[0]
        self.assertAlmostEqual(fraction, 154 / 560)

    def test_first_and_last_rows_are_clamped_to_list_edges(self):
        view = self.make_view(20, 280)
        SortView._scroll_ranking_to_index(view, 0)
        self.assertEqual(view.ranking_canvas.yview_moveto.call_args.args[0], 0.0)

        view.ranking_canvas.yview_moveto.reset_mock()
        SortView._scroll_ranking_to_index(view, 19)
        self.assertAlmostEqual(
            view.ranking_canvas.yview_moveto.call_args.args[0], 280 / 560
        )

    def test_out_of_range_index_is_clamped_to_last_row(self):
        view = self.make_view(20, 280)
        SortView._scroll_ranking_to_index(view, 999)
        self.assertAlmostEqual(
            view.ranking_canvas.yview_moveto.call_args.args[0], 280 / 560
        )

    def test_short_list_does_not_scroll(self):
        view = self.make_view(3, 280)
        SortView._scroll_ranking_to_index(view, 2)
        view.ranking_canvas.yview_moveto.assert_called_once_with(0.0)


class RankingSearchFocusTests(unittest.TestCase):
    def setUp(self):
        self.view = object.__new__(SortView)
        self.view.language = "pl"
        self.view._search_placeholder_active = True
        self.view._search_query = None
        self.view._search_match_key = None
        self.view._render_ranking = Mock()
        self.view.search_var = _FakeVar("Szukaj w utworach")
        self.view.search_entry = SimpleNamespace(configure=Mock())

    def test_focus_in_clears_placeholder_and_focus_out_restores_it(self):
        SortView._on_search_focus_in(self.view)
        self.assertFalse(self.view._search_placeholder_active)
        self.assertEqual(self.view.search_var.get(), "")
        self.view.search_entry.configure.assert_called_with(fg=TEXT)

        self.view.search_entry.configure.reset_mock()
        SortView._on_search_focus_out(self.view)
        self.assertTrue(self.view._search_placeholder_active)
        self.assertEqual(self.view.search_var.get(), "Szukaj w utworach")
        self.view.search_entry.configure.assert_called_with(fg=MUTED)

    def test_focus_out_keeps_typed_query(self):
        self.view._search_placeholder_active = False
        self.view.search_var.set("enemy war")
        SortView._on_search_focus_out(self.view)
        self.assertFalse(self.view._search_placeholder_active)
        self.assertEqual(self.view.search_var.get(), "enemy war")
        self.view.search_entry.configure.assert_not_called()

    def test_placeholder_enter_does_not_scroll(self):
        self.view._ranking_tracks = [make_track("A", "Arch Enemy", "War Eternal")]
        self.view._scroll_ranking_to_index = Mock()
        SortView._on_search_enter(self.view)
        self.assertIsNone(self.view._search_match_key)
        self.view._scroll_ranking_to_index.assert_not_called()


class RankingSearchHighlightRenderTests(unittest.TestCase):
    def make_render_view(self, tracks, search_key):
        canvas = Mock()
        canvas.yview.return_value = (0.0, 1.0)
        canvas.winfo_height.return_value = 400
        font = Mock()
        font.measure.side_effect = lambda text: len(text) * 8
        repo = SimpleNamespace(
            get_ranked_tracks=Mock(return_value=tracks),
            get_playlist_rating_mode=Mock(return_value="default"),
        )
        view = object.__new__(SortView)
        view.ranking_canvas = canvas
        view.ranking_header_canvas = Mock()
        view.language = "pl"
        view._ranking_tracks = []
        view._ranking_copy_rows = []
        view._ranking_selection_start = None
        view._ranking_selection_end = None
        view._ranking_highlights = {}
        view._ranking_photo_items = {}
        view._ranking_font = font
        view._ranking_elo_font = font
        view._ranking_change_font = font
        view._small_font = font
        view._mini_photos = {}
        view._mini_placeholder_photo = Mock(return_value=object())
        view._queue_mini_cover = Mock()
        view._update_ranking_scrollregion = Mock()
        view._search_match_key = search_key
        view.session = SimpleNamespace(
            repo=repo,
            playlist_id="PL",
            left=None,
            right=None,
            elo_config=SimpleNamespace(initial_rating=1500.0),
        )
        return view

    def test_render_draws_light_highlight_on_matching_row(self):
        tracks = [
            make_track("A", "Artist", "First"),
            make_track("B", "Artist", "Second"),
            make_track("C", "Artist", "Third"),
        ]
        view = self.make_render_view(tracks, "B")
        SortView._render_ranking(view)

        hit_calls = [
            call
            for call in view.ranking_canvas.create_rectangle.call_args_list
            if "ranking_search_hit" in (call.kwargs.get("tags") or ())
        ]
        self.assertEqual(len(hit_calls), 1)
        args, kwargs = hit_calls[0]
        self.assertEqual(args, (0, 28, 440, 56))
        self.assertEqual(kwargs["fill"], RANKING_SEARCH_ROW_BG)
        self.assertEqual(kwargs["tags"], ("ranking_search_hit", "key:B"))

    def test_render_clears_stale_highlight_when_track_is_gone(self):
        tracks = [make_track("A", "Artist", "First")]
        view = self.make_render_view(tracks, "MISSING")
        SortView._render_ranking(view)
        self.assertIsNone(view._search_match_key)
        self.assertFalse(
            any(
                "ranking_search_hit" in (call.kwargs.get("tags") or ())
                for call in view.ranking_canvas.create_rectangle.call_args_list
            )
        )


if __name__ == "__main__":
    unittest.main()
