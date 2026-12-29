import tests  # noqa: F401
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from elo import EloConfig
from repository import Repository
from ui.app_controller import AppController
from ui.playlist_chooser import PlaylistChooser
from ui.shortcuts import (
    PLAY_FROM_MINUTE_MS,
    PLAY_FROM_START_MS,
    SEARCH_NEXT_DISPLAY,
    SEARCH_NEXT_SEQUENCE,
    SEARCH_PREVIOUS_DISPLAY,
    SEARCH_PREVIOUS_SEQUENCE,
    SORT_SHORTCUTS,
    shortcut_display,
)
from ui.sort_view import SortView
from ui.tooltip import (
    HELP_ACTIVE_FG,
    HELP_NORMAL_FG,
    TOOLTIPS_SETTING_KEY,
    TooltipManager,
    get_saved_tooltips_enabled,
    make_help_button,
    save_tooltips_enabled,
    widget_is_active,
)
from ui.translations import SUPPORTED_LANGUAGES, tr


class _FakeWidget:
    def __init__(self, *args, **kwargs):
        self.args = args
        self.parent = args[0] if args else None
        self.options = dict(kwargs)
        self.state = kwargs.get("state", "normal")
        self.bindings = {}
        self.pack_calls = []

    def cget(self, key):
        if key == "state":
            return self.state
        return self.options.get(key)

    def configure(self, **kwargs):
        if "state" in kwargs:
            self.state = kwargs["state"]
        self.options.update(kwargs)

    def bind(self, sequence, callback, add=None):
        self.bindings.setdefault(sequence, []).append(callback)

    def fire(self, sequence, event=None):
        result = None
        for callback in self.bindings.get(sequence, []):
            result = callback(event)
        return result

    def pack(self, **kwargs):
        self.pack_calls.append(kwargs)

    def set_state(self, state):
        self.state = state
        self.options["state"] = state

    def set_text(self, text, copy_text=None):
        self.text = text
        self.copy_text = copy_text

    def set(self, value):
        self.value = value


class _TtkLikeWidget(_FakeWidget):
    def __init__(self, *args, disabled=False, **kwargs):
        super().__init__(*args, **kwargs)
        self.disabled = bool(disabled)

    def instate(self, states):
        return self.disabled and "disabled" in states


class _FakeVar:
    def __init__(self, master=None, value=""):
        self.value = value
        self.traces = []

    def get(self):
        return self.value

    def set(self, value):
        self.value = value

    def trace_add(self, *args):
        self.traces.append(args)


class _FakeBubble:
    def __init__(self):
        self.visible = False
        self.text = None
        self.anchor = None
        self.shows = []
        self.updates = []
        self.hide_count = 0
        self.destroyed = False
        self.on_click = None

    def show(self, text, anchor=None):
        self.visible = True
        self.text = text
        self.anchor = anchor
        self.shows.append((text, anchor))

    def update_text(self, text):
        self.text = text
        self.updates.append(text)

    def hide(self):
        self.visible = False
        self.hide_count += 1

    def destroy(self):
        self.destroyed = True
        self.visible = False


class _FakeAfterRoot:
    def __init__(self):
        self.jobs = {}
        self.counter = 0
        self.cancelled = []

    def after(self, delay, callback):
        self.counter += 1
        job = f"job{self.counter}"
        self.jobs[job] = (delay, callback)
        return job

    def after_cancel(self, job):
        self.cancelled.append(job)
        self.jobs.pop(job, None)

    def run_pending(self):
        pending = list(self.jobs.values())
        self.jobs.clear()
        for _delay, callback in pending:
            callback()


def _make_manager(*, enabled=True, root=None, delay=0):
    bubble = _FakeBubble()
    manager = TooltipManager(
        root, enabled=enabled, hover_delay_ms=delay, bubble=bubble
    )
    return manager, bubble


class TooltipSettingsTests(unittest.TestCase):
    def setUp(self):
        self.repo = Repository(":memory:")
        self.addCleanup(self.repo.close)

    def test_default_enabled_and_false_values(self):
        self.assertTrue(get_saved_tooltips_enabled(self.repo))
        for value in ("0", "false", "FALSE", "off", "no", " 0 "):
            with self.subTest(value=value):
                self.repo.set_setting(TOOLTIPS_SETTING_KEY, value)
                self.assertFalse(get_saved_tooltips_enabled(self.repo))
        for value in ("1", "true", "on", "yes"):
            with self.subTest(value=value):
                self.repo.set_setting(TOOLTIPS_SETTING_KEY, value)
                self.assertTrue(get_saved_tooltips_enabled(self.repo))

    def test_save_round_trips_flag(self):
        save_tooltips_enabled(self.repo, False)
        self.assertEqual(
            self.repo.get_setting(TOOLTIPS_SETTING_KEY, "1"), "0"
        )
        self.assertFalse(get_saved_tooltips_enabled(self.repo))
        save_tooltips_enabled(self.repo, True)
        self.assertEqual(
            self.repo.get_setting(TOOLTIPS_SETTING_KEY, "0"), "1"
        )
        self.assertTrue(get_saved_tooltips_enabled(self.repo))


