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


if __name__ == "__main__":
    unittest.main()
