"""Application controller: playlist selection (F11) <-> sorting (F1-F10).

F12: loading screens show the playlist count (with total from the API) and
the number of loaded tracks for the selected playlist.
"""

import queue
import threading
import time
import tkinter as tk
from pathlib import Path
from typing import Callable, Dict, List, Optional, Tuple

from spotipy.exceptions import SpotifyException

from covers import CoverCache
from elo import EloConfig
from models import PlaylistSummary
from playback import PlaybackController
from playlist_loader import build_track_availability, load_playlist
from publisher import Publisher
from repository import Repository
from sorter import SortSession
from spotify_service import SpotifyService
from ui.branding import apply_window_icon
from ui.sort_view import (
    MIN_WINDOW_HEIGHT,
    MIN_WINDOW_WIDTH,
    SortView,
    fit_window_size,
)
from ui.theme import BASE_BG
from ui.playlist_chooser import (
    LoadingScreen,
    PlaylistChooser,
    format_playlist_items_progress,
    format_playlist_list_progress,
    format_playlist_loading_title,
)
from ui.tooltip import get_saved_tooltips_enabled, save_tooltips_enabled
from ui.translations import fetch_error_text, get_saved_language, normalize_language, tr

# Minimum visible time of the playlist loading screen (start / refresh /
# cache return), so the user can see the indicator and playlist count.
MIN_LIST_LOADING_MS = 450
CACHED_LIST_LOADING_MS = 450


