"""F24: Spotify branding helpers: full logo, link to Spotify and app icon."""

import os
import shutil
import sys
import tkinter as tk
import webbrowser
from pathlib import Path
from typing import Callable, Optional

from PIL import Image, ImageTk

BASE_DIR = Path(__file__).resolve().parents[2]
SPOTIFY_LOGO_PATH = BASE_DIR / "assets" / "branding" / "spotify_full_logo_white.png"
APP_ICON_ICO_PATH = BASE_DIR / "assets" / "icon" / "app.ico"
APP_ICON_PNG_PATH = BASE_DIR / "assets" / "icon" / "app.png"

# Spotify guidelines: full logo min. 70 px wide; the exclusion zone is
# half the icon height (i.e. half the height of the whole logo).
SPOTIFY_LOGO_MIN_WIDTH = 70
SPOTIFY_LOGO_DISPLAY_WIDTH = 104
SPOTIFY_OPEN_TEXT = "OPEN SPOTIFY"
SPOTIFY_GET_TEXT = "GET SPOTIFY FREE"
SPOTIFY_WEB_BASE = "https://open.spotify.com"
SPOTIFY_APP_URI = "spotify:"

BRAND_TEXT = "#f5f5f5"
BRAND_TEXT_HOVER = "#ffffff"
BRAND_FONT = ("Segoe UI", 9, "bold")
BRAND_FONT_HOVER = ("Segoe UI", 9, "bold", "underline")


def spotify_playlist_uri(playlist_id: Optional[str]) -> str:
    """Return a Spotify playlist URI or the bare app URI when no ID is given."""
    if playlist_id:
        return f"spotify:playlist:{playlist_id}"
    return SPOTIFY_APP_URI


def spotify_web_url(playlist_id: Optional[str] = None) -> str:
    """Return the open.spotify.com URL for a playlist or the website root."""
    if playlist_id:
        return f"{SPOTIFY_WEB_BASE}/playlist/{playlist_id}"
    return SPOTIFY_WEB_BASE + "/"


def spotify_link_text(app_installed: bool) -> str:
    """Return the attribution link label for the installation state."""
    return SPOTIFY_OPEN_TEXT if app_installed else SPOTIFY_GET_TEXT


def _windows_registry_has_spotify() -> bool:
    try:
        import winreg
    except ImportError:
        return False
    keys = (
        (
            winreg.HKEY_CURRENT_USER,
            r"Software\Microsoft\Windows\CurrentVersion\App Paths\Spotify.exe",
        ),
        (
            winreg.HKEY_LOCAL_MACHINE,
            r"Software\Microsoft\Windows\CurrentVersion\App Paths\Spotify.exe",
        ),
        (
            winreg.HKEY_LOCAL_MACHINE,
            r"Software\WOW6432Node\Microsoft\Windows\CurrentVersion\App Paths\Spotify.exe",
        ),
        (winreg.HKEY_CURRENT_USER, r"Software\Classes\spotify"),
    )
    for root, subkey in keys:
        try:
            with winreg.OpenKey(root, subkey):
                return True
        except OSError:
            continue
    return False


def spotify_app_installed() -> bool:
    """True when the Spotify desktop app appears to be installed on this machine."""
    if sys.platform != "win32":
        return bool(shutil.which("spotify"))
    if _windows_registry_has_spotify():
        return True
    locations = (
        ("APPDATA", ("Spotify", "Spotify.exe")),
        ("LOCALAPPDATA", ("Microsoft", "WindowsApps", "Spotify.exe")),
    )
    for env_name, parts in locations:
        base = os.environ.get(env_name)
        if not base:
            continue
        try:
            if Path(base).joinpath(*parts).is_file():
                return True
        except OSError:
            continue
    return False


def _default_open_uri(uri: str) -> None:
    if sys.platform == "win32":
        os.startfile(uri)  # type: ignore[attr-defined]
    else:
        webbrowser.open(uri)


def _default_open_url(url: str) -> None:
    webbrowser.open(url)


def _safe_open(opener: Callable[[str], None], target: str) -> None:
    try:
        opener(target)
    except Exception:
        pass


def open_spotify(
    playlist_id: Optional[str] = None,
    *,
    app_installed: Optional[bool] = None,
    open_uri: Optional[Callable[[str], None]] = None,
    open_url: Optional[Callable[[str], None]] = None,
) -> str:
    """Open the Spotify playlist/app or fall back to open.spotify.com.

    Return the target actually used (Spotify URI or https URL).
    """
    installed = (
        spotify_app_installed() if app_installed is None else bool(app_installed)
    )
    web_url = spotify_web_url(playlist_id)
    browser = open_url or _default_open_url
    if not installed:
        _safe_open(browser, web_url)
        return web_url
    uri = spotify_playlist_uri(playlist_id)
    try:
        (open_uri or _default_open_uri)(uri)
        return uri
    except Exception:
        _safe_open(browser, web_url)
        return web_url


