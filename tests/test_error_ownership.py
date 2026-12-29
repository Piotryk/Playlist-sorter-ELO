import tests  # noqa: F401
import ast
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

from spotipy.exceptions import SpotifyException

from repository import Repository
from ui.app_controller import AppController
from ui.sort_view import SortView, track_display_title
from ui.translations import publish_error_text

PROJECT_ROOT = Path(__file__).resolve().parents[1]
SRC_DIR = PROJECT_ROOT / "src"


def _imported_modules(path: Path):
    tree = ast.parse(path.read_text(encoding="utf-8"))
    modules = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            modules.extend(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            modules.append(node.module or "")
    return modules


class CoreBoundaryTests(unittest.TestCase):
    def test_core_modules_do_not_import_ui(self):
        for name in (
            "spotify_service.py",
            "playback.py",
            "publisher.py",
            "repository.py",
            "models.py",
        ):
            with self.subTest(module=name):
                modules = _imported_modules(SRC_DIR / name)
                self.assertFalse(
                    [module for module in modules if module == "ui" or module.startswith("ui.")],
                    modules,
                )

    def test_core_modules_do_not_hardcode_legacy_placeholders(self):
        for name in ("spotify_service.py", "playback.py"):
            source = (SRC_DIR / name).read_text(encoding="utf-8")
            for legacy in ("Nieznany artysta", "(niedostępny utwór)", "(bez tytułu)"):
                with self.subTest(module=name, legacy=legacy):
                    self.assertNotIn(legacy, source)


class ControllerErrorMessageTests(unittest.TestCase):
    def test_format_error_uses_localized_fetch_error(self):
        controller = object.__new__(AppController)
        exc = SpotifyException(401, -1, "Invalid access token")

        controller.language = "en"
        self.assertIn(
            "authorization",
            AppController._format_error(controller, exc, "key").lower(),
        )
        controller.language = "pl"
        self.assertIn(
            "Autoryzacja",
            AppController._format_error(controller, exc, "key"),
        )


class PublishErrorMessageTests(unittest.TestCase):
    def _finish_error(self, language: str, code: str, detail: str = ""):
        app = object.__new__(SortView)
        app.root = object()
        app.language = language
        app._publish_waiting_for_vote = False
        app._publish_local_marked_count = 0
        app.session = SimpleNamespace(left=None, right=None, reload=Mock())
        app._set_controls_locked = Mock()
        app._render_pair = Mock()
        app._render_ranking = Mock()
        app._update_controls = Mock()
        app._set_publish_status = Mock()

        SortView._finish_publish(
            app, result=None, error_code=code, error_detail=detail
        )
        return app._set_publish_status.call_args.args[0]

    def test_finish_publish_localizes_every_error_code(self):
        cases = {
            "empty": "API failure",
            "auth": "API failure",
            "scope": "API failure",
            "forbidden": "API failure",
            "not_found": "API failure",
            "snapshot": "API failure",
            "rate_limit": "API failure",
            "unknown": "API failure",
        }
        for language in ("en", "pl"):
            for code, detail in cases.items():
                with self.subTest(language=language, code=code):
                    status = self._finish_error(language, code, detail)
                    expected = publish_error_text(code, detail, language)
                    self.assertIn(expected, status)

    def test_english_publish_error_never_contains_polish_phrases(self):
        english_fragments = {
            "empty": "empty",
            "auth": "authorization",
            "scope": "SCOPE_MASTER",
            "forbidden": "permission",
            "not_found": "not found",
            "snapshot": "stale snapshot",
            "rate_limit": "rate-limiting",
            "unknown": "API failure",
        }
        polish_fragments = (
            "Brak uprawnień",
            "odmówiło",
            "Nie znaleziono",
            "spróbuj ponownie",
            "nieznany błąd",
            "jest pusta",
            "Autoryzacja",
        )
        for code, fragment in english_fragments.items():
            with self.subTest(code=code):
                status = self._finish_error("en", code, "API failure")
                self.assertIn(fragment.lower(), status.lower())
                for polish in polish_fragments:
                    self.assertNotIn(polish, status)


class PlaceholderPresentationTests(unittest.TestCase):
    def test_track_display_title_localizes_neutral_and_legacy_placeholders(self):
        neutral = SimpleNamespace(track_key="T1", name="")
        legacy = SimpleNamespace(track_key="T1", name="(bez tytułu)")
        unavailable = SimpleNamespace(track_key="unavailable:2", name="")
        legacy_unavailable = SimpleNamespace(
            track_key="unavailable:3", name="(niedostępny utwór)"
        )
        for track in (neutral, legacy):
            with self.subTest(track=track):
                self.assertEqual(track_display_title(track, "en"), "Untitled")
                self.assertEqual(track_display_title(track, "pl"), "Bez tytułu")
        for track in (unavailable, legacy_unavailable):
            with self.subTest(track=track):
                self.assertEqual(
                    track_display_title(track, "en"), "(Unavailable track)"
                )
                self.assertEqual(
                    track_display_title(track, "pl"), "(niedostępny utwór)"
                )

    def test_repository_import_metadata_skips_new_and_legacy_placeholders(self):
        cases = (
            ("", "", 120000, False),
            ("Title", "", 120000, False),
            ("", "Artist", 120000, False),
            ("(bez tytułu)", "Artist", 120000, False),
            ("(niedostępny utwór)", "Artist", 120000, False),
            ("Title", "Nieznany artysta", 120000, False),
        )
        for name, artists, duration_ms, is_local in cases:
            with self.subTest(name=name, artists=artists):
                self.assertIsNone(
                    Repository._import_metadata_key(
                        name, artists, duration_ms, is_local
                    )
                )
        self.assertEqual(
            Repository._import_metadata_key("Title", "Artist", 120000, False),
            ("Title", "Artist", 120000),
        )


if __name__ == "__main__":
    unittest.main()