class _FakeRoot:
    def title(self, *_args):
        pass

    def configure(self, **_kwargs):
        pass

    def winfo_screenwidth(self):
        return 1920

    def winfo_screenheight(self):
        return 1080

    def geometry(self, *_args):
        pass

    def minsize(self, *_args):
        pass

    def protocol(self, *_args):
        pass


class TooltipControllerTests(unittest.TestCase):
    def _controller(self, repo):
        return AppController(
            root=_FakeRoot(),
            repo=repo,
            service=Mock(),
            elo_config=EloConfig(),
            cover_cache=Mock(),
        )

    def test_toggle_is_shared_between_views_and_persists(self):
        repo = Repository(":memory:")
        self.addCleanup(repo.close)
        controller = self._controller(repo)
        self.assertTrue(controller.tooltips_enabled)

        controller._chooser = Mock()
        controller._sort_app = Mock()
        AppController._set_tooltips_enabled(controller, False)

        self.assertFalse(controller.tooltips_enabled)
        self.assertEqual(repo.get_setting(TOOLTIPS_SETTING_KEY, "1"), "0")
        controller._chooser.set_tooltips_enabled.assert_called_once_with(False)
        controller._sort_app.set_tooltips_enabled.assert_called_once_with(False)

        AppController._set_tooltips_enabled(controller, False)
        controller._chooser.set_tooltips_enabled.assert_called_once_with(False)
        controller._sort_app.set_tooltips_enabled.assert_called_once_with(False)

        reloaded = self._controller(repo)
        self.assertFalse(reloaded.tooltips_enabled)

    def test_toggle_updates_both_open_views_to_enabled(self):
        repo = Repository(":memory:")
        self.addCleanup(repo.close)
        save_tooltips_enabled(repo, False)
        controller = self._controller(repo)
        self.assertFalse(controller.tooltips_enabled)
        controller._chooser = Mock()
        controller._sort_app = Mock()

        AppController._set_tooltips_enabled(controller, True)

        self.assertTrue(controller.tooltips_enabled)
        self.assertTrue(get_saved_tooltips_enabled(repo))
        controller._chooser.set_tooltips_enabled.assert_called_once_with(True)
        controller._sort_app.set_tooltips_enabled.assert_called_once_with(True)


class WidgetActiveTests(unittest.TestCase):
    def test_plain_tk_widget_state(self):
        widget = _FakeWidget(state="normal")
        self.assertTrue(widget_is_active(widget))
        widget.set_state("disabled")
        self.assertFalse(widget_is_active(widget))

    def test_ttk_instate_wins(self):
        self.assertFalse(widget_is_active(_TtkLikeWidget(disabled=True)))
        self.assertTrue(widget_is_active(_TtkLikeWidget(disabled=False)))

    def test_widgets_without_state_are_active(self):
        class _Bare:
            pass

        class _Broken:
            def cget(self, _key):
                raise RuntimeError("no state")

        self.assertTrue(widget_is_active(_Bare()))
        self.assertTrue(widget_is_active(_Broken()))


