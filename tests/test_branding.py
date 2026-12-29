import tests  # noqa: F401
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from elo import EloConfig
from repository import Repository
from ui.app_controller import AppController
from ui.branding import (
    APP_ICON_ICO_PATH,
    APP_ICON_PNG_PATH,
    SPOTIFY_GET_TEXT,
    SPOTIFY_LOGO_DISPLAY_WIDTH,
    SPOTIFY_LOGO_MIN_WIDTH,
    SPOTIFY_LOGO_PATH,
    SPOTIFY_OPEN_TEXT,
    SPOTIFY_WEB_BASE,
    apply_window_icon,
    load_spotify_logo_image,
    open_spotify,
    spotify_app_installed,
    spotify_link_text,
    spotify_playlist_uri,
    spotify_web_url,
)


class BrandingAssetTests(unittest.TestCase):
    def test_official_assets_are_present(self):
        for path in (SPOTIFY_LOGO_PATH, APP_ICON_PNG_PATH, APP_ICON_ICO_PATH):
            with self.subTest(path=path.name):
                self.assertTrue(path.is_file(), path)
                self.assertGreater(path.stat().st_size, 0)

    def test_logo_image_is_white_scaled_and_respects_minimum_width(self):
        image = load_spotify_logo_image()
        self.assertEqual(image.width, SPOTIFY_LOGO_DISPLAY_WIDTH)
        self.assertGreaterEqual(image.width, SPOTIFY_LOGO_MIN_WIDTH)
        self.assertEqual(image.height, 28)
        alpha = image.getchannel("A")
        self.assertEqual(alpha.getextrema(), (0, 255))
        # Transparent background and white (not green) logo pixels.
        self.assertEqual(image.getpixel((0, 0))[3], 0)
        opaque = [
            pixel[:3]
            for pixel in image.get_flattened_data()
            if pixel[3] > 0
        ]
        self.assertTrue(opaque)
        self.assertEqual(set(opaque), {(255, 255, 255)})

    def test_logo_width_never_drops_below_guideline_minimum(self):
        image = load_spotify_logo_image(40)
        self.assertEqual(image.width, SPOTIFY_LOGO_MIN_WIDTH)
        self.assertEqual(image.height, 19)

    def test_logo_aspect_ratio_matches_official_source(self):
        image = load_spotify_logo_image(140)
        self.assertEqual(image.width, 140)
        self.assertEqual(image.height, round(912 * 140 / 3334))


class LinkTextAndTargetTests(unittest.TestCase):
    def test_link_text_depends_on_app_installation(self):
        self.assertEqual(spotify_link_text(True), SPOTIFY_OPEN_TEXT)
        self.assertEqual(spotify_link_text(False), SPOTIFY_GET_TEXT)
        self.assertEqual(spotify_link_text(True), "OPEN SPOTIFY")
        self.assertEqual(spotify_link_text(False), "GET SPOTIFY FREE")

    def test_spotify_targets(self):
        self.assertEqual(spotify_playlist_uri("PL1"), "spotify:playlist:PL1")
        self.assertEqual(spotify_playlist_uri(None), "spotify:")
        self.assertEqual(
            spotify_web_url("PL1"), f"{SPOTIFY_WEB_BASE}/playlist/PL1"
        )
        self.assertEqual(spotify_web_url(None), f"{SPOTIFY_WEB_BASE}/")

    def test_installed_app_opens_playlist_uri_in_spotify(self):
        open_uri = Mock()
        open_url = Mock()
        result = open_spotify(
            "PL1",
            app_installed=True,
            open_uri=open_uri,
            open_url=open_url,
        )
        self.assertEqual(result, "spotify:playlist:PL1")
        open_uri.assert_called_once_with("spotify:playlist:PL1")
        open_url.assert_not_called()

    def test_installed_app_in_chooser_opens_spotify_app(self):
        open_uri = Mock()
        open_url = Mock()
        result = open_spotify(
            None, app_installed=True, open_uri=open_uri, open_url=open_url
        )
        self.assertEqual(result, "spotify:")
        open_uri.assert_called_once_with("spotify:")
        open_url.assert_not_called()

    def test_missing_app_opens_playlist_in_browser(self):
        open_uri = Mock()
        open_url = Mock()
        result = open_spotify(
            "PL1",
            app_installed=False,
            open_uri=open_uri,
            open_url=open_url,
        )
        self.assertEqual(result, "https://open.spotify.com/playlist/PL1")
        open_uri.assert_not_called()
        open_url.assert_called_once_with("https://open.spotify.com/playlist/PL1")

    def test_missing_app_in_chooser_opens_spotify_website(self):
        open_uri = Mock()
        open_url = Mock()
        result = open_spotify(
            None, app_installed=False, open_uri=open_uri, open_url=open_url
        )
        self.assertEqual(result, "https://open.spotify.com/")
        open_url.assert_called_once_with("https://open.spotify.com/")

    def test_installed_app_uri_failure_falls_back_to_browser(self):
        for error in (OSError("no handler"), RuntimeError("boom")):
            with self.subTest(error=type(error).__name__):
                open_uri = Mock(side_effect=error)
                open_url = Mock()
                result = open_spotify(
                    "PL1",
                    app_installed=True,
                    open_uri=open_uri,
                    open_url=open_url,
                )
                self.assertEqual(
                    result, "https://open.spotify.com/playlist/PL1"
                )
                open_uri.assert_called_once_with("spotify:playlist:PL1")
                open_url.assert_called_once_with(
                    "https://open.spotify.com/playlist/PL1"
                )

    def test_uri_failure_without_playlist_falls_back_to_website(self):
        open_uri = Mock(side_effect=OSError("no handler"))
        open_url = Mock()
        result = open_spotify(
            None, app_installed=True, open_uri=open_uri, open_url=open_url
        )
        self.assertEqual(result, "https://open.spotify.com/")
        open_url.assert_called_once_with("https://open.spotify.com/")

    def test_browser_failure_is_swallowed(self):
        open_uri = Mock()
        open_url = Mock(side_effect=RuntimeError("no browser"))
        result = open_spotify(
            "PL1",
            app_installed=False,
            open_uri=open_uri,
            open_url=open_url,
        )
        self.assertEqual(result, "https://open.spotify.com/playlist/PL1")

    def test_detection_is_used_when_app_installed_is_not_given(self):
        open_uri = Mock()
        open_url = Mock()
        with patch("ui.branding.spotify_app_installed", return_value=True):
            result = open_spotify(
                "PL1", open_uri=open_uri, open_url=open_url
            )
        self.assertEqual(result, "spotify:playlist:PL1")
        open_uri.assert_called_once_with("spotify:playlist:PL1")
        open_url.assert_not_called()