def load_spotify_logo_image(
    width: int = SPOTIFY_LOGO_DISPLAY_WIDTH,
) -> Image.Image:
    """Load the official white full logo and scale it to the given width in pixels."""
    width = max(SPOTIFY_LOGO_MIN_WIDTH, int(width))
    with Image.open(SPOTIFY_LOGO_PATH) as source:
        image = source.convert("RGBA")
    height = max(1, int(round(image.height * width / image.width)))
    return image.resize((width, height), Image.Resampling.LANCZOS)


def _create_icon_photo(path: Path):
    with Image.open(path) as image:
        return ImageTk.PhotoImage(image.convert("RGBA"))


def apply_window_icon(
    root,
    *,
    png_path: Optional[Path] = None,
    ico_path: Optional[Path] = None,
    photo_factory: Optional[Callable[[Path], object]] = None,
) -> Optional[object]:
    """Set the application icon in the title bar and taskbar.

    First sets the PNG via `iconphoto` (also works outside Windows), then on
    Windows overrides it with the multi-size `.ico` via `iconbitmap`.
    Return the PhotoImage reference the caller must keep alive.
    """
    png_path = APP_ICON_PNG_PATH if png_path is None else Path(png_path)
    ico_path = APP_ICON_ICO_PATH if ico_path is None else Path(ico_path)
    photo = None
    if hasattr(root, "iconphoto") and png_path.is_file():
        try:
            factory = photo_factory or _create_icon_photo
            photo = factory(png_path)
            root.iconphoto(True, photo)
        except Exception:
            photo = None
    if hasattr(root, "iconbitmap") and ico_path.is_file():
        try:
            root.iconbitmap(str(ico_path))
        except Exception:
            try:
                root.iconbitmap(default=str(ico_path))
            except Exception:
                pass
    return photo


class SpotifyLink(tk.Frame):
    """Clickable attribution link: white full logo + OPEN SPOTIFY / GET SPOTIFY FREE."""

    def __init__(
        self,
        parent,
        *,
        background: str = "#121212",
        playlist_id: Optional[str] = None,
        app_installed: Optional[bool] = None,
        logo_width: int = SPOTIFY_LOGO_DISPLAY_WIDTH,
        opener: Optional[Callable[[Optional[str], bool], str]] = None,
    ):
        """Build the clickable logo and label link; detect app installation if needed."""
        super().__init__(parent, bg=background)
        self._background = background
        self.playlist_id = playlist_id
        self.app_installed = (
            spotify_app_installed() if app_installed is None else bool(app_installed)
        )
        self._opener = opener
        self.last_target: Optional[str] = None
        self._logo_width = max(SPOTIFY_LOGO_MIN_WIDTH, int(logo_width))
        self._logo_photo = None
        self._logo_height = 0
        self.logo_label = None
        try:
            logo_image = load_spotify_logo_image(self._logo_width)
            self._logo_photo = ImageTk.PhotoImage(logo_image, master=self)
            self._logo_height = logo_image.height
            self.logo_label = tk.Label(
                self,
                image=self._logo_photo,
                bg=background,
                bd=0,
                highlightthickness=0,
                cursor="hand2",
            )
            self.logo_label.pack(side="left")
        except Exception:
            self._logo_photo = None
            self.logo_label = None
            self._logo_height = 0
        clearance = self.logo_clearance()
        self.text_label = tk.Label(
            self,
            text=spotify_link_text(self.app_installed),
            font=BRAND_FONT,
            fg=BRAND_TEXT,
            bg=background,
            bd=0,
            highlightthickness=0,
            cursor="hand2",
        )
        self.text_label.pack(side="left", padx=(clearance, 0))
        self._click_targets = [
            widget
            for widget in (self.logo_label, self.text_label)
            if widget is not None
        ]
        for widget in self._click_targets:
            widget.bind("<Button-1>", self._on_click)
            widget.bind("<Enter>", self._on_enter)
            widget.bind("<Leave>", self._on_leave)

    def logo_clearance(self) -> int:
        """Half the icon height (logo exclusion zone)."""
        if self._logo_height <= 0:
            return 0
        return (self._logo_height + 1) // 2

    def _on_click(self, _event=None):
        self.open()
        return None

    def open(self) -> str:
        """Open the link target and return the URI or URL used."""
        if self._opener is not None:
            target = self._opener(self.playlist_id, self.app_installed)
        else:
            target = open_spotify(
                self.playlist_id,
                app_installed=self.app_installed,
            )
        self.last_target = target
        return target

    def _on_enter(self, _event=None):
        try:
            self.text_label.configure(font=BRAND_FONT_HOVER, fg=BRAND_TEXT_HOVER)
        except tk.TclError:
            pass

    def _on_leave(self, _event=None):
        try:
            self.text_label.configure(font=BRAND_FONT, fg=BRAND_TEXT)
        except tk.TclError:
            pass
