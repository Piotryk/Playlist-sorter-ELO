import tests  # noqa: F401
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from elo import EloConfig, update_ratings
from models import PlaylistItem, Rating
from repository import Repository
from ui.sort_view import (
    DEFAULT_WINDOW_WIDTH,
    MIN_WINDOW_WIDTH,
    POSITION_CHANGE_SAME,
    RANKING_CANVAS_WIDTH,
    RANKING_CHANGE_CENTER_X,
    RANKING_ELO_GAP,
    RANKING_ELO_GAMES_GAP,
    RANKING_ELO_WIDTH,
    RANKING_GAMES_WIDTH,
    RANKING_MIN_CANVAS_WIDTH,
    RANKING_PADDING_X,
    RANKING_PRESORTED_COVER_X,
    RANKING_PRESORTED_TEXT_X,
    RANKING_ROW_HEIGHT,
    RANKING_TEXT_X,
    SortView,
    first_artist,
    fit_ranking_width,
    format_elo,
    format_ranking_elo,
    format_ranking_elo_parts,
    format_ranking_label,
    format_ranking_position,
    format_ranking_stats,
    ranking_draws,
    ranking_elo_color,
    ranking_elo_games_positions,
    ranking_position_change,
    ranking_text_max_width,
    sanitize_title,
)
from ui.text_layout import fit_title_lines
from ui.theme import (
    ACCENT,
    LOSS,
    MUTED,
    STATS_DRAW_COLOR,
    STATS_LOSS_COLOR,
    STATS_WIN_COLOR,
    TEXT,
    WARN,
)
from ui.translations import tr

# Expected default-width title columns (previously module constants in sort_view).
DEFAULT_RANKING_TEXT_MAX_WIDTH = (
    RANKING_CANVAS_WIDTH
    - RANKING_TEXT_X
    - RANKING_ELO_WIDTH
    - RANKING_ELO_GAP
    - RANKING_ELO_GAMES_GAP
    - RANKING_GAMES_WIDTH
    - RANKING_PADDING_X
)
PRESORTED_RANKING_TEXT_MAX_WIDTH = (
    RANKING_CANVAS_WIDTH
    - RANKING_PRESORTED_TEXT_X
    - RANKING_ELO_WIDTH
    - RANKING_ELO_GAP
    - RANKING_ELO_GAMES_GAP
    - RANKING_GAMES_WIDTH
    - RANKING_PADDING_X
)


def make_item(position, track_key, *, occurrence=1, is_duplicate=False, artists="Artysta", name=None):
    return PlaylistItem(
        item_key=f"{track_key}#{occurrence}",
        position=position,
        track_key=track_key,
        track_id=track_key,
        uri=f"spotify:track:{track_key}",
        name=name if name is not None else f"Tytuł {track_key}",
        artists=artists,
        image_url=None,
        duration_ms=200000,
        is_local=False,
        is_duplicate=is_duplicate,
    )


def make_track(
    rating=1500.0,
    games=0,
    wins=0,
    rating_key="K",
    marked_for_removal=False,
):
    return Rating(
        track_key=rating_key,
        track_id=rating_key,
        uri=f"spotify:track:{rating_key}",
        name="Tytuł",
        artists="Artysta",
        image_url=None,
        duration_ms=200000,
        is_local=False,
        rating=rating,
        games=games,
        wins=wins,
        losses=max(0, games - wins),
        marked_for_removal=marked_for_removal,
    )