class HoverTooltipTests(unittest.TestCase):
    def test_hover_shows_text_anchored_to_widget_and_hides_on_leave(self):
        manager, bubble = _make_manager()
        widget = _FakeWidget()
        manager.register_hover(widget, lambda: "Choose (←)")

        widget.fire("<Enter>")
        self.assertTrue(bubble.visible)
        self.assertEqual(bubble.text, "Choose (←)")
        self.assertIs(bubble.anchor, widget)

        widget.fire("<Leave>")
        self.assertFalse(bubble.visible)
        self.assertEqual(bubble.hide_count, 1)

    def test_inactive_widget_never_shows_hover(self):
        manager, bubble = _make_manager()
        widget = _FakeWidget(state="disabled")
        manager.register_hover(widget, lambda: "Choose (←)")

        widget.fire("<Enter>")
        self.assertFalse(bubble.visible)
        self.assertEqual(bubble.shows, [])

        widget.set_state("normal")
        widget.fire("<Enter>")
        self.assertTrue(bubble.visible)

    def test_visible_hover_hides_when_widget_becomes_inactive(self):
        manager, bubble = _make_manager()
        widget = _FakeWidget()
        manager.register_hover(widget, lambda: "Update on Spotify")

        widget.fire("<Enter>")
        self.assertTrue(bubble.visible)
        widget.set_state("disabled")
        manager.refresh()
        self.assertFalse(bubble.visible)
        self.assertEqual(manager._hover_widget, None)
        self.assertEqual(manager._mode, None)

    def test_refresh_keeps_visible_hover_for_active_widget(self):
        manager, bubble = _make_manager()
        widget = _FakeWidget()
        manager.register_hover(widget, lambda: "Update on Spotify")
        widget.fire("<Enter>")

        manager.refresh()
        self.assertTrue(bubble.visible)
        self.assertEqual(bubble.hide_count, 0)

    def test_click_hides_hover_before_action(self):
        manager, bubble = _make_manager()
        widget = _FakeWidget()
        manager.register_hover(widget, lambda: "Choose")
        widget.fire("<Enter>")
        widget.fire("<ButtonPress>")
        self.assertFalse(bubble.visible)

    def test_toggle_off_blocks_hover_and_hides_visible_hover(self):
        manager, bubble = _make_manager()
        widget = _FakeWidget()
        manager.register_hover(widget, lambda: "Choose (←)")

        widget.fire("<Enter>")
        self.assertTrue(bubble.visible)
        manager.set_enabled(False)
        self.assertFalse(bubble.visible)
        self.assertEqual(manager._mode, None)

        widget.fire("<Enter>")
        self.assertFalse(bubble.visible)
        manager.set_enabled(True)
        widget.fire("<Enter>")
        self.assertTrue(bubble.visible)

    def test_can_show_blocks_hover_and_refresh_hides_it(self):
        manager, bubble = _make_manager()
        focused = {"value": False}
        manager.register_hover(
            _FakeWidget(),
            lambda: "Search tooltip",
        )
        widget = _FakeWidget()
        manager.register_hover(
            widget,
            lambda: "Search tooltip",
            can_show=lambda: not focused["value"],
        )
        widget.fire("<Enter>")
        self.assertTrue(bubble.visible)
        focused["value"] = True
        manager.refresh()
        self.assertFalse(bubble.visible)
        widget.fire("<Enter>")
        self.assertFalse(bubble.visible)

    def test_language_refresh_hides_hover_and_uses_new_language(self):
        language = {"value": "pl"}
        manager, bubble = _make_manager()
        widget = _FakeWidget()
        manager.register_hover(
            widget,
            lambda: tr("tooltips.toggle", language["value"]),
        )
        widget.fire("<Enter>")
        self.assertEqual(bubble.text, "Podpowiedzi")
        language["value"] = "en"
        manager.refresh_language()
        self.assertFalse(bubble.visible)
        widget.fire("<Enter>")
        self.assertEqual(bubble.text, "Tooltips")

    def test_hover_suppressed_while_help_bubble_is_pinned(self):
        manager, bubble = _make_manager()
        help_widget = _FakeWidget()
        manager.attach_help(help_widget, lambda: "Help")
        hover_widget = _FakeWidget()
        manager.register_hover(hover_widget, lambda: "Hover")

        help_widget.fire("<Button-1>")
        self.assertEqual(manager._mode, "pinned")
        hover_widget.fire("<Enter>")
        self.assertEqual(bubble.text, "Help")
        self.assertEqual(len(bubble.shows), 1)

        manager.handle_escape()
        hover_widget.fire("<Enter>")
        self.assertEqual(bubble.text, "Hover")
        self.assertTrue(bubble.visible)

    def test_delayed_hover_is_cancelled_by_leave_or_disable(self):
        root = _FakeAfterRoot()
        manager, bubble = _make_manager(root=root, delay=300)
        widget = _FakeWidget()
        manager.register_hover(widget, lambda: "Choose")

        widget.fire("<Enter>")
        self.assertEqual(len(root.jobs), 1)
        self.assertEqual(bubble.shows, [])
        widget.fire("<Leave>")
        self.assertEqual(root.jobs, {})
        root.run_pending()
        self.assertEqual(bubble.shows, [])

        widget.fire("<Enter>")
        widget.set_state("disabled")
        manager.refresh()
        self.assertEqual(root.jobs, {})
        root.run_pending()
        self.assertEqual(bubble.shows, [])

        widget.set_state("normal")
        widget.fire("<Enter>")
        root.run_pending()
        self.assertEqual(bubble.shows, [("Choose", widget)])


