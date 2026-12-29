import tests  # noqa: F401
import ast
import unittest
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
SRC_DIR = PROJECT_ROOT / "src"


def _imported_modules(relative_path: str):
    path = SRC_DIR / relative_path
    tree = ast.parse(path.read_text(encoding="utf-8"))
    modules = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            modules.extend(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            modules.append(node.module or "")
    return modules


class UiModuleBoundaryTests(unittest.TestCase):
    def test_playlist_chooser_does_not_import_sort_view(self):
        modules = _imported_modules("ui/playlist_chooser.py")
        self.assertFalse(
            [
                module
                for module in modules
                if module == "ui.sort_view" or module == "sort_view"
            ],
            modules,
        )

    def test_playlist_chooser_uses_shared_theme_and_text_layout(self):
        modules = _imported_modules("ui/playlist_chooser.py")
        self.assertIn("ui.theme", modules)
        self.assertIn("ui.text_layout", modules)

    def test_sort_view_uses_shared_theme_and_text_layout(self):
        modules = _imported_modules("ui/sort_view.py")
        self.assertIn("ui.theme", modules)
        self.assertIn("ui.text_layout", modules)

    def test_both_views_reuse_shared_search_entry_behavior(self):
        from ui.playlist_chooser import PlaylistChooser
        from ui.search_entry import SearchEntryMixin
        from ui.sort_view import SortView

        for view_class in (PlaylistChooser, SortView):
            with self.subTest(view=view_class.__name__):
                self.assertTrue(issubclass(view_class, SearchEntryMixin))
                for name in (
                    "_navigate_search",
                    "_on_search_enter",
                    "_on_search_shift_enter",
                    "_on_search_text_changed",
                    "_on_search_focus_in",
                    "_on_search_focus_out",
                    "_on_search_escape",
                    "_on_root_click",
                    "_on_root_escape",
                    "_delete_search_word",
                    "_search_entry_has_focus",
                ):
                    self.assertIs(
                        getattr(view_class, name),
                        getattr(SearchEntryMixin, name),
                    )
                    self.assertNotIn(name, view_class.__dict__)

    def test_views_import_search_entry_module(self):
        for name in ("ui/playlist_chooser.py", "ui/sort_view.py"):
            with self.subTest(module=name):
                self.assertIn("ui.search_entry", _imported_modules(name))


if __name__ == "__main__":
    unittest.main()
