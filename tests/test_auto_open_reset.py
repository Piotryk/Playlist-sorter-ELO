import tests  # noqa: F401
import unittest
from unittest.mock import Mock, patch

from repository import Repository
from ui.app_controller import AppController


class AutoOpenResetTests(unittest.TestCase):
    def setUp(self):
        self.repo = Repository(":memory:")
        self.addCleanup(self.repo.close)
        self.repo.set_auto_open_playlist_id("PL1")
        controller = object.__new__(AppController)
        controller.repo = self.repo
        controller._screen_job = None
        controller._list_token = 0
        controller._playlists = None
        controller._pending_open = None
        controller._sort_app = None
        self.controller = controller

    def test_back_to_chooser_clears_auto_open_setting(self):
        sort_app = Mock()
        self.controller._sort_app = sort_app
        self.controller._return_to_chooser = Mock()

        AppController._back_to_chooser(self.controller)

        sort_app.shutdown.assert_called_once_with()
        self.assertIsNone(self.controller._sort_app)
        self.assertIsNone(self.repo.get_auto_open_playlist_id())
        self.controller._return_to_chooser.assert_called_once_with()

    def test_return_to_chooser_clears_auto_open_setting_with_cached_list(self):
        self.controller._playlists = []
        self.controller._show_cached_chooser_loading = Mock()

        AppController._return_to_chooser(self.controller)

        self.assertIsNone(self.repo.get_auto_open_playlist_id())
        self.controller._show_cached_chooser_loading.assert_called_once_with()

    def test_refresh_playlists_clears_auto_open_setting(self):
        self.controller._show_list_loading = Mock()
        self.controller.language = "en"
        self.controller._playlists_error = None

        with patch("ui.app_controller.threading.Thread") as thread_cls:
            AppController._refresh_playlists(self.controller)

        self.assertIsNone(self.repo.get_auto_open_playlist_id())
        thread_cls.assert_called_once()


if __name__ == "__main__":
    unittest.main()