class PinnedHelpTests(unittest.TestCase):
    def test_help_click_pins_and_second_click_closes(self):
        manager, bubble = _make_manager()
        help_widget = _FakeWidget()
        manager.attach_help(help_widget, lambda: "Auto-pause help")

        result = help_widget.fire("<Button-1>")
        self.assertEqual(result, "break")
        self.assertTrue(bubble.visible)
        self.assertEqual(bubble.text, "Auto-pause help")
        self.assertEqual(manager._pinned_widget, help_widget)
        self.assertEqual(help_widget.cget("fg"), HELP_ACTIVE_FG)

        result = help_widget.fire("<Button-1>")
        self.assertEqual(result, "break")
        self.assertFalse(bubble.visible)
        self.assertIsNone(manager._pinned_widget)
        self.assertEqual(help_widget.cget("fg"), HELP_NORMAL_FG)

    def test_only_one_help_bubble_is_open_at_a_time(self):
        manager, bubble = _make_manager()
        first = _FakeWidget()
        second = _FakeWidget()
        manager.attach_help(first, lambda: "First help")
        manager.attach_help(second, lambda: "Second help")

        first.fire("<Button-1>")
        second.fire("<Button-1>")

        self.assertEqual(bubble.text, "Second help")
        self.assertEqual(manager._pinned_widget, second)
        self.assertEqual(first.cget("fg"), HELP_NORMAL_FG)
        self.assertEqual(second.cget("fg"), HELP_ACTIVE_FG)
        self.assertEqual(len(bubble.shows), 2)

    def test_outside_click_closes_help_but_click_on_help_keeps_it(self):
        manager, bubble = _make_manager()
        help_widget = _FakeWidget()
        other = _FakeWidget()
        manager.attach_help(help_widget, lambda: "Help")
        help_widget.fire("<Button-1>")

        manager.handle_root_click(SimpleNamespace(widget=help_widget))
        self.assertTrue(bubble.visible)

        manager.handle_root_click(SimpleNamespace(widget=other))
        self.assertFalse(bubble.visible)
        self.assertIsNone(manager._pinned_widget)
        self.assertEqual(help_widget.cget("fg"), HELP_NORMAL_FG)

    def test_escape_closes_help_and_visible_hover(self):
        manager, bubble = _make_manager()
        help_widget = _FakeWidget()
        manager.attach_help(help_widget, lambda: "Help")
        help_widget.fire("<Button-1>")
        manager.handle_escape()
        self.assertFalse(bubble.visible)
        self.assertIsNone(manager._pinned_widget)

        hover_widget = _FakeWidget()
        manager.register_hover(hover_widget, lambda: "Hover")
        hover_widget.fire("<Enter>")
        self.assertTrue(bubble.visible)
        manager.handle_escape()
        self.assertFalse(bubble.visible)

    def test_pinned_help_works_while_hover_tooltips_are_disabled(self):
        manager, bubble = _make_manager(enabled=False)
        help_widget = _FakeWidget()
        manager.attach_help(help_widget, lambda: "Help text")

        help_widget.fire("<Button-1>")
        self.assertTrue(bubble.visible)
        self.assertEqual(bubble.text, "Help text")
        self.assertEqual(manager._mode, "pinned")

    def test_language_refresh_updates_open_help_text(self):
        language = {"value": "pl"}
        manager, bubble = _make_manager()
        help_widget = _FakeWidget()
        manager.attach_help(
            help_widget,
            lambda: tr("sort.auto_pause_help", language["value"]),
        )
        help_widget.fire("<Button-1>")
        self.assertEqual(
            bubble.text, tr("sort.auto_pause_help", "pl")
        )

        language["value"] = "en"
        manager.refresh_language()
        self.assertEqual(
            bubble.text, tr("sort.auto_pause_help", "en")
        )
        self.assertEqual(bubble.updates[-1], bubble.text)
        self.assertTrue(bubble.visible)
        self.assertEqual(manager._pinned_widget, help_widget)

    def test_empty_help_provider_closes_open_bubble_on_refresh(self):
        text = {"value": "Help"}
        manager, bubble = _make_manager()
        help_widget = _FakeWidget()
        manager.attach_help(help_widget, lambda: text["value"])
        help_widget.fire("<Button-1>")
        text["value"] = ""
        manager.refresh_language()
        self.assertFalse(bubble.visible)
        self.assertIsNone(manager._pinned_widget)

    def test_destroy_destroys_bubble(self):
        manager, bubble = _make_manager()
        help_widget = _FakeWidget()
        manager.attach_help(help_widget, lambda: "Help")
        help_widget.fire("<Button-1>")
        manager.destroy()
        self.assertTrue(bubble.destroyed)
        self.assertIsNone(manager._bubble)