class RankingRenderTest(unittest.TestCase):
    def test_ranking_elo_and_stats_positions_keep_fixed_spacing(self):
        def measure(text):
            return len(text) * 6

        stats_1 = "(5 - 2|1|2)"
        stats_2 = "(10 - 10|10|10)"
        elo_left_1, elo_right_1, stats_left_1, stats_right_1 = (
            ranking_elo_games_positions("1520", stats_1, measure)
        )
        elo_left_2, elo_right_2, stats_left_2, stats_right_2 = (
            ranking_elo_games_positions("1520", stats_2, measure)
        )

        # Changing the number of digits in stats does not move ELO or the column start.
        self.assertEqual(elo_left_1, elo_left_2)
        self.assertEqual(elo_right_1, elo_right_2)
        self.assertEqual(stats_left_1, stats_left_2)
        self.assertEqual(stats_left_1 - elo_right_1, RANKING_ELO_GAMES_GAP)
        self.assertEqual(stats_right_2 - stats_left_2, len(stats_2) * 6)
        self.assertEqual(
            stats_left_1 + RANKING_GAMES_WIDTH,
            RANKING_CANVAS_WIDTH - RANKING_PADDING_X,
        )
        self.assertLessEqual(
            stats_right_2,
            RANKING_CANVAS_WIDTH - RANKING_PADDING_X,
        )

    def test_marked_track_renders_visible_strikethrough(self):
        track = make_track(marked_for_removal=True)
        canvas = Mock()
        canvas.yview.return_value = (0.0, 1.0)
        canvas.winfo_height.return_value = 400
        font = Mock()
        font.measure.side_effect = lambda text: len(text) * 8
        repo = SimpleNamespace(
            get_ranked_tracks=Mock(return_value=[track]),
            get_playlist_rating_mode=Mock(return_value="normal"),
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
        view.session = SimpleNamespace(
            repo=repo,
            playlist_id="PL",
            left=None,
            right=None,
            elo_config=SimpleNamespace(initial_rating=1500.0),
        )

        SortView._render_ranking(view)

        canvas.create_line.assert_called_once()
        args, kwargs = canvas.create_line.call_args
        self.assertEqual(args[0], RANKING_TEXT_X)
        self.assertEqual(args[1], RANKING_ROW_HEIGHT // 2)
        self.assertEqual(args[2], RANKING_TEXT_X + font.measure("Artysta - Tytuł"))
        self.assertEqual(args[3], RANKING_ROW_HEIGHT // 2)
        self.assertEqual(kwargs["tags"], ("ranking_strikethrough", "key:K"))

    def test_ranking_render_keeps_elo_x_stable_when_game_digits_change(self):
        tracks = [
            make_track(1520.0, games=1, rating_key="A"),
            make_track(1520.0, games=10, rating_key="B"),
        ]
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
        view.session = SimpleNamespace(
            repo=repo,
            playlist_id="PL",
            left=None,
            right=None,
            elo_config=SimpleNamespace(initial_rating=1500.0),
        )

        SortView._render_ranking(view)

        elo_x = {}
        stats_left_x = {}
        for call in canvas.create_text.call_args_list:
            tags = call.kwargs.get("tags") or ()
            key = next((tag[4:] for tag in tags if tag.startswith("key:")), None)
            if "ranking_elo" in tags:
                elo_x[key] = call.args[0]
            elif (
                "ranking_stats" in tags
                and call.kwargs.get("text") == "("
            ):
                stats_left_x[key] = call.args[0]
        self.assertEqual(elo_x["A"], elo_x["B"])
        self.assertEqual(stats_left_x["A"], stats_left_x["B"])
        self.assertEqual(
            stats_left_x["A"] - elo_x["A"], RANKING_ELO_GAMES_GAP
        )

    def test_presorted_ranking_renders_change_column_and_aligned_selection(self):
        long_track = Rating(
            **{
                **make_track(1520.0, games=1, rating_key="A").__dict__,
                "name": (
                    "Bardzo długi tytuł utworu do sprawdzenia skracania "
                    "w węższej kolumnie rankingu"
                ),
            }
        )
        tracks = [
            long_track,
            make_track(1510.0, games=1, rating_key="B"),
            make_track(1500.0, games=1, rating_key="C"),
        ]
        canvas = Mock()
        canvas.yview.return_value = (0.0, 1.0)
        canvas.winfo_height.return_value = 400
        font = Mock()
        font.measure.side_effect = lambda text: len(text) * 8
        repo = SimpleNamespace(
            get_ranked_tracks=Mock(return_value=tracks),
            get_playlist_rating_mode=Mock(return_value="presorted"),
            get_ranking_start_positions=Mock(
                return_value={"A": 2, "B": 4, "C": 2}
            ),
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
        view.session = SimpleNamespace(
            repo=repo,
            playlist_id="PL",
            left=None,
            right=None,
            elo_config=SimpleNamespace(initial_rating=1500.0),
        )

        SortView._render_ranking(view)

        changes = {}
        label_text = {}
        for call in canvas.create_text.call_args_list:
            tags = call.kwargs.get("tags") or ()
            key = next((tag[4:] for tag in tags if tag.startswith("key:")), None)
            if "ranking_change" in tags:
                changes[key] = (
                    call.args[0],
                    call.kwargs["text"],
                    call.kwargs["fill"],
                    call.kwargs["font"],
                    call.kwargs["anchor"],
                )
            elif "ranking_label" in tags:
                label_text[key] = call.kwargs["text"]

        self.assertEqual(set(changes), {"A", "B", "C"})
        for key, (_x, _text, _fill, used_font, anchor) in changes.items():
            self.assertEqual(changes[key][0], RANKING_CHANGE_CENTER_X)
            self.assertEqual(used_font, font)
            self.assertEqual(anchor, "center")
        self.assertEqual(changes["A"][1:3], ("+1", ACCENT))
        self.assertEqual(changes["B"][1:3], ("+2", ACCENT))
        self.assertEqual(changes["C"][1:3], ("-1", LOSS))
        self.assertFalse(
            any(
                "ranking_arrow" in (call.kwargs.get("tags") or ())
                for call in canvas.create_text.call_args_list
            )
        )
        # In presorted the title is shortened to its column with the position change column.
        self.assertTrue(label_text["A"].endswith("…"))
        self.assertLessEqual(font.measure(label_text["A"]), PRESORTED_RANKING_TEXT_MAX_WIDTH)

        # Selection starts at the presorted label, not at the position change column.
        view._ranking_selection_start = (0, 0)
        view._ranking_selection_end = (0, 1)
        SortView._draw_ranking_selection(view)
        rect_args, _rect_kwargs = canvas.create_rectangle.call_args
        self.assertEqual(rect_args[0], RANKING_PRESORTED_TEXT_X - 3)

    def test_narrower_ranking_column_truncates_presorted_title_earlier(self):
        def measure(text):
            return len(text) * 4

        text = (
            "Bardzo długi artysta - Bardzo długi tytuł utworu "
            "do sprawdzenia skracania w rankingu"
        )
        default_fitted = fit_title_lines(
            text,
            DEFAULT_RANKING_TEXT_MAX_WIDTH,
            measure,
            max_lines=1,
            ellipsis="…",
        )
        presorted_fitted = fit_title_lines(
            text,
            PRESORTED_RANKING_TEXT_MAX_WIDTH,
            measure,
            max_lines=1,
            ellipsis="…",
        )
        self.assertTrue(default_fitted.endswith("…"))
        self.assertTrue(presorted_fitted.endswith("…"))
        self.assertLess(len(presorted_fitted), len(default_fitted))
        self.assertLessEqual(
            measure(presorted_fitted), PRESORTED_RANKING_TEXT_MAX_WIDTH
        )
        self.assertEqual(
            RANKING_PRESORTED_COVER_X + 16 + 8,
            RANKING_PRESORTED_TEXT_X,
        )

    def test_narrow_ranking_width_reduces_text_space_without_moving_columns(self):
        narrow_width = RANKING_MIN_CANVAS_WIDTH
        default_text = ranking_text_max_width(RANKING_CANVAS_WIDTH, False)
        narrow_text = ranking_text_max_width(narrow_width, False)
        narrow_presorted_text = ranking_text_max_width(narrow_width, True)

        self.assertEqual(default_text, DEFAULT_RANKING_TEXT_MAX_WIDTH)
        self.assertEqual(
            ranking_text_max_width(RANKING_CANVAS_WIDTH, True),
            PRESORTED_RANKING_TEXT_MAX_WIDTH,
        )
        self.assertEqual(
            DEFAULT_RANKING_TEXT_MAX_WIDTH - narrow_text,
            RANKING_CANVAS_WIDTH - narrow_width,
        )
        self.assertEqual(
            narrow_text - narrow_presorted_text,
            RANKING_PRESORTED_TEXT_X - RANKING_TEXT_X,
        )
        self.assertGreater(narrow_presorted_text, 0)

        def measure(text):
            return len(text) * 8

        def stats_measure(text):
            return len(text) * 6

        stats_text = "(10 - 10|10|10)"
        elo_left, elo_right, stats_left, stats_right = (
            ranking_elo_games_positions(
                "1520", stats_text, stats_measure, canvas_width=narrow_width
            )
        )
        self.assertEqual(
            stats_left + RANKING_GAMES_WIDTH,
            narrow_width - RANKING_PADDING_X,
        )
        self.assertEqual(stats_left - elo_right, RANKING_ELO_GAMES_GAP)
        self.assertGreater(elo_left, RANKING_TEXT_X + narrow_text)
        self.assertLessEqual(stats_right, narrow_width - RANKING_PADDING_X)

    def test_narrow_ranking_render_truncates_title_and_keeps_elo_and_selection_inside(self):
        narrow_width = RANKING_MIN_CANVAS_WIDTH
        long_track = Rating(
            **{
                **make_track(1520.0, games=10, rating_key="A").__dict__,
                "name": (
                    "Bardzo długi tytuł utworu do sprawdzenia skracania "
                    "w węższej kolumnie rankingu"
                ),
            }
        )
        tracks = [long_track, make_track(1510.0, games=10, rating_key="B")]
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
        view._ranking_canvas_width = narrow_width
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
        view.session = SimpleNamespace(
            repo=repo,
            playlist_id="PL",
            left=None,
            right=None,
            elo_config=SimpleNamespace(initial_rating=1500.0),
        )

        SortView._render_ranking(view)

        label_text = {}
        elo_x = {}
        stats_left_x = {}
        for call in canvas.create_text.call_args_list:
            tags = call.kwargs.get("tags") or ()
            key = next((tag[4:] for tag in tags if tag.startswith("key:")), None)
            if "ranking_label" in tags:
                label_text[key] = call.kwargs["text"]
            elif "ranking_elo" in tags:
                elo_x[key] = call.args[0]
            elif (
                "ranking_stats" in tags
                and call.kwargs.get("text") == "("
            ):
                stats_left_x[key] = call.args[0]

        max_text = ranking_text_max_width(narrow_width, False)
        fitted = label_text["A"]
        self.assertTrue(fitted.endswith("…"))
        self.assertLessEqual(font.measure(fitted), max_text)
        expected_stats_left = (
            narrow_width - RANKING_PADDING_X - RANKING_GAMES_WIDTH
        )
        self.assertEqual(stats_left_x["A"], expected_stats_left)
        self.assertEqual(stats_left_x["A"] - elo_x["A"], RANKING_ELO_GAMES_GAP)
        self.assertEqual(view._ranking_copy_rows[0]["label_x"], RANKING_TEXT_X)
        self.assertEqual(
            view._ranking_copy_rows[0]["stats"],
            "(10 - 0|10|0)",
        )

        header_canvas = view.ranking_header_canvas
        header_calls = {
            call.kwargs.get("tags")[1]: call
            for call in header_canvas.create_text.call_args_list
        }
        elo_right_x = expected_stats_left - RANKING_ELO_GAMES_GAP
        self.assertEqual(
            header_calls["ranking_elo_header"].args[0], elo_right_x
        )
        self.assertEqual(
            header_calls["ranking_elo_header"].kwargs.get("anchor"), "e"
        )
        self.assertEqual(
            header_calls["ranking_elo_header"].kwargs.get("text"),
            tr("ranking.elo", "pl"),
        )
        self.assertEqual(
            header_calls["ranking_stats_header"].args[0], expected_stats_left
        )
        self.assertEqual(
            header_calls["ranking_stats_header"].kwargs.get("anchor"), "w"
        )
        self.assertEqual(
            header_calls["ranking_stats_header"].kwargs.get("text"),
            tr("ranking.elo_stats", "pl"),
        )

        view._ranking_selection_start = (0, 0)
        view._ranking_selection_end = (0, 1)
        SortView._draw_ranking_selection(view)
        rect_args, _rect_kwargs = canvas.create_rectangle.call_args
        self.assertEqual(rect_args[0], RANKING_TEXT_X - 3)
        self.assertEqual(rect_args[2], narrow_width - 2)


class ResponsiveRankingResizeTest(unittest.TestCase):
    def test_fit_ranking_width_keeps_defaults_and_shrinks_to_minimum(self):
        self.assertEqual(
            fit_ranking_width(DEFAULT_WINDOW_WIDTH), RANKING_CANVAS_WIDTH
        )
        self.assertEqual(
            fit_ranking_width(DEFAULT_WINDOW_WIDTH + 400), RANKING_CANVAS_WIDTH
        )
        self.assertEqual(
            fit_ranking_width(MIN_WINDOW_WIDTH), RANKING_MIN_CANVAS_WIDTH
        )
        self.assertEqual(
            fit_ranking_width(MIN_WINDOW_WIDTH - 100), RANKING_MIN_CANVAS_WIDTH
        )
        self.assertEqual(fit_ranking_width(1360), 368)
        widths = [fit_ranking_width(w) for w in range(1200, 1581, 20)]
        self.assertEqual(widths, sorted(widths))
        self.assertTrue(all(RANKING_MIN_CANVAS_WIDTH <= w <= RANKING_CANVAS_WIDTH for w in widths))

    def test_container_configure_trailing_debounce_reschedules_resize(self):
        view = object.__new__(SortView)
        view._shutdown = False
        view._ranking_canvas_width = RANKING_CANVAS_WIDTH
        view._pending_ranking_width = RANKING_CANVAS_WIDTH
        view._ranking_resize_job = None
        view.root = Mock()
        view.root.after.side_effect = ["job1", "job2"]

        SortView._on_container_configure(
            view, SimpleNamespace(width=MIN_WINDOW_WIDTH)
        )
        self.assertEqual(view._pending_ranking_width, RANKING_MIN_CANVAS_WIDTH)
        self.assertEqual(view.root.after.call_count, 1)
        self.assertEqual(view._ranking_resize_job, "job1")

        SortView._on_container_configure(view, SimpleNamespace(width=1360))
        self.assertEqual(view._pending_ranking_width, 368)
        self.assertEqual(view.root.after.call_count, 2)
        view.root.after_cancel.assert_called_once_with("job1")
        self.assertEqual(view._ranking_resize_job, "job2")

    def test_container_configure_back_to_current_width_cancels_pending_resize(self):
        view = object.__new__(SortView)
        view._shutdown = False
        view._ranking_canvas_width = RANKING_CANVAS_WIDTH
        view._pending_ranking_width = RANKING_CANVAS_WIDTH
        view._ranking_resize_job = None
        view.root = Mock()
        view.root.after.return_value = "job"

        SortView._on_container_configure(view, SimpleNamespace(width=1360))
        self.assertEqual(view._ranking_resize_job, "job")
        SortView._on_container_configure(
            view, SimpleNamespace(width=DEFAULT_WINDOW_WIDTH)
        )
        self.assertEqual(view._pending_ranking_width, RANKING_CANVAS_WIDTH)
        view.root.after.assert_called_once()
        view.root.after_cancel.assert_called_once_with("job")
        self.assertIsNone(view._ranking_resize_job)

    def test_ranking_resize_timer_waits_while_mouse_button_is_down(self):
        view = object.__new__(SortView)
        view._shutdown = False
        view._ranking_resize_job = "job"
        view._pending_ranking_width = RANKING_MIN_CANVAS_WIDTH
        view.root = Mock()
        view.root.after.return_value = "job2"
        view._apply_responsive_ranking_width = Mock()

        with patch("ui.sort_view.primary_mouse_button_down", return_value=True):
            SortView._on_ranking_resize_timer(view)
        self.assertEqual(view._ranking_resize_job, "job2")
        view._apply_responsive_ranking_width.assert_not_called()

        with patch("ui.sort_view.primary_mouse_button_down", return_value=False):
            SortView._on_ranking_resize_timer(view)
        view._apply_responsive_ranking_width.assert_called_once_with()

    def test_apply_responsive_ranking_width_configures_canvases_and_rerenders(self):
        view = object.__new__(SortView)
        view._shutdown = False
        view._ranking_resize_job = "job"
        view._ranking_canvas_width = RANKING_CANVAS_WIDTH
        view._pending_ranking_width = RANKING_MIN_CANVAS_WIDTH
        view.ranking_canvas = Mock()
        view.ranking_header_canvas = Mock()
        view._render_ranking = Mock()

        SortView._apply_responsive_ranking_width(view)

        self.assertIsNone(view._ranking_resize_job)
        self.assertEqual(view._ranking_canvas_width, RANKING_MIN_CANVAS_WIDTH)
        view.ranking_canvas.configure.assert_called_once_with(
            width=RANKING_MIN_CANVAS_WIDTH
        )
        view.ranking_header_canvas.configure.assert_called_once_with(
            width=RANKING_MIN_CANVAS_WIDTH
        )
        view._render_ranking.assert_called_once_with()

    def test_apply_does_nothing_when_ranking_width_is_unchanged(self):
        view = object.__new__(SortView)
        view._shutdown = False
        view._ranking_resize_job = "job"
        view._ranking_canvas_width = RANKING_CANVAS_WIDTH
        view._pending_ranking_width = RANKING_CANVAS_WIDTH
        view.ranking_canvas = Mock()
        view.ranking_header_canvas = Mock()
        view._render_ranking = Mock()

        SortView._apply_responsive_ranking_width(view)

        self.assertIsNone(view._ranking_resize_job)
        view.ranking_canvas.configure.assert_not_called()
        view.ranking_header_canvas.configure.assert_not_called()
        view._render_ranking.assert_not_called()


class RepositoryRankingTest(unittest.TestCase):
    def setUp(self):
        self.repo = Repository(":memory:")
        self.addCleanup(self.repo.close)
        self.playlist = "PL"

    def sync(self, items):
        return self.repo.sync_playlist(self.playlist, "Testy", items)

    def ranked_keys(self):
        return [t.track_key for t in self.repo.get_ranked_tracks(self.playlist)]

    def vote(self, left_key, right_key, winner_key):
        left = self.repo.get_track_rating(self.playlist, left_key)
        right = self.repo.get_track_rating(self.playlist, right_key)
        cfg = EloConfig()
        update = update_ratings(
            left.rating,
            left.games,
            right.rating,
            right.games,
            winner_is_a=(winner_key == left_key),
            config=cfg,
        )
        self.repo.record_vote(
            self.playlist,
            left_key,
            right_key,
            winner_key,
            left.rating,
            right.rating,
            update,
        )

    def test_initial_order_follows_playlist_not_track_key(self):
        self.sync([make_item(i, key) for i, key in enumerate(["Z", "A", "M", "B"])])
        self.assertEqual(self.ranked_keys(), ["Z", "A", "M", "B"])
        self.assertTrue(all(t.rating == 1500.0 and t.games == 0 for t in self.repo.get_ranked_tracks(self.playlist)))

    def test_votes_sort_by_rating_then_wins_then_position(self):
        self.sync([make_item(i, key) for i, key in enumerate(["A", "B", "C", "D"])])
        self.vote("A", "B", "B")  # B 1520, A 1480
        self.assertEqual(self.ranked_keys(), ["B", "C", "D", "A"])
        self.vote("C", "D", "D")  # D 1520 (1 win), C 1480
        # B and D have 1520 and 1 win each -> original position decides (B before D).
        self.assertEqual(self.ranked_keys(), ["B", "D", "A", "C"])
        # With equal ratings more wins win, even from a later position.
        with self.repo.conn:
            self.repo.conn.execute(
                "UPDATE ratings SET wins = 2 WHERE playlist_id = ? AND track_key = 'D'",
                (self.playlist,),
            )
            self.repo.conn.execute(
                "UPDATE ratings SET wins = 1 WHERE playlist_id = ? AND track_key = 'B'",
                (self.playlist,),
            )
        self.assertEqual(self.ranked_keys(), ["D", "B", "A", "C"])

    def test_ranking_excludes_removed_and_deduplicates_occurrences(self):
        self.sync(
            [
                make_item(0, "A"),
                make_item(1, "B"),
                make_item(2, "A", occurrence=2, is_duplicate=True),
                make_item(3, "C"),
            ]
        )
        self.assertEqual(self.ranked_keys(), ["A", "B", "C"])
        self.sync([make_item(0, "C"), make_item(1, "B")])
        self.assertEqual(self.ranked_keys(), ["C", "B"])

    def test_reset_restores_playlist_order_and_defaults(self):
        self.sync([make_item(i, key) for i, key in enumerate(["Z", "A", "M"])])
        self.vote("Z", "A", "A")
        self.assertEqual(self.ranked_keys(), ["A", "M", "Z"])
        self.repo.reset_ratings(self.playlist, 1500.0)
        rows = self.repo.get_ranked_tracks(self.playlist)
        self.assertEqual([t.track_key for t in rows], ["Z", "A", "M"])
        self.assertTrue(all(t.rating == 1500.0 and t.games == 0 and t.wins == 0 for t in rows))


class RankingDisplayHelpersTest(unittest.TestCase):
    def test_label_uses_artist_then_title_with_fallbacks(self):
        track = make_track()
        self.assertEqual(format_ranking_label(track), "Artysta - Tytuł")
        track = Rating(
            **{**make_track().__dict__, "artists": "", "name": "  Tytuł  \n z  spacjami "}
        )
        self.assertEqual(format_ranking_label(track), "Nieznany artysta - Tytuł z spacjami")
        track = Rating(**{**make_track().__dict__, "artists": "  Artysta\tX ", "name": "   "})
        self.assertEqual(format_ranking_label(track), "Artysta X - Bez tytułu")

    def test_placeholders_are_localized_in_both_languages(self):
        empty = Rating(**{**make_track().__dict__, "artists": "", "name": ""})
        legacy = Rating(
            **{
                **make_track().__dict__,
                "artists": "Nieznany artysta",
                "name": "(bez tytułu)",
            }
        )
        for track in (empty, legacy):
            with self.subTest(track=track):
                self.assertEqual(
                    format_ranking_label(track, "en"), "Unknown artist - Untitled"
                )
                self.assertEqual(
                    format_ranking_label(track, "pl"),
                    "Nieznany artysta - Bez tytułu",
                )
        unavailable = Rating(
            **{
                **make_track().__dict__,
                "track_key": "unavailable:3",
                "artists": "",
                "name": "",
            }
        )
        self.assertEqual(
            format_ranking_label(unavailable, "en"),
            "Unknown artist - (Unavailable track)",
        )
        self.assertEqual(
            format_ranking_label(unavailable, "pl"),
            "Nieznany artysta - (niedostępny utwór)",
        )

    def test_label_uses_first_artist_and_sanitized_title_only_for_display(self):
        track = Rating(
            **{
                **make_track().__dict__,
                "artists": "Artysta A, Artysta B",
                "name": "Tytuł (Radio Edit) - Live",
            }
        )
        self.assertEqual(format_ranking_label(track), "Artysta A - Tytuł - Live")
        # The domain does not mutate input data.
        self.assertEqual(track.artists, "Artysta A, Artysta B")
        self.assertEqual(track.name, "Tytuł (Radio Edit) - Live")

    def test_first_artist_helper(self):
        self.assertEqual(first_artist("Artysta A, Artysta B"), "Artysta A")
        self.assertEqual(first_artist("  Artysta\tX "), "Artysta X")
        self.assertEqual(first_artist(""), "Nieznany artysta")
        self.assertEqual(first_artist(None), "Nieznany artysta")
        self.assertEqual(first_artist("", "en"), "Unknown artist")
        self.assertEqual(first_artist("Nieznany artysta", "en"), "Unknown artist")
        self.assertEqual(first_artist("Nieznany artysta", "pl"), "Nieznany artysta")

    def test_explicit_primary_artist_wins_over_comma_split(self):
        track = Rating(
            **{
                **make_track().__dict__,
                "artists": "Tyler, The Creator",
                "primary_artist": "Tyler, The Creator",
                "name": "See You Again",
            }
        )
        self.assertEqual(
            first_artist(track.artists, "en", track.primary_artist),
            "Tyler, The Creator",
        )
        self.assertEqual(
            format_ranking_label(track, "en"),
            "Tyler, The Creator - See You Again",
        )
        self.assertEqual(
            format_ranking_label(track, "pl"),
            "Tyler, The Creator - See You Again",
        )
        fallback = Rating(
            **{
                **make_track().__dict__,
                "artists": "Tyler, The Creator",
                "primary_artist": "",
                "name": "See You Again",
            }
        )
        self.assertEqual(
            format_ranking_label(fallback, "en"),
            "Tyler - See You Again",
        )

    def test_sanitize_title_removes_matching_segments(self):
        cases = {
            "Piosenka (Radio Edit)": "Piosenka",
            "Piosenka (feat. Ktoś)": "Piosenka",
            "Piosenka - Remix": "Piosenka",
            "Piosenka – 2011 Remaster": "Piosenka",
            "Piosenka — wersja Version": "Piosenka",
            "Piosenka - Radio Mix": "Piosenka",
            "Piosenka (Radio Edit) - Live": "Piosenka - Live",
            "Piosenka - Remix (Live)": "Piosenka",
            "Piosenka - (Remastered)": "Piosenka",
        }
        for raw, expected in cases.items():
            with self.subTest(raw=raw):
                self.assertEqual(sanitize_title(raw), expected)

    def test_sanitize_title_keeps_unmatched_or_entire_title(self):
        for raw in (
            "Piosenka (Live)",
            "Piosenka - Live",
            "Piosenka - Wersja koncertowa",
            "Piosenka (Feathers)",
            "Piosenka - Credit",
            "Piosenka - Conversion",
        ):
            with self.subTest(raw=raw):
                self.assertEqual(sanitize_title(raw), raw)
        self.assertEqual(sanitize_title("(Remix)"), "(Remix)")
        self.assertEqual(sanitize_title(""), "")

    def test_elo_format_is_integer(self):
        self.assertEqual(format_elo(1500), "1500")
        self.assertEqual(format_elo(1520.0), "1520")
        self.assertEqual(format_elo(1480.04), "1480")
        self.assertEqual(format_elo(1480.6), "1481")
        self.assertEqual(format_elo(-0.4), "0")
        self.assertEqual(format_elo(-12.6), "-13")

    def test_ranking_elo_includes_full_record(self):
        self.assertEqual(
            format_ranking_elo(make_track(1520.0, games=1)),
            "1520 (1 - 0|1|0)",
        )
        self.assertEqual(
            format_ranking_elo(make_track(1500.0, games=0)),
            "1500 (0 - 0|0|0)",
        )
        with_draws = Rating(
            **{
                **make_track(1520.0, games=10, wins=4).__dict__,
                "losses": 3,
            }
        )
        self.assertEqual(ranking_draws(with_draws), 3)
        self.assertEqual(format_ranking_stats(with_draws), "(10 - 4|3|3)")

    def test_ranking_elo_and_game_count_are_formatted_separately(self):
        self.assertEqual(
            format_ranking_elo_parts(make_track(1520.0, games=1)),
            ("1520", "(1)"),
        )

    def test_ranking_row_renders_colored_stats_segments(self):
        track = make_track(1520.0, games=10, wins=4, rating_key="A")
        track = Rating(**{**track.__dict__, "losses": 3})
        canvas = Mock()
        canvas.yview.return_value = (0.0, 1.0)
        canvas.winfo_height.return_value = 400
        font = Mock()
        font.measure.side_effect = lambda text: len(text) * 8
        repo = SimpleNamespace(
            get_ranked_tracks=Mock(return_value=[track]),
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
        view.session = SimpleNamespace(
            repo=repo,
            playlist_id="PL",
            left=None,
            right=None,
            elo_config=SimpleNamespace(initial_rating=1500.0),
        )

        SortView._render_ranking(view)

        texts = {}
        for call in canvas.create_text.call_args_list:
            tags = call.kwargs.get("tags") or ()
            if "ranking_stats" not in tags:
                continue
            role = next(
                (tag for tag in tags if tag.startswith("ranking_") and tag != "ranking_stats"),
                None,
            )
            texts.setdefault(role, []).append(
                (call.kwargs["text"], call.kwargs["fill"])
            )
        self.assertEqual(texts["ranking_games"], [("10", TEXT)])
        self.assertEqual(texts["ranking_wins"], [("4", STATS_WIN_COLOR)])
        self.assertEqual(texts["ranking_losses"], [("3", STATS_LOSS_COLOR)])
        self.assertEqual(texts["ranking_draws"], [("3", STATS_DRAW_COLOR)])
        self.assertEqual(
            [text for text, _ in texts["ranking_stats_sep"]],
            ["(", " - ", "|", "|", ")"],
        )
        self.assertEqual(
            view._ranking_copy_rows[0]["stats"], "(10 - 4|3|3)"
        )

    def test_elo_colors_default_neutral_and_highlights(self):
        default = make_track(1500.0, games=0)
        changed = make_track(1520.0, games=1, wins=1)
        self.assertEqual(ranking_elo_color(default, 1500.0), WARN)
        self.assertEqual(ranking_elo_color(changed, 1500.0), TEXT)
        # A track with games that returned to 1500 is no longer default.
        self.assertEqual(ranking_elo_color(make_track(1500.0, games=3), 1500.0), TEXT)
        # Kolory z ostatniego porownania maja pierwszenstwo i znikaja po zmianie slownika.
        self.assertEqual(
            ranking_elo_color(default, 1500.0, ACCENT),
            ACCENT,
        )
        self.assertEqual(
            ranking_elo_color(changed, 1500.0, LOSS),
            LOSS,
        )
        # A different initial rating is also treated as default.
        self.assertEqual(ranking_elo_color(make_track(1600.0, games=0), 1600.0), WARN)
        self.assertEqual(ranking_elo_color(make_track(1500.0, games=0), 1600.0), TEXT)

    def test_long_ranking_label_fits_one_line_with_ellipsis(self):
        def measure(text):
            return len(text) * 10

        text = "Bardzo długi artysta - Bardzo długi tytuł utworu"
        fitted = fit_title_lines(text, 100, measure, max_lines=1, ellipsis="…")
        self.assertNotIn("\n", fitted)
        self.assertLessEqual(measure(fitted), 100)
        self.assertTrue(fitted.endswith("…"))
        self.assertTrue(fitted.startswith("Bardzo"))

    def test_ranking_position_is_right_aligned_for_four_digits(self):
        self.assertEqual(format_ranking_position(9), "   9")
        self.assertEqual(format_ranking_position(10), "  10")
        self.assertEqual(format_ranking_position(999), " 999")
        self.assertEqual(format_ranking_position(1234), "1234")
        # Values wider than 4 digits are not truncated.
        self.assertEqual(format_ranking_position(12345), "12345")

    def test_ranking_position_change_returns_signed_number_and_colors(self):
        self.assertEqual(ranking_position_change(1, 4), ("+3", ACCENT))
        self.assertEqual(ranking_position_change(6, 2), ("-4", LOSS))
        self.assertEqual(
            ranking_position_change(2, 2), (POSITION_CHANGE_SAME, MUTED)
        )
        self.assertEqual(
            ranking_position_change(2, None), (POSITION_CHANGE_SAME, MUTED)
        )
        # Wielocyfrowe zmiany (takze 4 cyfry) mieszcza sie w stalej kolumnie.
        self.assertEqual(ranking_position_change(1, 13), ("+12", ACCENT))
        self.assertEqual(ranking_position_change(21, 9), ("-12", LOSS))
        self.assertEqual(ranking_position_change(1, 1235), ("+1234", ACCENT))


class RankingStartPositionsTest(unittest.TestCase):
    def setUp(self):
        self.repo = Repository(":memory:")
        self.addCleanup(self.repo.close)
        self.playlist = "PL"
        self.items = []

    def sync(self, keys):
        self.items = [make_item(i, key) for i, key in enumerate(keys)]
        return self.repo.sync_playlist(self.playlist, "Testy", self.items)

    def vote(self, left_key, right_key, winner_key):
        left = self.repo.get_track_rating(self.playlist, left_key)
        right = self.repo.get_track_rating(self.playlist, right_key)
        update = update_ratings(
            left.rating,
            left.games,
            right.rating,
            right.games,
            winner_is_a=(winner_key == left_key),
            config=EloConfig(),
        )
        self.repo.record_vote(
            self.playlist,
            left_key,
            right_key,
            winner_key,
            left.rating,
            right.rating,
            update,
        )

    def test_presorted_start_positions_are_captured_and_stable_after_votes(self):
        self.repo.sync_playlist(
            self.playlist,
            "Testy",
            [
                make_item(0, "A"),
                make_item(1, "B"),
                make_item(2, "A", occurrence=2, is_duplicate=True),
                make_item(3, "C"),
                make_item(4, "D"),
            ],
        )
        self.repo.initialize_playlist_ratings(self.playlist, presorted=True)
        self.assertEqual(
            self.repo.get_ranking_start_positions(self.playlist),
            {"A": 1, "B": 2, "C": 3, "D": 4},
        )
        self.assertEqual(
            [t.track_key for t in self.repo.get_ranked_tracks(self.playlist)],
            ["A", "B", "C", "D"],
        )

        self.vote("A", "B", "B")
        self.assertEqual(
            [t.track_key for t in self.repo.get_ranked_tracks(self.playlist)],
            ["B", "C", "D", "A"],
        )
        self.assertEqual(
            self.repo.get_ranking_start_positions(self.playlist),
            {"A": 1, "B": 2, "C": 3, "D": 4},
        )

    def test_sync_after_publish_does_not_move_baseline_and_appends_new_tracks(self):
        self.sync(["A", "B", "C", "D"])
        self.repo.initialize_playlist_ratings(self.playlist, presorted=True)

        # Publikacja zamienia kolejnosc na Spotify i sync ja zapisuje.
        self.sync(["D", "C", "B", "A"])
        self.assertEqual(
            self.repo.get_ranking_start_positions(self.playlist),
            {"A": 1, "B": 2, "C": 3, "D": 4},
        )

        # A new track is appended to the end of the starting order.
        self.sync(["D", "E", "C", "B", "A"])
        self.assertEqual(
            self.repo.get_ranking_start_positions(self.playlist),
            {"A": 1, "B": 2, "C": 3, "D": 4, "E": 5},
        )

        # Removing B does not artificially shift the others.
        session_keys = ["E", "D", "C", "A"]
        self.sync(session_keys)
        self.assertEqual(
            self.repo.get_ranking_start_positions(self.playlist),
            {"A": 1, "C": 2, "D": 3, "E": 4},
        )

    def test_reset_in_presorted_mode_refreshes_start_positions(self):
        self.sync(["A", "B", "C", "D"])
        self.repo.initialize_playlist_ratings(self.playlist, presorted=True)
        self.sync(["D", "C", "B", "A"])
        self.vote("D", "C", "C")

        self.repo.reset_ratings(self.playlist)
        self.assertEqual(
            self.repo.get_ranking_start_positions(self.playlist),
            {"D": 1, "C": 2, "B": 3, "A": 4},
        )

    def test_existing_presorted_playlist_without_snapshot_uses_and_persists_order(self):
        self.sync(["A", "B", "C"])
        self.repo.initialize_playlist_ratings(self.playlist, presorted=True)
        self.repo.conn.execute(
            "DELETE FROM settings WHERE key = ?",
            ("presorted_start_order:" + self.playlist,),
        )
        self.repo.conn.commit()

        # No saved snapshot (older database) -> current playlist order;
        # the first read persists it, so publication does not change it.
        self.assertEqual(
            self.repo.get_ranking_start_positions(self.playlist),
            {"A": 1, "B": 2, "C": 3},
        )
        self.sync(["C", "A", "B"])
        self.assertEqual(
            self.repo.get_ranking_start_positions(self.playlist),
            {"A": 1, "B": 2, "C": 3},
        )


if __name__ == "__main__":
    unittest.main()
