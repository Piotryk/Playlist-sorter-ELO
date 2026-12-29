import tests  # noqa: F401
import unittest
from types import SimpleNamespace

from ui.shortcuts import SORT_SHORTCUTS
from ui.sort_view import SortView


class _FakeRoot:
    def __init__(self):
        self.bindings = {}

    def protocol(self, *_args):
        pass

    def bind(self, sequence, callback, add=None):
        self.bindings[sequence] = callback


class KeyboardShortcutTests(unittest.TestCase):
    def setUp(self):
        self.app = object.__new__(SortView)
        self.app.root = _FakeRoot()
        self.app._on_close = lambda: None
        self.actions = []
        self.app._vote = lambda choice: self.actions.append(("vote", choice))
        self.app._pause = lambda: self.actions.append(("pause",))
        self.app._undo = lambda: self.actions.append(("undo",))
        self.app._play = lambda side, position: self.actions.append(
            ("play", side, position)
        )
        self.app._play_quarter = lambda side: self.actions.append(
            ("play_quarter", side)
        )
        self.app._bind_events()

    def test_shortcuts_dispatch_to_the_expected_action(self):
        expected = {
            "<Left>": ("vote", "left"),
            "<Right>": ("vote", "right"),
            "<Down>": ("vote", "draw"),
            "<Up>": ("pause",),
            "<Control-z>": ("undo",),
            "<Shift-Left>": ("play", "left", 0),
            "<Control-Left>": ("play", "left", 60000),
            "<Alt-Left>": ("play_quarter", "left"),
            "<Shift-Right>": ("play", "right", 0),
            "<Control-Right>": ("play", "right", 60000),
            "<Alt-Right>": ("play_quarter", "right"),
        }

        self.assertEqual(
            set(self.app.root.bindings),
            set(expected) | {"<Button-1>", "<Escape>"},
        )
        self.assertNotIn("<space>", self.app.root.bindings)
        for key, action in expected.items():
            with self.subTest(key=key):
                self.actions.clear()
                result = self.app.root.bindings[key](object())
                self.assertEqual(self.actions, [action])
                self.assertEqual(result, "break")

    def test_bindings_cover_every_registered_shortcut(self):
        self.assertEqual(
            {shortcut.sequence for shortcut in SORT_SHORTCUTS},
            {
                "<Left>",
                "<Right>",
                "<Down>",
                "<Up>",
                "<Control-z>",
                "<Shift-Left>",
                "<Shift-Right>",
                "<Control-Left>",
                "<Control-Right>",
                "<Alt-Left>",
                "<Alt-Right>",
            },
        )
        for shortcut in SORT_SHORTCUTS:
            with self.subTest(shortcut=shortcut.name):
                self.assertIn(shortcut.sequence, self.app.root.bindings)

    def test_search_field_focus_blocks_voting_pause_and_playback_shortcuts(self):
        entry = object()
        self.app.search_entry = entry
        self.app.root.focus_get = lambda: entry

        for key in list(self.app.root.bindings):
            if key in ("<Button-1>", "<Escape>"):
                continue
            with self.subTest(key=key):
                self.actions.clear()
                result = self.app.root.bindings[key](object())
                self.assertEqual(self.actions, [])
                self.assertEqual(result, "break")

        self.actions.clear()
        self.assertIsNone(self.app.root.bindings["<Escape>"](object()))
        self.assertEqual(self.actions, [])

    def test_shortcuts_still_work_when_search_field_is_not_focused(self):
        self.app.search_entry = object()
        self.app.root.focus_get = lambda: object()

        result = self.app.root.bindings["<Left>"](object())
        self.assertEqual(self.actions, [("vote", "left")])
        self.assertEqual(result, "break")

    def test_one_minute_shortcut_does_not_play_short_tracks(self):
        self.app._publishing = False
        self.app.playback = object()
        self.app._playback_pending = 0
        self.app.session = SimpleNamespace(
            left=SimpleNamespace(duration_ms=74000, is_local=False, uri="track"),
            right=None,
        )

        SortView._play(self.app, "left", 60000)

        self.assertEqual(self.app._playback_pending, 0)


if __name__ == "__main__":
    unittest.main()