class AppController:
    """Manage the playlist selection, loading and sorting screens."""

    def __init__(
        self,
        root: tk.Tk,
        repo: Repository,
        service: SpotifyService,
        elo_config: EloConfig,
        cover_cache: CoverCache,
        img_size: int = 300,
        backup_dir: Optional[Path] = None,
    ):
        """Store dependencies and configure the main window, icon and close handler."""
        self.root = root
        self.repo = repo
        self.service = service
        self.elo_config = elo_config
        self.cover_cache = cover_cache
        self.img_size = int(img_size)
        self.backup_dir = backup_dir
        self.language = get_saved_language(repo)
        self.tooltips_enabled = get_saved_tooltips_enabled(repo)

        self._queue: "queue.Queue" = queue.Queue()
        self._poll_job: Optional[str] = None
        self._screen_job: Optional[str] = None
        self._chooser: Optional[PlaylistChooser] = None
        self._loading: Optional[LoadingScreen] = None
        self._sort_app: Optional[SortView] = None
        self._screen = "none"
        self._loading_phase = "none"

        self._playlists: Optional[List[PlaylistSummary]] = None
        self._playlists_error: Optional[str] = None
        self._chooser_images: Dict[str, object] = {}
        self._list_token = 0
        self._playlist_token = 0
        self._list_loading_started = 0.0
        self._list_progress_seen = False
        # Chooser checkbox states kept only for the application session.
        self._chooser_presorted = False
        self._chooser_group_duplicates = True
        self._chooser_remove_missing = False
        # Settings of the active sorting session (for Publisher).
        self._active_group_duplicates = True
        self._active_remove_missing = False
        # (playlist_id, presorted, group_duplicates, remove_missing,
        #  name, track_count)
        self._pending_open: Optional[
            Tuple[str, bool, bool, bool, Optional[str], Optional[int]]
        ] = None

        self._setup_window()
        self.root.protocol("WM_DELETE_WINDOW", self._on_close)

    def _setup_window(self) -> None:
        self.root.title(tr("app.chooser_title", self.language))
        self.root.configure(bg=BASE_BG)
        self._app_icon_photo = apply_window_icon(self.root)
        width, height = fit_window_size(
            self.root.winfo_screenwidth(), self.root.winfo_screenheight()
        )
        x = max(0, (self.root.winfo_screenwidth() - width) // 2)
        y = max(0, (self.root.winfo_screenheight() - height) // 2 - 20)
        self.root.geometry(f"{width}x{height}+{x}+{y}")
        self.root.minsize(MIN_WINDOW_WIDTH, MIN_WINDOW_HEIGHT)

    def _set_language(self, language: str) -> None:
        language = normalize_language(language)
        if language == self.language:
            return
        self.language = language
        self.repo.set_setting("ui_language", language)
        if self._chooser is not None:
            self._chooser.set_language(language)
            self.root.title(tr("app.chooser_title", language))
        if self._sort_app is not None:
            self._sort_app.set_language(language)

    def _set_tooltips_enabled(self, enabled: bool) -> None:
        enabled = bool(enabled)
        if enabled == self.tooltips_enabled:
            return
        self.tooltips_enabled = enabled
        save_tooltips_enabled(self.repo, enabled)
        if self._chooser is not None:
            self._chooser.set_tooltips_enabled(enabled)
        if self._sort_app is not None:
            self._sort_app.set_tooltips_enabled(enabled)

    # -- helpers: scheduled transitions -------------------------------------

    def _cancel_screen_job(self) -> None:
        if self._screen_job is not None:
            try:
                self.root.after_cancel(self._screen_job)
            except tk.TclError:
                pass
            self._screen_job = None

    # -- start / playlist list loading --------------------------------------

    def start(self) -> None:
        """Start loading the playlist list or open the auto-play playlist directly."""
        auto_id = self.repo.get_auto_open_playlist_id()
        self._playlists = None
        self._playlists_error = None
        self._pending_open = None
        self._cancel_screen_job()

        if auto_id:
            # "Open this playlist on startup": skip fetching the playlist list
            # (F12 optimization) — load the selected playlist right away.
            self._list_token += 1
            presorted = (
                self.repo.get_playlist_rating_mode(auto_id) == "presorted"
            )
            self._chooser_presorted = presorted
            self._chooser_group_duplicates = True
            self._chooser_remove_missing = False
            self._active_group_duplicates = True
            self._active_remove_missing = False
            name, total = self._saved_playlist_info(auto_id)
            self._playlist_token += 1
            token = self._playlist_token
            self._pending_open = (auto_id, presorted, True, False, name, total)
            self._show_playlist_loading(name, total, on_cancel=None)
            threading.Thread(
                target=self._open_playlist_worker,
                args=(token, auto_id, presorted, True, False),
                daemon=True,
            ).start()
            self._poll_queues()
            return

        self._list_token += 1
        list_token = self._list_token
        self._show_list_loading(tr("loading.initial_list", self.language))
        threading.Thread(
            target=self._startup_worker,
            args=(list_token,),
            daemon=True,
        ).start()
        self._poll_queues()

    def _saved_playlist_info(
        self, playlist_id: str
    ) -> Tuple[Optional[str], Optional[int]]:
        """Playlist name and item count from the local database (for auto-open)."""
        try:
            playlist = self.repo.get_playlist(playlist_id)
            items = self.repo.get_playlist_items(playlist_id)
        except Exception:
            return None, None
        if not playlist:
            return None, None
        return playlist.get("name") or None, len(items)

    def _startup_worker(self, list_token: int) -> None:
        try:
            playlists = self.service.list_user_playlists(
                on_progress=lambda loaded, total: self._queue.put(
                    ("list_progress", list_token, loaded, total)
                )
            )
            self._queue.put(("playlists", list_token, playlists, None))
        except Exception as exc:
            self._queue.put(
                (
                    "playlists",
                    list_token,
                    None,
                    self._format_error(exc, "error.what_playlists"),
                )
            )

    def _list_worker(self, token: int) -> None:
        try:
            playlists = self.service.list_user_playlists(
                on_progress=lambda loaded, total: self._queue.put(
                    ("list_progress", token, loaded, total)
                )
            )
            self._queue.put(("playlists", token, playlists, None))
        except Exception as exc:
            self._queue.put(
                (
                    "playlists",
                    token,
                    None,
                    self._format_error(exc, "error.what_playlists"),
                )
            )

    def _refresh_playlists(self) -> None:
        self.repo.set_auto_open_playlist_id(None)
        self._cancel_screen_job()
        self._pending_open = None
        self._playlists = None
        self._playlists_error = None
        self._list_token += 1
        token = self._list_token
        self._show_list_loading(tr("loading.initial_list", self.language))
        threading.Thread(
            target=self._list_worker, args=(token,), daemon=True
        ).start()

    # -- opening a playlist --------------------------------------------------

    def _sync_playlist(
        self,
        playlist_id: str,
        presorted: bool,
        group_duplicates_by_name: bool = True,
        remove_missing: bool = False,
        on_progress=None,
    ):
        data, _seeded = load_playlist(
            self.repo,
            self.service,
            playlist_id,
            presorted,
            initial_rating=self.elo_config.initial_rating,
            on_progress=on_progress,
            group_duplicates_by_name=group_duplicates_by_name,
            remove_missing=remove_missing,
        )
        self.repo.set_last_playlist_id(playlist_id)
        return data

    def _open_playlist_worker(
        self,
        token: int,
        playlist_id: str,
        presorted: bool,
        group_duplicates_by_name: bool = True,
        remove_missing: bool = False,
    ) -> None:
        try:
            data = self._sync_playlist(
                playlist_id,
                presorted,
                group_duplicates_by_name=group_duplicates_by_name,
                remove_missing=remove_missing,
                on_progress=lambda loaded, total: self._queue.put(
                    ("playlist_progress", token, loaded, total)
                ),
            )
            self._queue.put(
                (
                    "playlist_ready",
                    token,
                    playlist_id,
                    data.name,
                    build_track_availability(data.items),
                )
            )
        except Exception as exc:
            self._queue.put(
                (
                    "playlist_error",
                    token,
                    playlist_id,
                    self._format_error(exc, "error.what_playlist"),
                )
            )

    def _open_playlist_async(
        self,
        playlist_id: str,
        presorted: bool,
        name: Optional[str] = None,
        total: Optional[int] = None,
        group_duplicates_by_name: bool = True,
        remove_missing: bool = False,
    ) -> None:
        self._cancel_screen_job()
        self._chooser_presorted = bool(presorted)
        self._chooser_group_duplicates = bool(group_duplicates_by_name)
        self._chooser_remove_missing = bool(remove_missing)
        self._active_group_duplicates = bool(group_duplicates_by_name)
        self._active_remove_missing = bool(remove_missing)
        self._playlist_token += 1
        token = self._playlist_token
        self._pending_open = (
            playlist_id,
            bool(presorted),
            bool(group_duplicates_by_name),
            bool(remove_missing),
            name,
            total,
        )
        on_cancel = (
            self._cancel_loading_open if self._playlists is not None else None
        )
        self._show_playlist_loading(name, total, on_cancel=on_cancel)
        threading.Thread(
            target=self._open_playlist_worker,
            args=(
                token,
                playlist_id,
                bool(presorted),
                bool(group_duplicates_by_name),
                bool(remove_missing),
            ),
            daemon=True,
        ).start()

    def _on_presorted_change(self, value: bool) -> None:
        self._chooser_presorted = bool(value)

    def _on_group_duplicates_change(self, value: bool) -> None:
        self._chooser_group_duplicates = bool(value)

    def _on_remove_missing_change(self, value: bool) -> None:
        self._chooser_remove_missing = bool(value)

    def _on_playlist_selected(
        self,
        playlist_id: str,
        presorted: bool,
        group_duplicates_by_name: bool = True,
        remove_missing: bool = False,
    ) -> None:
        self._chooser_presorted = bool(presorted)
        self._chooser_group_duplicates = bool(group_duplicates_by_name)
        self._chooser_remove_missing = bool(remove_missing)
        name: Optional[str] = None
        total: Optional[int] = None
        for summary in self._playlists or []:
            if summary.playlist_id == playlist_id:
                name = summary.name
                total = summary.track_count
                break
        self._open_playlist_async(
            playlist_id,
            presorted,
            name=name,
            total=total,
            group_duplicates_by_name=group_duplicates_by_name,
            remove_missing=remove_missing,
        )

    def _retry_pending_open(self) -> None:
        if self._pending_open is None:
            return
        (
            playlist_id,
            presorted,
            group_duplicates_by_name,
            remove_missing,
            name,
            total,
        ) = self._pending_open
        self._open_playlist_async(
            playlist_id,
            presorted,
            name=name,
            total=total,
            group_duplicates_by_name=group_duplicates_by_name,
            remove_missing=remove_missing,
        )

    def _cancel_loading_open(self) -> None:
        self._playlist_token += 1
        self._pending_open = None
        self._return_to_chooser()

    def _return_to_chooser(self) -> None:
        # Returning to the playlist list disables "Open this playlist on startup".
        self.repo.set_auto_open_playlist_id(None)
        self._cancel_screen_job()
        if self._playlists is None:
            self._refresh_playlists()
        else:
            self._show_cached_chooser_loading()

    # -- worker results -------------------------------------------------------

    def _poll_queues(self) -> None:
        try:
            if not self.root.winfo_exists():
                return
        except tk.TclError:
            return
        while True:
            try:
                event = self._queue.get_nowait()
            except queue.Empty:
                break
            kind = event[0]
            if kind == "list_progress":
                self._handle_list_progress(event[1], event[2], event[3])
            elif kind == "playlist_progress":
                self._handle_playlist_progress(event[1], event[2], event[3])
            elif kind == "playlists":
                self._handle_playlists(event[1], event[2], event[3])
            elif kind == "playlist_ready":
                self._handle_playlist_ready(
                    event[1],
                    event[2],
                    event[3],
                    event[4] if len(event) > 4 else None,
                )
            elif kind == "playlist_error":
                self._handle_playlist_error(event[1], event[2], event[3])
        try:
            self._poll_job = self.root.after(80, self._poll_queues)
        except tk.TclError:
            self._poll_job = None

    def _handle_list_progress(
        self, token: int, loaded: int, total: Optional[int]
    ) -> None:
        if (
            token != self._list_token
            or self._screen != "loading"
            or self._loading is None
            or self._loading_phase != "list"
        ):
            return
        self._list_progress_seen = True
        self._loading.set_progress(
            loaded,
            total,
            format_playlist_list_progress(loaded, total, self.language),
        )

    def _handle_playlist_progress(
        self, token: int, loaded: int, total: Optional[int]
    ) -> None:
        if (
            token != self._playlist_token
            or self._screen != "loading"
            or self._loading is None
            or self._loading_phase != "playlist"
        ):
            return
        self._loading.set_progress(
            loaded,
            total,
            format_playlist_items_progress(loaded, total, self.language),
        )

    def _handle_playlists(
        self,
        token: int,
        playlists: Optional[List[PlaylistSummary]],
        error: Optional[str],
    ) -> None:
        if token != self._list_token:
            return
        if playlists is not None:
            self._playlists = playlists
            self._playlists_error = None
        else:
            self._playlists = None
            self._playlists_error = error
        if self._screen != "loading" or self._loading_phase != "list":
            return
        if playlists is not None:
            if not self._list_progress_seen and self._loading is not None:
                count = len(playlists)
                self._loading.set_progress(
                    count,
                    count,
                    format_playlist_list_progress(count, count, self.language),
                )
            # Build the grid under the loading overlay (loading stays visible),
            # then keep it for at least MIN_LIST_LOADING_MS.
            self._build_chooser_under_loading()
            elapsed_ms = (time.monotonic() - self._list_loading_started) * 1000.0
            remaining_ms = int(max(0.0, MIN_LIST_LOADING_MS - elapsed_ms))
            if remaining_ms > 0:
                self._screen_job = self.root.after(
                    remaining_ms, self._finish_list_loading
                )
            else:
                self._reveal_chooser()
        else:
            self._show_loading_error(
                error or tr("loading.list_error", self.language),
                retry=self._refresh_playlists,
                title=tr("loading.list_error_title", self.language),
            )

    def _finish_list_loading(self) -> None:
        self._screen_job = None
        if (
            self._screen != "loading"
            or self._loading_phase != "list"
            or self._chooser is None
        ):
            return
        self._reveal_chooser()

    def _handle_playlist_ready(
        self,
        token: int,
        playlist_id: str,
        name: str,
        track_availability: Optional[Dict[str, bool]] = None,
    ) -> None:
        if token != self._playlist_token:
            return
        if self._screen != "loading":
            return
        self._open_sort_app(
            playlist_id, name, track_availability=track_availability
        )

    def _handle_playlist_error(
        self, token: int, playlist_id: str, message: str
    ) -> None:
        if token != self._playlist_token:
            return
        if self._playlists is not None:
            back: Optional[Callable[[], None]] = self._return_to_chooser
            back_text = tr("loading.back", self.language)
        else:
            back = self._refresh_playlists
            back_text = tr("loading.refresh_list", self.language)
        self._show_loading_error(
            message,
            retry=self._retry_pending_open,
            back=back,
            back_text=back_text,
            title=tr("loading.playlist_error_title", self.language),
        )

    # -- screens ---------------------------------------------------------------

    def _destroy_screen_frames(self) -> None:
        if self._chooser is not None:
            try:
                self._chooser.destroy()
            except tk.TclError:
                pass
            self._chooser = None
        if self._loading is not None:
            try:
                self._loading.destroy()
            except tk.TclError:
                pass
            self._loading = None

    def _show_loading_screen(
        self,
        title: str,
        status: str,
        on_cancel: Optional[Callable[[], None]] = None,
    ) -> None:
        self._cancel_screen_job()
        self._destroy_screen_frames()
        self._loading = LoadingScreen(
            self.root,
            title=title,
            status=status,
            on_cancel=on_cancel,
            language=self.language,
        )
        # Full-window overlay: a new view can be built and laid out underneath
        # and only then removed (no empty flicker, F12).
        self._loading.place(x=0, y=0, relwidth=1, relheight=1)
        self._screen = "loading"

    def _show_list_loading(
        self,
        status: str,
        on_cancel: Optional[Callable[[], None]] = None,
    ) -> None:
        self._loading_phase = "list"
        self._list_loading_started = time.monotonic()
        self._list_progress_seen = False
        self._show_loading_screen(
            tr("loading.list_title", self.language), status, on_cancel=on_cancel
        )

    def _show_playlist_loading(
        self,
        name: Optional[str],
        total: Optional[int],
        on_cancel: Optional[Callable[[], None]] = None,
    ) -> None:
        self._loading_phase = "playlist"
        if self._loading is None or self._screen != "loading":
            self._show_loading_screen(
                format_playlist_loading_title(name, language=self.language),
                tr("loading.initial_playlist", self.language),
                on_cancel=on_cancel,
            )
        if self._loading is None:
            return
        title = format_playlist_loading_title(
            name,
            self._loading._title_font.measure,
            language=self.language,
        )
        self._loading.set_loading(
            title, tr("loading.initial_playlist", self.language), on_cancel=on_cancel
        )
        if total is None:
            self._loading.set_progress(
                0, None, tr("loading.initial_playlist", self.language)
            )
        else:
            self._loading.set_progress(
                0,
                total,
                format_playlist_items_progress(0, total, self.language),
            )

    def _show_cached_chooser_loading(self) -> None:
        """Playlist list loading screen when returning from cache (no API requests)."""
        self._playlist_token += 1
        self._pending_open = None
        self._show_list_loading("")
        self._loading_phase = "cached_list"
        total = len(self._playlists or [])
        self._loading.set_progress(
            total,
            total,
            format_playlist_list_progress(total, total, self.language),
        )
        # First let the loading screen draw, then build the grid
        # under the overlay and remove it after at least CACHED_LIST_LOADING_MS.
        self._screen_job = self.root.after(40, self._build_cached_chooser)

    def _build_cached_chooser(self) -> None:
        self._screen_job = None
        if self._screen != "loading" or self._loading_phase != "cached_list":
            return
        self._build_chooser_under_loading()
        elapsed_ms = (time.monotonic() - self._list_loading_started) * 1000.0
        remaining_ms = int(max(0.0, CACHED_LIST_LOADING_MS - elapsed_ms))
        if remaining_ms > 0:
            self._screen_job = self.root.after(
                remaining_ms, self._finish_cached_chooser
            )
        else:
            self._finish_cached_chooser()

    def _finish_cached_chooser(self) -> None:
        self._screen_job = None
        if (
            self._screen != "loading"
            or self._loading_phase != "cached_list"
            or self._chooser is None
        ):
            return
        self._reveal_chooser()

    def _show_loading_error(
        self,
        message: str,
        retry: Optional[Callable[[], None]] = None,
        back: Optional[Callable[[], None]] = None,
        back_text: Optional[str] = None,
        title: Optional[str] = None,
    ) -> None:
        back_text = back_text or tr("loading.back", self.language)
        title = title or tr("loading.error", self.language)
        if self._loading is None or self._screen != "loading":
            self._show_loading_screen(title, "")
        self._loading.show_error(
            message,
            on_retry=retry,
            on_back=back,
            back_text=back_text,
            title=title,
        )
        self._loading_phase = "error"
        self._screen = "loading"

    def _build_chooser_under_loading(self, notice: Optional[str] = None) -> None:
        """Build the playlist grid under the loading overlay (without removing it yet)."""
        if self._chooser is not None:
            try:
                self._chooser.destroy()
            except tk.TclError:
                pass
            self._chooser = None
        self.root.title(tr("app.chooser_title", self.language))
        chooser = PlaylistChooser(
            self.root,
            playlists=self._playlists or [],
            last_playlist_id=self.repo.get_last_playlist_id(),
            cover_cache=self.cover_cache,
            on_select=self._on_playlist_selected,
            on_refresh=self._refresh_playlists,
            image_cache=self._chooser_images,
            notice=notice,
            presorted=self._chooser_presorted,
            on_presorted_change=self._on_presorted_change,
            language=self.language,
            on_language_change=self._set_language,
            group_duplicates_by_name=self._chooser_group_duplicates,
            on_group_duplicates_change=self._on_group_duplicates_change,
            remove_missing=self._chooser_remove_missing,
            on_remove_missing_change=self._on_remove_missing_change,
            tooltips_enabled=self.tooltips_enabled,
            on_tooltips_enabled_change=self._set_tooltips_enabled,
        )
        self._chooser = chooser
        chooser.pack(fill="both", expand=True)
        loading = self._loading
        if loading is not None:
            # Lift the overlay and lay out the grid underneath it; loading stays visible
            # until the new view is ready (no empty flicker, F12).
            try:
                loading.lift()
                self.root.update_idletasks()
            except tk.TclError:
                pass

    def _reveal_chooser(self) -> None:
        """Remove the loading overlay and reveal the ready playlist grid."""
        if self._chooser is None:
            return
        loading = self._loading
        if loading is not None:
            try:
                loading.destroy()
            except tk.TclError:
                pass
            if self._loading is loading:
                self._loading = None
        self._loading_phase = "none"
        self._screen = "chooser"

    def _open_sort_app(
        self,
        playlist_id: str,
        name: str,
        track_availability: Optional[Dict[str, bool]] = None,
    ) -> None:
        loading = self._loading
        try:
            session = SortSession(
                self.repo,
                playlist_id,
                elo_config=self.elo_config,
                group_duplicates_by_name=getattr(
                    self, "_active_group_duplicates", True
                ),
            )
            playback = PlaybackController(self.service, self.repo, playlist_id)
            publisher = Publisher(
                self.service,
                self.repo,
                playlist_id,
                initial_rating=self.elo_config.initial_rating,
                match_duplicates_by_name=getattr(
                    self, "_active_group_duplicates", True
                ),
                remove_missing=getattr(self, "_active_remove_missing", False),
            )
            sort_app = SortView(
                self.root,
                session=session,
                playlist_name=name,
                cover_cache=self.cover_cache,
                playback=playback,
                publisher=publisher,
                img_size=self.img_size,
                backup_dir=self.backup_dir,
                on_back=self._back_to_chooser,
                manage_window=False,
                language=self.language,
                on_language_change=self._set_language,
                track_availability=track_availability,
                tooltips_enabled=self.tooltips_enabled,
                on_tooltips_enabled_change=self._set_tooltips_enabled,
            )
            self._sort_app = sort_app
            if loading is not None:
                # The sorting view is built under the loading overlay.
                loading.lift()
                self.root.update_idletasks()
                loading.destroy()
                if self._loading is loading:
                    self._loading = None
        except Exception as exc:
            self._sort_app = None
            if loading is not None:
                for child in list(self.root.winfo_children()):
                    if child is loading:
                        continue
                    try:
                        child.destroy()
                    except tk.TclError:
                        pass
                self._screen = "loading"
                self._show_loading_error(
                    tr("loading.prepare_sort_error", self.language, detail=exc),
                    retry=self._retry_pending_open,
                    back=self._return_to_chooser,
                    title=tr("loading.playlist_error_title", self.language),
                )
            else:
                self._show_loading_screen(
                    tr("loading.playlist_error_title", self.language), ""
                )
                self._show_loading_error(
                    tr("loading.prepare_sort_error", self.language, detail=exc),
                    retry=self._retry_pending_open,
                    back=self._return_to_chooser,
                    title=tr("loading.playlist_error_title", self.language),
                )
            return
        self._screen = "sort"
        self._loading_phase = "none"

    def _back_to_chooser(self) -> None:
        if self._sort_app is None:
            return
        try:
            self._sort_app.shutdown()
        finally:
            self._sort_app = None
        self.repo.set_auto_open_playlist_id(None)
        self._return_to_chooser()

    # -- closing ---------------------------------------------------------------

    def _on_close(self) -> None:
        if self._sort_app is not None and self._sort_app._publishing:
            self._sort_app._on_close()
            return
        if self._sort_app is not None:
            try:
                self._sort_app.shutdown()
            except tk.TclError:
                pass
            self._sort_app = None
        self._cancel_screen_job()
        self._destroy_screen_frames()
        if self._poll_job is not None:
            try:
                self.root.after_cancel(self._poll_job)
            except tk.TclError:
                pass
            self._poll_job = None
        try:
            self.root.destroy()
        except tk.TclError:
            pass

    def _format_error(self, exc: Exception, what_key: str) -> str:
        if isinstance(exc, SpotifyException):
            return fetch_error_text(
                int(getattr(exc, "http_status", 0) or 0),
                str(getattr(exc, "msg", "") or ""),
                self.language,
            )
        return tr(
            "error.fetch_list",
            self.language,
            what=tr(what_key, self.language),
            detail=exc,
        )