class ShortcutRegistryTests(unittest.TestCase):
    EXPECTED_DISPLAYS = {
        "vote_left": "←",
        "vote_right": "→",
        "draw": "↓",
        "pause": "↑",
        "undo": "Ctrl+Z",
        "play_start_left": "Shift+←",
        "play_start_right": "Shift+→",
        "play_minute_left": "Ctrl+←",
        "play_minute_right": "Ctrl+→",
        "play_quarter_left": "Alt+←",
        "play_quarter_right": "Alt+→",
    }
    EXPECTED_TIP_KEYS = {
        "vote_left": "sort.tip_vote",
        "vote_right": "sort.tip_vote",
        "draw": "sort.tip_draw",
        "pause": "sort.tip_pause",
        "undo": "sort.tip_undo",
        "play_start_left": "sort.tip_play_start",
        "play_start_right": "sort.tip_play_start",
        "play_minute_left": "sort.tip_play_minute",
        "play_minute_right": "sort.tip_play_minute",
        "play_quarter_left": "sort.tip_play_quarter",
        "play_quarter_right": "sort.tip_play_quarter",
    }

    def test_registry_matches_expected_displays_and_actions(self):
        self.assertEqual(len(SORT_SHORTCUTS), 11)
        self.assertEqual(
            {shortcut.name for shortcut in SORT_SHORTCUTS},
            set(self.EXPECTED_DISPLAYS),
        )
        for shortcut in SORT_SHORTCUTS:
            with self.subTest(shortcut=shortcut.name):
                self.assertEqual(
                    shortcut.display, self.EXPECTED_DISPLAYS[shortcut.name]
                )
                self.assertEqual(
                    shortcut_display(shortcut.name), shortcut.display
                )

        by_name = {shortcut.name: shortcut for shortcut in SORT_SHORTCUTS}
        self.assertEqual(
            (by_name["vote_left"].action, by_name["vote_left"].argument),
            ("vote", "left"),
        )
        self.assertEqual(
            (by_name["draw"].action, by_name["draw"].argument),
            ("vote", "draw"),
        )
        self.assertEqual(by_name["pause"].action, "pause")
        self.assertEqual(
            (
                by_name["play_start_right"].action,
                by_name["play_start_right"].argument,
            ),
            ("play", ("right", PLAY_FROM_START_MS)),
        )
        self.assertEqual(
            (
                by_name["play_minute_left"].action,
                by_name["play_minute_left"].argument,
            ),
            ("play", ("left", PLAY_FROM_MINUTE_MS)),
        )
        self.assertEqual(
            (
                by_name["play_quarter_right"].action,
                by_name["play_quarter_right"].argument,
            ),
            ("play_quarter", ("right",)),
        )

    def test_every_shortcut_has_tooltip_with_matching_shortcut_text(self):
        by_name = {shortcut.name: shortcut for shortcut in SORT_SHORTCUTS}
        for name, key in self.EXPECTED_TIP_KEYS.items():
            shortcut = by_name[name]
            for language in SUPPORTED_LANGUAGES:
                with self.subTest(name=name, language=language):
                    text = tr(
                        key,
                        language,
                        shortcut=shortcut.display,
                        percent=27,
                    )
                    self.assertIn(shortcut.display, text)
                    template = tr(key, language)
                    if name.startswith("play_quarter_"):
                        self.assertIn("{percent}%", template)
                        self.assertIn("27%", text)
                    self.assertIn("{shortcut}", template)

    def test_search_shortcut_constants(self):
        self.assertEqual(SEARCH_NEXT_DISPLAY, "Enter")
        self.assertEqual(SEARCH_PREVIOUS_DISPLAY, "Shift+Enter")
        self.assertEqual(SEARCH_NEXT_SEQUENCE, "<Return>")
        self.assertEqual(SEARCH_PREVIOUS_SEQUENCE, "<Shift-Return>")


