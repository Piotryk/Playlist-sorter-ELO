import tests  # noqa: F401
import queue
import unittest
from unittest.mock import ANY, Mock, patch

from elo import EloConfig
from models import PlaylistData
from repository import Repository
from ui.app_controller import AppController
from ui.translations import tr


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


def make_controller():
    repo = Repository(":memory:")
    controller = AppController(
        root=_FakeRoot(),
        repo=repo,
        service=Mock(),
        elo_config=EloConfig(),
        cover_cache=Mock(),
    )
    return controller, repo


class ChooserOptionsControllerTests(unittest.TestCase):
    def setUp(self):
        self.controller, self.repo = make_controller()
        self.addCleanup(self.repo.close)

    def test_option_defaults(self):
        self.assertTrue(self.controller._chooser_group_duplicates)
        self.assertFalse(self.controller._chooser_remove_missing)
        self.assertFalse(self.controller._chooser_presorted)

    def test_checkbox_callbacks_store_session_state(self):
        AppController._on_group_duplicates_change(self.controller, False)
        AppController._on_remove_missing_change(self.controller, True)

        self.assertFalse(self.controller._chooser_group_duplicates)
        self.assertTrue(self.controller._chooser_remove_missing)

    def test_playlist_selection_forwards_option_flags(self):
        self.controller._playlists = []
        self.controller._open_playlist_async = Mock()

        AppController._on_playlist_selected(
            self.controller, "PL1", True, False, True
        )

        self.assertTrue(self.controller._chooser_presorted)
        self.assertFalse(self.controller._chooser_group_duplicates)
        self.assertTrue(self.controller._chooser_remove_missing)
        self.controller._open_playlist_async.assert_called_once_with(
            "PL1",
            True,
            name=None,
            total=None,
            group_duplicates_by_name=False,
            remove_missing=True,
        )

    def test_open_playlist_async_passes_flags_to_worker_and_pending_state(self):
        self.controller._cancel_screen_job = Mock()
        self.controller._show_playlist_loading = Mock()
        with patch("ui.app_controller.threading.Thread") as thread_cls:
            AppController._open_playlist_async(
                self.controller,
                "PL1",
                False,
                name="Lista",
                total=7,
                group_duplicates_by_name=False,
                remove_missing=True,
            )

        self.assertEqual(
            self.controller._pending_open,
            ("PL1", False, False, True, "Lista", 7),
        )
        self.assertFalse(self.controller._active_group_duplicates)
        self.assertTrue(self.controller._active_remove_missing)
        thread_cls.assert_called_once()
        self.assertEqual(
            thread_cls.call_args.kwargs["args"],
            (1, "PL1", False, False, True),
        )

    def test_worker_forwards_flags_to_sync(self):
        controller = object.__new__(AppController)
        controller._queue = queue.Queue()
        controller._sync_playlist = Mock(
            return_value=PlaylistData("PL1", "Lista", "S", ())
        )
        controller._format_error = lambda exc, key: str(exc)

        AppController._open_playlist_worker(
            controller, 3, "PL1", False, False, True
        )

        controller._sync_playlist.assert_called_once_with(
            "PL1",
            False,
            group_duplicates_by_name=False,
            remove_missing=True,
            on_progress=ANY,
        )
        event = controller._queue.get_nowait()
        self.assertEqual(event[:4], ("playlist_ready", 3, "PL1", "Lista"))


class ChooserOptionTextTests(unittest.TestCase):
    def test_option_labels(self):
        self.assertEqual(
            tr("chooser.group_duplicates", "pl"),
            "Duplikaty na podstawie nazw",
        )
        self.assertEqual(
            tr("chooser.group_duplicates", "en"),
            "Duplicates by name",
        )
        self.assertEqual(
            tr("chooser.remove_missing", "pl"),
            "Usuń brakujące utwory z bazy",
        )
        self.assertEqual(
            tr("chooser.remove_missing", "en"),
            "Remove missing tracks from database",
        )
        for option in ("presorted", "group_duplicates", "remove_missing"):
            for language in ("pl", "en"):
                with self.subTest(option=option, language=language):
                    self.assertTrue(tr(f"chooser.{option}_help", language))


if __name__ == "__main__":
    unittest.main()
