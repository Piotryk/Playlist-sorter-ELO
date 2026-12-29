import tests  # noqa: F401
import tkinter as tk
import unittest
from types import SimpleNamespace
from unittest.mock import Mock

from matcher import DEFAULT_MATCHMAKING_METHOD
from ui.sort_view import SortView


class _FakeVar:
    def __init__(self, value):
        self.value = value

    def get(self):
        return self.value

    def set(self, value):
        self.value = value


class _FakeRoot:
    def __init__(self):
        self.idle_callbacks = []
        self.focus_path = ""
        self.tk = SimpleNamespace(call=self._call)

    def _call(self, *args):
        if args == ("focus",):
            return self.focus_path
        raise AssertionError(f"Unexpected Tcl call: {args}")

    def after_idle(self, callback):
        self.idle_callbacks.append(callback)

    def run_idle(self):
        while self.idle_callbacks:
            pending, self.idle_callbacks = self.idle_callbacks, []
            for callback in pending:
                callback()


class _FakeSelector:
    def __init__(self, unpost_error=None):
        self._w = ".header.combobox"
        self.calls = []
        self.unpost_error = unpost_error
        self.selection_clear = Mock()
        self.pressed = False
        self.tk = SimpleNamespace(call=self._call)

    def instate(self, _states):
        return self.pressed

    def _call(self, *args):
        self.calls.append(args)
        if self.unpost_error is not None:
            raise self.unpost_error


class MatchmakingUiTests(unittest.TestCase):
    def make_app(self, selected_label="Metoda testowa", changed=True):
        left = object()
        right = object()
        app = object.__new__(SortView)
        app._publishing = False
        app.language = "pl"
        app.root = _FakeRoot()
        app.ranking_canvas = Mock()
        app.matchmaking_selector = _FakeSelector()
        app._matchmaking_click_interaction = False
        app.matchmaking_var = _FakeVar(selected_label)
        app._matchmaking_label_to_key = {
            "Metoda testowa": "test",
            "Inna metoda": "other",
        }
        app.session = SimpleNamespace(
            left=left,
            right=right,
            matchmaking_method=DEFAULT_MATCHMAKING_METHOD,
            set_matchmaking_method=Mock(return_value=changed),
        )
        app._render_pair = Mock()
        app._render_ranking = Mock()
        return app, left, right

    def test_selecting_method_updates_session_and_renders_new_pair(self):
        app, left, right = self.make_app()

        SortView._on_matchmaking_selected(app)

        app.session.set_matchmaking_method.assert_called_once_with("test")
        app._render_pair.assert_called_once_with(left, right)
        app._render_ranking.assert_called_once_with()

    def test_selection_is_rolled_back_while_publishing(self):
        app = object.__new__(SortView)
        app._publishing = True
        app.language = "pl"
        app.matchmaking_var = _FakeVar("Inna metoda")
        app.session = SimpleNamespace(matchmaking_method=DEFAULT_MATCHMAKING_METHOD)

        SortView._on_matchmaking_selected(app)

        self.assertEqual(app.matchmaking_var.get(), "Mini-turniej (domyślny)")

    def test_selecting_method_closes_popup_and_returns_focus_to_ranking(self):
        app, _left, _right = self.make_app()

        SortView._on_matchmaking_selected(app)

        self.assertIn(
            ("ttk::combobox::Unpost", ".header.combobox"),
            app.matchmaking_selector.calls,
        )
        self.assertFalse(app.ranking_canvas.focus_set.called)
        self.assertEqual(app.matchmaking_selector.selection_clear.call_count, 1)
        self.assertEqual(len(app.root.idle_callbacks), 1)
        app.root.run_idle()
        app.ranking_canvas.focus_set.assert_called_once_with()
        self.assertEqual(app.matchmaking_selector.selection_clear.call_count, 2)
        self.assertEqual(len(app.root.idle_callbacks), 0)

    def test_focus_is_returned_when_selected_method_does_not_change(self):
        app, _left, _right = self.make_app(
            selected_label="Inna metoda", changed=False
        )

        SortView._on_matchmaking_selected(app)

        app._render_pair.assert_not_called()
        self.assertEqual(len(app.root.idle_callbacks), 1)
        app.root.run_idle()
        app.ranking_canvas.focus_set.assert_called_once_with()

    def test_focus_is_returned_when_selection_while_publishing_is_rolled_back(self):
        app, _left, _right = self.make_app()
        app._publishing = True

        SortView._on_matchmaking_selected(app)

        self.assertEqual(len(app.root.idle_callbacks), 1)
        app.root.run_idle()
        app.ranking_canvas.focus_set.assert_called_once_with()

    def test_unpost_error_does_not_prevent_focus_return(self):
        app, _left, _right = self.make_app()
        app.matchmaking_selector = _FakeSelector(
            unpost_error=tk.TclError("no popup")
        )

        SortView._on_matchmaking_selected(app)
        app.root.run_idle()

        app.ranking_canvas.focus_set.assert_called_once_with()

    def test_focus_falls_back_to_container_when_ranking_is_unavailable(self):
        app, _left, _right = self.make_app()
        app.ranking_canvas = None
        app.container = Mock()

        SortView._on_matchmaking_selected(app)
        app.root.run_idle()

        app.container.focus_set.assert_called_once_with()

    def test_clicked_dropdown_closed_without_selection_returns_focus(self):
        app, _left, _right = self.make_app()

        SortView._on_matchmaking_clicked(app)
        app.root.focus_path = app.matchmaking_selector._w
        SortView._on_matchmaking_focus_in(app)
        app.root.run_idle()

        self.assertFalse(app._matchmaking_click_interaction)
        app.ranking_canvas.focus_set.assert_called_once_with()

    def test_clicked_dropdown_waits_until_popup_closes_to_return_focus(self):
        app, _left, _right = self.make_app()

        SortView._on_matchmaking_clicked(app)
        app.matchmaking_selector.pressed = True
        app.root.focus_path = ".header.combobox.popdown.f.l"
        SortView._on_matchmaking_focus_in(app)
        app.root.run_idle()
        app.ranking_canvas.focus_set.assert_not_called()

        app.matchmaking_selector.pressed = False
        app.root.focus_path = app.matchmaking_selector._w
        SortView._on_matchmaking_focus_in(app)
        app.root.run_idle()
        app.ranking_canvas.focus_set.assert_called_once_with()

    def test_clicked_dropdown_does_not_steal_focus_from_other_widget(self):
        app, _left, _right = self.make_app()

        SortView._on_matchmaking_clicked(app)
        app.root.focus_path = ".some.other.widget"
        SortView._on_matchmaking_focus_in(app)
        app.root.run_idle()

        app.ranking_canvas.focus_set.assert_not_called()

    def test_keyboard_focus_in_matchmaking_does_not_return_focus(self):
        app, _left, _right = self.make_app()
        app.root.focus_path = app.matchmaking_selector._w

        SortView._on_matchmaking_focus_in(app)
        app.root.run_idle()

        self.assertEqual(len(app.root.idle_callbacks), 0)
        app.ranking_canvas.focus_set.assert_not_called()


if __name__ == "__main__":
    unittest.main()