class _FakeToplevel:
    def __init__(self):
        self.focused = None
        self.bindings = {}
        self.focus_set_calls = 0

    def focus_get(self):
        return self.focused

    def focus_set(self):
        self.focus_set_calls += 1

    def bind(self, sequence, callback, add=None):
        self.bindings.setdefault(sequence, []).append(callback)

    def fire(self, sequence, event=None):
        result = None
        for callback in self.bindings.get(sequence, []):
            result = callback(event)
        return result


def _make_chooser_fragment(language="pl", real_help=False):
    chooser = object.__new__(PlaylistChooser)
    chooser.language = language
    chooser._search_placeholder_active = True
    chooser._search_query = None
    chooser._search_match_id = None
    chooser._search_no_results = False
    chooser._root_click_bound = False
    chooser._root_escape_bound = False
    chooser._toplevel = _FakeToplevel()
    chooser._tooltips_enabled = True
    chooser._on_tooltips_enabled_change = None
    chooser._on_language_change = None
    chooser.presorted_var = _FakeVar(value=False)
    chooser.group_duplicates_var = _FakeVar(value=True)
    chooser.remove_missing_var = _FakeVar(value=False)
    chooser._on_presorted_change = Mock()
    chooser._on_group_duplicates_change = Mock()
    chooser._on_remove_missing_change = Mock()
    bubble = _FakeBubble()
    chooser._tooltips = TooltipManager(
        None, enabled=True, hover_delay_ms=0, bubble=bubble
    )
    return chooser, bubble