class SpotifyAppDetectionTests(unittest.TestCase):
    def test_non_windows_uses_path_lookup(self):
        with patch("ui.branding.sys.platform", "linux"):
            with patch("ui.branding.shutil.which", return_value=None) as which:
                self.assertFalse(spotify_app_installed())
                which.assert_called_once_with("spotify")
            with patch(
                "ui.branding.shutil.which", return_value="/usr/bin/spotify"
            ):
                self.assertTrue(spotify_app_installed())

    def test_windows_registry_hit_means_installed(self):
        with (
            patch("ui.branding.sys.platform", "win32"),
            patch(
                "ui.branding._windows_registry_has_spotify", return_value=True
            ),
        ):
            self.assertTrue(spotify_app_installed())

    def test_windows_registry_miss_without_files_is_not_installed(self):
        with (
            patch("ui.branding.sys.platform", "win32"),
            patch(
                "ui.branding._windows_registry_has_spotify", return_value=False
            ),
            patch.dict(
                os.environ, {"APPDATA": "", "LOCALAPPDATA": ""}, clear=False
            ),
        ):
            self.assertFalse(spotify_app_installed())

    def test_windows_appdata_install_location(self):
        with tempfile.TemporaryDirectory() as tmp:
            exe = Path(tmp) / "Spotify" / "Spotify.exe"
            exe.parent.mkdir(parents=True)
            exe.write_bytes(b"exe")
            with (
                patch("ui.branding.sys.platform", "win32"),
                patch(
                    "ui.branding._windows_registry_has_spotify",
                    return_value=False,
                ),
                patch.dict(
                    os.environ,
                    {"APPDATA": tmp, "LOCALAPPDATA": ""},
                    clear=False,
                ),
            ):
                self.assertTrue(spotify_app_installed())

    def test_windows_store_install_location(self):
        with tempfile.TemporaryDirectory() as tmp:
            exe = Path(tmp) / "Microsoft" / "WindowsApps" / "Spotify.exe"
            exe.parent.mkdir(parents=True)
            exe.write_bytes(b"exe")
            with (
                patch("ui.branding.sys.platform", "win32"),
                patch(
                    "ui.branding._windows_registry_has_spotify",
                    return_value=False,
                ),
                patch.dict(
                    os.environ,
                    {"APPDATA": "", "LOCALAPPDATA": tmp},
                    clear=False,
                ),
            ):
                self.assertTrue(spotify_app_installed())