class ChooserTooltipLayoutTests(unittest.TestCase):
    def _build_fragment(self, language="pl", real_help=False):
        chooser, bubble = _make_chooser_fragment(language)
        created = []

        def make_frame(*args, **kwargs):
            widget = _FakeWidget(*args, **kwargs)
            created.append(widget)
            return widget

        def make_help(parent, manager, provider, **kwargs):
            widget = _FakeWidget(parent, **kwargs)
            widget.provider = provider
            widget.manager = manager
            return widget

        patches = [
            patch("ui.playlist_chooser.tk.Frame", side_effect=make_frame),
            patch("ui.playlist_chooser.tk.Checkbutton", _FakeWidget),
            patch("ui.playlist_chooser.tk.StringVar", _FakeVar),
            patch("ui.playlist_chooser.tk.Entry", _FakeWidget),
        ]
        if real_help:
            patches.extend(
                [
                    patch("ui.playlist_chooser.make_help_button", make_help_button),
                    patch("ui.tooltip.tk.Label", _FakeWidget),
                ]
            )
        else:
            patches.append(
                patch(
                    "ui.playlist_chooser.make_help_button",
                    side_effect=make_help,
                )
            )
        parent = _FakeWidget()
        with patches[0], patches[1], patches[2], patches[3]:
            if real_help:
                with patches[4], patches[5]:
                    PlaylistChooser._build_options_row(chooser, parent)
            else:
                with patches[4]:
                    PlaylistChooser._build_options_row(chooser, parent)
        return chooser, bubble, parent, created

    def test_options_and_search_share_one_horizontal_row(self):
        chooser, _bubble, parent, _created = self._build_fragment("pl")

        self.assertEqual(
            chooser.search_entry.pack_calls,
            [{"side": "right", "anchor": "e", "padx": (16, 0)}],
        )
        options = (
            ("presorted", "chooser.presorted", "chooser.presorted_help"),
            (
                "group_duplicates",
                "chooser.group_duplicates",
                "chooser.group_duplicates_help",
            ),
            (
                "remove_missing",
                "chooser.remove_missing",
                "chooser.remove_missing_help",
            ),
        )
        for prefix, label_key, help_key in options:
            with self.subTest(option=prefix):
                checkbox = getattr(chooser, f"{prefix}_checkbox")
                help_button = getattr(chooser, f"{prefix}_help")
                group = checkbox.parent
                self.assertIs(group.parent, parent)
                self.assertEqual(group.pack_calls[0]["side"], "left")
                self.assertIs(help_button.parent, group)
                self.assertIs(checkbox.parent, group)
                self.assertEqual(checkbox.options["text"], tr(label_key, "pl"))
                self.assertEqual(help_button.provider(), tr(help_key, "pl"))
                self.assertIs(help_button.manager, chooser._tooltips)

    def test_options_are_horizontal_in_english_too(self):
        chooser, _bubble, parent, _created = self._build_fragment("en")
        for prefix in ("presorted", "group_duplicates", "remove_missing"):
            checkbox = getattr(chooser, f"{prefix}_checkbox")
            help_button = getattr(chooser, f"{prefix}_help")
            self.assertIs(checkbox.parent.parent, parent)
            self.assertEqual(checkbox.parent.pack_calls[0]["side"], "left")
            self.assertNotIn("?", checkbox.options["text"])
            self.assertIs(help_button.parent, checkbox.parent)

    def test_help_click_opens_bubble_without_toggling_checkbox(self):
        chooser, bubble, _parent, _created = self._build_fragment(
            "pl", real_help=True
        )
        self.assertFalse(chooser.presorted_var.get())
        result = chooser.presorted_help.fire("<Button-1>")
        self.assertEqual(result, "break")
        self.assertTrue(bubble.visible)
        self.assertEqual(
            bubble.text, tr("chooser.presorted_help", "pl")
        )
        self.assertFalse(chooser.presorted_var.get())
        chooser._on_presorted_change.assert_not_called()
        self.assertEqual(chooser.presorted_help.options.get("text"), "?")

        chooser.presorted_help.fire("<Button-1>")
        self.assertFalse(bubble.visible)

    def test_other_option_help_buttons_open_their_own_texts(self):
        chooser, bubble, _parent, _created = self._build_fragment(
            "en", real_help=True
        )
        for attribute, help_key in (
            ("group_duplicates_help", "chooser.group_duplicates_help"),
            ("remove_missing_help", "chooser.remove_missing_help"),
        ):
            with self.subTest(attribute=attribute):
                getattr(chooser, attribute).fire("<Button-1>")
                self.assertTrue(bubble.visible)
                self.assertEqual(bubble.text, tr(help_key, "en"))
                getattr(chooser, attribute).fire("<Button-1>")
                self.assertFalse(bubble.visible)

    def test_search_entry_binds_navigation_and_shift_enter_backward(self):
        chooser, _bubble, _parent, _created = self._build_fragment("pl")
        entry = chooser.search_entry
        for sequence in (
            SEARCH_NEXT_SEQUENCE,
            SEARCH_PREVIOUS_SEQUENCE,
            "<Escape>",
            "<Control-BackSpace>",
            "<Control-Delete>",
        ):
            self.assertIn(sequence, entry.bindings)
        self.assertIn("<Button-1>", chooser._toplevel.bindings)
        self.assertIn("<Escape>", chooser._toplevel.bindings)

    def test_search_tooltip_only_shows_when_field_is_unfocused(self):
        chooser, bubble, _parent, _created = self._build_fragment("pl")
        entry = chooser.search_entry
        toplevel = chooser._toplevel

        entry.fire("<Enter>")
        self.assertTrue(bubble.visible)
        self.assertEqual(
            bubble.text,
            tr(
                "search.tooltip",
                "pl",
                next=SEARCH_NEXT_DISPLAY,
                previous=SEARCH_PREVIOUS_DISPLAY,
            ),
        )
        self.assertIn("Enter", bubble.text)
        self.assertIn("Shift+Enter", bubble.text)
        self.assertNotIn("Esc", bubble.text)
        self.assertNotIn("Ctrl", bubble.text)

        toplevel.focused = entry
        entry.fire("<FocusIn>")
        self.assertFalse(bubble.visible)
        shows_before = len(bubble.shows)
        entry.fire("<Enter>")
        self.assertEqual(len(bubble.shows), shows_before)
        self.assertFalse(bubble.visible)

        toplevel.focused = None
        entry.fire("<Enter>")
        self.assertTrue(bubble.visible)
        entry.fire("<Leave>")
        self.assertFalse(bubble.visible)

    def test_escape_closes_pinned_help_in_chooser(self):
        chooser, bubble, _parent, _created = self._build_fragment(
            "pl", real_help=True
        )
        chooser.presorted_help.fire("<Button-1>")
        self.assertTrue(bubble.visible)
        chooser._toplevel.fire("<Escape>")
        self.assertFalse(bubble.visible)


class _CardWidget:
    def __init__(self):
        self.options = {}
        self.text = None

    def configure(self, **kwargs):
        self.options.update(kwargs)

    def cget(self, key):
        return self.options.get(key)

    def set(self, value):
        self.options["value"] = value
        self.value = value

    def set_text(self, text, copy_text=None):
        self.text = text
        self.copy_text = copy_text


def _card():
    return {
        "title": _CardWidget(),
        "artist": _CardWidget(),
        "meta": _CardWidget(),
        "elo": _CardWidget(),
        "remove_var": _CardWidget(),
        "remove_checkbox": _CardWidget(),
        "button": _CardWidget(),
        "play0": _CardWidget(),
        "play_quarter": _CardWidget(),
        "play1": _CardWidget(),
    }