class _IconRoot:
    def __init__(self, *, direct_bitmap_error=False, photo_error=False):
        self.iconphoto_calls = []
        self.iconbitmap_calls = []
        self.direct_bitmap_error = direct_bitmap_error
        self.photo_error = photo_error

    def iconphoto(self, *args):
        if self.photo_error:
            raise RuntimeError("iconphoto failed")
        self.iconphoto_calls.append(args)

    def iconbitmap(self, *args, **kwargs):
        self.iconbitmap_calls.append((args, kwargs))
        if args and self.direct_bitmap_error:
            raise OSError("iconbitmap failed")


class WindowIconTests(unittest.TestCase):
    def _files(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        png = Path(tmp.name) / "app.png"
        ico = Path(tmp.name) / "app.ico"
        png.write_bytes(b"png")
        ico.write_bytes(b"ico")
        return png, ico

    def test_sets_iconphoto_and_ico_through_root(self):
        png, ico = self._files()
        sentinel = object()
        factory = Mock(return_value=sentinel)
        root = _IconRoot()

        result = apply_window_icon(
            root, png_path=png, ico_path=ico, photo_factory=factory
        )

        self.assertIs(result, sentinel)
        factory.assert_called_once_with(png)
        self.assertEqual(root.iconphoto_calls, [(True, sentinel)])
        self.assertEqual(root.iconbitmap_calls, [((str(ico),), {})])

    def test_ico_falls_back_to_default_parameter(self):
        png, ico = self._files()
        sentinel = object()
        root = _IconRoot(direct_bitmap_error=True)

        result = apply_window_icon(
            root,
            png_path=png,
            ico_path=ico,
            photo_factory=Mock(return_value=sentinel),
        )

        self.assertIs(result, sentinel)
        self.assertEqual(
            root.iconbitmap_calls,
            [((str(ico),), {}), ((), {"default": str(ico)})],
        )

    def test_iconphoto_failure_is_ignored(self):
        png, ico = self._files()
        root = _IconRoot(photo_error=True)

        result = apply_window_icon(
            root,
            png_path=png,
            ico_path=ico,
            photo_factory=Mock(return_value=object()),
        )

        self.assertIsNone(result)
        self.assertEqual(root.iconphoto_calls, [])
        self.assertEqual(root.iconbitmap_calls, [((str(ico),), {})])

    def test_missing_assets_do_nothing(self):
        root = _IconRoot()
        missing = Path(tempfile.gettempdir()) / "no-such-ico-12345.png"
        result = apply_window_icon(
            root,
            png_path=missing,
            ico_path=missing,
            photo_factory=Mock(side_effect=AssertionError("should not load")),
        )
        self.assertIsNone(result)
        self.assertEqual(root.iconphoto_calls, [])
        self.assertEqual(root.iconbitmap_calls, [])

    def test_real_asset_paths_are_used_by_default(self):
        sentinel = object()
        factory = Mock(return_value=sentinel)
        root = _IconRoot()
        result = apply_window_icon(root, photo_factory=factory)
        self.assertIs(result, sentinel)
        factory.assert_called_once_with(APP_ICON_PNG_PATH)
        self.assertEqual(root.iconbitmap_calls, [((str(APP_ICON_ICO_PATH),), {})])

    def test_root_without_icon_methods_is_left_alone(self):
        self.assertIsNone(apply_window_icon(object()))


class _TitleRoot:
    def __init__(self):
        self.title_value = None
        self.minsize_value = None
        self.geometry_value = None

    def title(self, value=None):
        if value is not None:
            self.title_value = value
        return self.title_value

    def configure(self, **_kwargs):
        pass

    def winfo_screenwidth(self):
        return 1920

    def winfo_screenheight(self):
        return 1080

    def geometry(self, value):
        self.geometry_value = value

    def minsize(self, width, height):
        self.minsize_value = (width, height)

    def protocol(self, *_args):
        pass


class WindowBrandingControllerTests(unittest.TestCase):
    def test_controller_sets_new_window_title_and_icon(self):
        repo = Repository(":memory:")
        self.addCleanup(repo.close)
        root = _TitleRoot()
        icon = object()
        with patch(
            "ui.app_controller.apply_window_icon", return_value=icon
        ) as apply_icon:
            controller = AppController(
                root=root,
                repo=repo,
                service=Mock(),
                elo_config=EloConfig(),
                cover_cache=Mock(),
            )

        apply_icon.assert_called_once_with(root)
        self.assertIs(controller._app_icon_photo, icon)
        self.assertEqual(root.title_value, "Playlist ELO sorter")

        controller._set_language("pl")
        self.assertEqual(root.title_value, "Playlist ELO sorter")
        controller._set_language("en")
        self.assertEqual(root.title_value, "Playlist ELO sorter")


if __name__ == "__main__":
    unittest.main()