def _track(key="T1", **overrides):
    values = dict(
        track_key=key,
        track_id=key,
        uri=f"spotify:track:{key}",
        name=f"Song {key}",
        artists="Artist",
        duration_ms=200000,
        is_local=False,
        marked_for_removal=False,
        rating=1500.0,
        games=0,
        wins=0,
        losses=0,
    )
    values.update(overrides)
    return SimpleNamespace(**values)


class SortViewTooltipIntegrationTests(unittest.TestCase):
    def test_render_card_uses_shortcutless_labels_and_refreshes_tooltips(self):
        for language, vote_pl, vote_en in (
            ("pl", "◀  Wybieram", "▶  Wybieram"),
            ("en", "◀  Choose", "▶  Choose"),
        ):
            with self.subTest(language=language):
                app = object.__new__(SortView)
                app.language = language
                app.playback = None
                app.track_availability = {}
                app._tooltips = Mock()
                app._load_cover = Mock()
                app._fit_title = lambda title: title
                app.cards = {"left": _card(), "right": _card()}

                SortView._render_card(app, "left", _track("T1"))
                left = app.cards["left"]
                self.assertEqual(left["button"].cget("text"), vote_pl)
                self.assertEqual(left["play0"].cget("text"), tr("sort.play_start", language))
                self.assertEqual(
                    left["play_quarter"].cget("text"),
                    tr("sort.play_quarter", language),
                )
                self.assertEqual(
                    left["play1"].cget("text"),
                    tr("sort.play_minute", language),
                )
                self.assertEqual(
                    left["remove_checkbox"].cget("text"),
                    tr("sort.removal", language),
                )
                self.assertEqual(app._tooltips.refresh.call_count, 1)

                SortView._render_card(app, "right", None)
                right = app.cards["right"]
                self.assertEqual(right["button"].cget("text"), vote_en)
                self.assertEqual(right["button"].cget("state"), "disabled")
                self.assertEqual(app._tooltips.refresh.call_count, 2)

    def test_update_publish_button_refreshes_hover_when_disabled(self):
        app = object.__new__(SortView)
        app.language = "pl"
        app.publisher = None
        app.publish_button = _FakeWidget()
        app._tooltips = Mock()

        SortView._update_publish_button(app)

        self.assertEqual(app.publish_button.cget("state"), "disabled")
        app._tooltips.refresh.assert_called_once_with()

    def test_waiting_for_vote_disables_publish_and_refreshes(self):
        app = object.__new__(SortView)
        app.language = "pl"
        app.publisher = object()
        app._publishing = False
        app._publish_waiting_for_vote = True
        app.session = SimpleNamespace(progress=SimpleNamespace(ready=True))
        app.publish_button = _FakeWidget()
        app._tooltips = Mock()

        SortView._update_publish_button(app)

        self.assertEqual(app.publish_button.cget("state"), "disabled")
        app._tooltips.refresh.assert_called_once_with()

    def test_locking_controls_refreshes_tooltips_and_disables_toggles(self):
        app = object.__new__(SortView)
        app.language = "pl"
        app.playback = None
        app.track_availability = {}
        app.session = SimpleNamespace(left=_track("T1"), right=_track("T2"))
        app.cards = {"left": _card(), "right": _card()}
        app.pause_button = _FakeWidget()
        app.language_toggle = Mock()
        app.tooltips_toggle = Mock()
        app.reset_button = _FakeWidget()
        app.reset_removal_button = _FakeWidget()
        app.import_button = _FakeWidget()
        app.draw_button = _FakeWidget()
        app.publish_button = _FakeWidget()
        app._tooltips = Mock()

        SortView._set_controls_locked(app, True)

        app._tooltips.refresh.assert_called_once_with()
        app.tooltips_toggle.set_enabled.assert_called_once_with(False)
        app.language_toggle.set_enabled.assert_called_once_with(False)
        for card in app.cards.values():
            for key in ("remove_checkbox", "button", "play0", "play_quarter", "play1"):
                self.assertEqual(card[key].cget("state"), "disabled")
        for button in (
            app.pause_button,
            app.reset_button,
            app.reset_removal_button,
            app.import_button,
            app.draw_button,
            app.publish_button,
        ):
            self.assertEqual(button.cget("state"), "disabled")


if __name__ == "__main__":
    unittest.main()
