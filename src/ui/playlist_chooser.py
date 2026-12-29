"""Playlist selection view (F11) and loading screen (F12 - basic version)."""

import queue
import threading
import tkinter as tk
import tkinter.font as tkfont
from pathlib import Path
from tkinter import ttk
from typing import Callable, Dict, List, Optional

from PIL import Image, ImageDraw, ImageOps, ImageTk

from covers import CoverCache
from models import PlaylistSummary
from ui.branding import SpotifyLink
from ui.copyable_text import CopyableText
from ui.language_toggle import LanguageToggle
from ui.resize import RESIZE_DEBOUNCE_MS, primary_mouse_button_down
from ui.shortcuts import (
    SEARCH_NEXT_DISPLAY,
    SEARCH_NEXT_SEQUENCE,
    SEARCH_PREVIOUS_DISPLAY,
    SEARCH_PREVIOUS_SEQUENCE,
)
from ui.sort_view import (
    ACCENT,
    ACCENT_ACTIVE,
    ACCENT_PRESSED,
    BASE_BG,
    CARD_BG,
    CARD_BORDER,
    FONT_META,
    FONT_SMALL,
    FONT_SUBTITLE,
    FONT_TITLE,
    LOSS,
    MUTED,
    TEXT,
    WARN,
    fit_title_lines,
    normalize_search_text,
    search_word_left_boundary,
    search_word_right_boundary,
)
from ui.tooltip import TooltipManager, TooltipToggle, make_help_button
from ui.translations import normalize_language, tr

COVER_SIZE = 64
GRID_COLUMNS = 3
GRID_PAD = 8
NAME_FONT = ("Segoe UI", 11, "bold")
# F22: subtle background of a playlist card matched by search.
CARD_SEARCH_BG = "#2a4033"
# F26: trailing debounce of the card layout on window resize (120 ms,
# so slower Tk relayout does not fire mid-drag).
CHOOSER_RESIZE_DELAY_MS = RESIZE_DEBOUNCE_MS


def format_track_count(count: Optional[int], language: str = "pl") -> str:
    """Format the number of playlist tracks in the selected language."""
    language = normalize_language(language)
    if count is None:
        return tr("playlist.count_unknown", language)
    value = int(count)
    if value == 1:
        key = "playlist.count_one"
    elif language == "pl" and value % 10 in (2, 3, 4) and value % 100 not in (12, 13, 14):
        key = "playlist.count_few"
    else:
        key = "playlist.count_many"
    return tr(key, language, count=value)


def format_playlist_meta(summary: PlaylistSummary, language: str = "pl") -> str:
    """Format the track count and owner line for a playlist card."""
    count_text = format_track_count(summary.track_count, language)
    if summary.owner:
        return f"{count_text} • {summary.owner}"
    return count_text


def playlist_search_name(summary: PlaylistSummary) -> str:
    """F22: the only playlist search text is its name (or ID)."""
    return normalize_search_text(summary.name or summary.playlist_id or "")


def format_playlist_list_progress(
    loaded: int, total: Optional[int], language: str = "pl"
) -> str:
    """Playlist list loading progress text (F12)."""
    if total is None:
        return tr("loading.list_progress_unknown", language, loaded=loaded)
    return tr("loading.list_progress", language, loaded=loaded, total=total)


def format_playlist_items_progress(
    loaded: int, total: Optional[int], language: str = "pl"
) -> str:
    """Progress text for loading tracks of the selected playlist (F12)."""
    if total is None:
        return tr("loading.track_progress_unknown", language, loaded=loaded)
    return tr("loading.track_progress", language, loaded=loaded, total=total)


def format_playlist_loading_title(
    name: Optional[str],
    measure: Optional[Callable[[str], int]] = None,
    max_width: int = 780,
    language: str = "pl",
) -> str:
    """Playlist loading screen title with optional name shortening."""
    base = (
        tr("loading.playlist_title", language, name=name)
        if name
        else tr("loading.playlist_title_empty", language)
    )
    if measure is None:
        return base
    return fit_title_lines(base, max_width, measure, max_lines=1, ellipsis="…")


def configure_chooser_styles(root) -> None:
    """ttk styles needed by the playlist selection view and loading screen."""
    style = ttk.Style(root)
    try:
        style.theme_use("clam")
    except tk.TclError:
        pass
    style.configure(
        "Choose.TButton",
        font=("Segoe UI", 10, "bold"),
        padding=(14, 7),
        background=ACCENT,
        foreground="#000000",
        borderwidth=0,
        focuscolor=ACCENT,
    )
    style.map(
        "Choose.TButton",
        background=[
            ("disabled", "#343434"),
            ("pressed", ACCENT_PRESSED),
            ("active", ACCENT_ACTIVE),
        ],
        foreground=[("disabled", "#777777")],
    )
    style.configure(
        "Back.TButton",
        font=("Segoe UI", 9, "bold"),
        padding=(10, 5),
        background="#2b2b2b",
        foreground=TEXT,
        borderwidth=0,
        focuscolor="#2b2b2b",
    )
    style.map(
        "Back.TButton",
        background=[
            ("disabled", "#232323"),
            ("pressed", "#3d3d3d"),
            ("active", "#363636"),
        ],
        foreground=[("disabled", "#666666")],
    )
    style.configure(
        "Loading.Horizontal.TProgressbar",
        troughcolor="#2a2a2a",
        background=ACCENT,
        bordercolor="#2a2a2a",
        lightcolor=ACCENT,
        darkcolor=ACCENT,
        thickness=8,
    )


class PlaylistChooser(tk.Frame):
    """Scrollable 3-column grid of playlist cards with shared F9 checkbox."""

    def __init__(
        self,
        parent,
        playlists: List[PlaylistSummary],
        last_playlist_id: Optional[str],
        cover_cache: Optional[CoverCache],
        on_select: Callable[[str, bool, bool, bool], None],
        on_refresh: Optional[Callable[[], None]] = None,
        image_cache: Optional[Dict[str, ImageTk.PhotoImage]] = None,
        notice: Optional[str] = None,
        presorted: bool = False,
        on_presorted_change: Optional[Callable[[bool], None]] = None,
        language: str = "en",
        on_language_change: Optional[Callable[[str], None]] = None,
        group_duplicates_by_name: bool = True,
        on_group_duplicates_change: Optional[Callable[[bool], None]] = None,
        remove_missing: bool = False,
        on_remove_missing_change: Optional[Callable[[bool], None]] = None,
        tooltips_enabled: bool = True,
        on_tooltips_enabled_change: Optional[Callable[[bool], None]] = None,
    ):
        """Store dependencies and options, then build the chooser UI."""
        super().__init__(parent, bg=BASE_BG)
        configure_chooser_styles(self.winfo_toplevel())
        self.playlists = list(playlists)
        self.last_playlist_id = last_playlist_id
        self.cover_cache = cover_cache
        self._on_select = on_select
        self._on_refresh = on_refresh
        self._on_presorted_change = on_presorted_change
        self._on_group_duplicates_change = on_group_duplicates_change
        self._on_remove_missing_change = on_remove_missing_change
        self.language = normalize_language(language)
        self._on_language_change = on_language_change
        self._tooltips_enabled = bool(tooltips_enabled)
        self._on_tooltips_enabled_change = on_tooltips_enabled_change
        self._images: Dict[str, ImageTk.PhotoImage] = (
            image_cache if image_cache is not None else {}
        )
        self.cards: Dict[str, dict] = {}
        self._cover_labels: Dict[str, List[tk.Label]] = {}
        self._cover_queue: "queue.Queue" = queue.Queue()
        self._cover_results: "queue.Queue" = queue.Queue()
        self._cover_fetching = False
        self._requested_urls = set()
        self._failed_urls = set()
        self._poll_job: Optional[str] = None
        self._resize_job: Optional[str] = None
        self._pending_canvas_width: Optional[int] = None
        self._pending_canvas_height: Optional[int] = None
        self._name_wrap_px = -1
        self._search_placeholder_active = False
        self._search_query: Optional[str] = None
        self._search_match_id: Optional[str] = None
        self._search_no_results = False
        self._root_click_bound = False
        self._root_escape_bound = False
        # Note: do not use the name `_root` - it would shadow tk.Misc._root().
        self._toplevel = self.winfo_toplevel()
        self._tooltips = TooltipManager(
            self._toplevel, enabled=self._tooltips_enabled
        )
        self._placeholder = self._make_placeholder()
        self.presorted_var = tk.BooleanVar(master=self, value=bool(presorted))
        self.group_duplicates_var = tk.BooleanVar(
            master=self, value=bool(group_duplicates_by_name)
        )
        self.remove_missing_var = tk.BooleanVar(
            master=self, value=bool(remove_missing)
        )
        self._name_font = tkfont.Font(
            root=self.winfo_toplevel(), font=NAME_FONT
        )
        self._meta_font = tkfont.Font(
            root=self.winfo_toplevel(), font=FONT_META
        )

        self._build(notice)
        self._start_cover_poll()

    # -- view construction --------------------------------------------------

    def _build(self, notice: Optional[str]) -> None:
        header = tk.Frame(self, bg=BASE_BG)
        header.pack(side="top", fill="x", padx=28, pady=(18, 6))
        left = tk.Frame(header, bg=BASE_BG)
        left.pack(side="left")
        self.heading_label = tk.Label(
            left,
            text=tr("chooser.heading", self.language),
            font=FONT_TITLE,
            fg=TEXT,
            bg=BASE_BG,
            anchor="w",
        )
        self.heading_label.pack(side="top", anchor="w")
        self.subtitle_label = tk.Label(
            left,
            text=tr("chooser.subtitle", self.language),
            font=FONT_SUBTITLE,
            fg=MUTED,
            bg=BASE_BG,
            anchor="w",
        )
        self.subtitle_label.pack(side="top", anchor="w", pady=(2, 0))
        # F24: Spotify attribution close to the "Your playlists" heading.
        self.spotify_link = SpotifyLink(header, background=BASE_BG, playlist_id=None)
        self.spotify_link.pack(side="left", anchor="center", padx=(24, 0))
        self.language_toggle = LanguageToggle(
            header, self.language, self._language_selected
        )
        self.language_toggle.pack(side="right", anchor="ne", padx=(10, 0))
        self.tooltips_toggle = TooltipToggle(
            header,
            self._tooltips_enabled,
            self._tooltips_selected,
            self.language,
            bg=BASE_BG,
        )
        self.tooltips_toggle.pack(side="right", anchor="ne", padx=(8, 0))
        if self._on_refresh is not None:
            self.refresh_button = ttk.Button(
                header,
                text=tr("chooser.refresh", self.language),
                style="Back.TButton",
                command=self._on_refresh,
            )
            self.refresh_button.pack(side="right", anchor="ne", padx=(8, 0))

        # F20: option checkboxes on one horizontal line with the search field on the right.
        options = tk.Frame(self, bg=BASE_BG)
        options.pack(side="top", fill="x", padx=28, pady=(4, 4))
        options_row = tk.Frame(options, bg=BASE_BG)
        options_row.pack(side="top", fill="x")
        self._build_options_row(options_row)

        if notice:
            self.notice_label = tk.Label(
                self,
                text=notice,
                font=FONT_SMALL,
                fg=WARN,
                bg=BASE_BG,
                anchor="w",
                justify="left",
                wraplength=1200,
            )
            self.notice_label.pack(side="top", fill="x", padx=28, pady=(2, 0))

        divider = tk.Frame(self, bg=CARD_BORDER, height=1)
        divider.pack(side="top", fill="x", padx=20, pady=(4, 2))

        body = tk.Frame(self, bg=BASE_BG)
        body.pack(side="top", fill="both", expand=True, padx=20, pady=(2, 16))
        self.canvas = tk.Canvas(
            body,
            bg=BASE_BG,
            highlightthickness=0,
            bd=0,
        )
        self.scrollbar = ttk.Scrollbar(
            body, orient="vertical", command=self.canvas.yview
        )
        self.canvas.configure(yscrollcommand=self.scrollbar.set)
        self.canvas.pack(side="left", fill="both", expand=True)
        self.scrollbar.pack(side="right", fill="y")

        self.grid_frame = tk.Frame(self.canvas, bg=BASE_BG)
        for column in range(GRID_COLUMNS):
            self.grid_frame.grid_columnconfigure(
                column, weight=1, uniform="playlist_cards"
            )
        self._window_id = self.canvas.create_window(
            (0, 0), window=self.grid_frame, anchor="nw"
        )
        self.grid_frame.bind("<Configure>", self._on_inner_configure)
        self.canvas.bind("<Configure>", self._on_canvas_configure)
        self._bind_wheel(self.canvas)

        if not self.playlists:
            self.empty_label = tk.Label(
                self.grid_frame,
                text=tr("chooser.empty", self.language),
                font=FONT_SUBTITLE,
                fg=MUTED,
                bg=BASE_BG,
            )
            self.empty_label.grid(row=0, column=0, columnspan=GRID_COLUMNS, pady=48)
        else:
            for index, summary in enumerate(self.playlists):
                self._make_card(summary, index)

        self._wrap_names(1200)
        self.after_idle(self._update_scrollregion)

    def _build_options_row(self, parent) -> None:
        """F20: three checkboxes with "?" on one line; search field on the right."""
        self._build_search_bar(parent)
        self.presorted_checkbox, self.presorted_help = self._add_option(
            parent,
            "chooser.presorted",
            "chooser.presorted_help",
            self.presorted_var,
            self._on_presorted_toggled,
        )
        self.group_duplicates_checkbox, self.group_duplicates_help = (
            self._add_option(
                parent,
                "chooser.group_duplicates",
                "chooser.group_duplicates_help",
                self.group_duplicates_var,
                self._on_group_duplicates_toggled,
            )
        )
        self.remove_missing_checkbox, self.remove_missing_help = (
            self._add_option(
                parent,
                "chooser.remove_missing",
                "chooser.remove_missing_help",
                self.remove_missing_var,
                self._on_remove_missing_toggled,
            )
        )

    def _build_search_bar(self, parent) -> None:
        """F22/F20: playlist search field on the right side of the options row."""
        self._search_placeholder_active = True
        self.search_var = tk.StringVar(
            master=self,
            value=tr("chooser.search_placeholder", self.language),
        )
        self.search_entry = tk.Entry(
            parent,
            textvariable=self.search_var,
            font=FONT_SMALL,
            fg=MUTED,
            bg="#222222",
            insertbackground=TEXT,
            relief="flat",
            highlightthickness=1,
            highlightbackground=CARD_BORDER,
            highlightcolor=ACCENT,
            width=22,
        )
        self.search_entry.pack(side="right", anchor="e", padx=(16, 0))
        self.search_var.trace_add("write", self._on_search_text_changed)
        self.search_entry.bind("<FocusIn>", self._on_search_focus_in)
        self.search_entry.bind("<FocusOut>", self._on_search_focus_out)
        self.search_entry.bind(SEARCH_NEXT_SEQUENCE, self._on_search_enter)
        self.search_entry.bind(
            SEARCH_PREVIOUS_SEQUENCE, self._on_search_shift_enter
        )
        self.search_entry.bind("<Escape>", self._on_search_escape)
        self.search_entry.bind(
            "<Control-BackSpace>", self._on_search_delete_word_left
        )
        self.search_entry.bind("<Control-Delete>", self._on_search_delete_word_right)
        self._tooltips.register_hover(
            self.search_entry,
            lambda: tr(
                "search.tooltip",
                self.language,
                next=SEARCH_NEXT_DISPLAY,
                previous=SEARCH_PREVIOUS_DISPLAY,
            ),
            can_show=lambda: not self._search_entry_has_focus(),
        )
        if self._toplevel is not None:
            try:
                self._toplevel.bind("<Button-1>", self._on_root_click, add="+")
                self._root_click_bound = True
            except (AttributeError, tk.TclError):
                pass
            try:
                self._toplevel.bind("<Escape>", self._on_root_escape, add="+")
                self._root_escape_bound = True
            except (AttributeError, tk.TclError):
                pass

    def _add_option(
        self,
        parent,
        text_key: str,
        help_key: str,
        variable: tk.BooleanVar,
        command: Callable[[], None],
    ):
        group = tk.Frame(parent, bg=BASE_BG)
        group.pack(side="left", anchor="w", padx=(0, 16))
        checkbox = tk.Checkbutton(
            group,
            text=tr(text_key, self.language),
            variable=variable,
            command=command,
            font=("Segoe UI", 10, "bold"),
            fg=TEXT,
            bg=BASE_BG,
            activeforeground=TEXT,
            activebackground=BASE_BG,
            selectcolor="#2b2b2b",
            highlightthickness=0,
            bd=0,
            padx=0,
        )
        checkbox.pack(side="left")
        help_button = make_help_button(
            group,
            self._tooltips,
            lambda key=help_key: tr(key, self.language),
            bg=BASE_BG,
        )
        help_button.pack(side="left", padx=(2, 0))
        return checkbox, help_button

    def _make_card(self, summary: PlaylistSummary, index: int) -> None:
        highlighted = summary.playlist_id == self.last_playlist_id
        border = ACCENT if highlighted else CARD_BORDER
        frame = tk.Frame(
            self.grid_frame,
            bg=CARD_BG,
            highlightbackground=border,
            highlightcolor=border,
            highlightthickness=2,
            bd=0,
            padx=12,
            pady=10,
        )
        row, column = divmod(index, GRID_COLUMNS)
        frame.grid(
            row=row,
            column=column,
            sticky="nsew",
            padx=GRID_PAD,
            pady=GRID_PAD,
        )
        frame.grid_columnconfigure(1, weight=1)

        cover = tk.Label(frame, bg=CARD_BG, bd=0)
        cover.grid(row=0, column=0, rowspan=2, sticky="w", padx=(0, 12))
        self._attach_cover(cover, summary.image_url)

        name = CopyableText(
            frame,
            text="",
            font=self._name_font,
            fg=TEXT,
            bg=CARD_BG,
            height=2,
            width=28,
            wrap="word",
            justify="left",
            takefocus=1,
        )
        name.grid(row=0, column=1, sticky="new")

        meta = tk.Label(
            frame,
            text=format_playlist_meta(summary, self.language),
            font=FONT_META,
            fg=MUTED,
            bg=CARD_BG,
            anchor="w",
            justify="left",
        )
        meta.grid(row=1, column=1, sticky="w", pady=(2, 0))

        button = ttk.Button(
            frame,
            text=tr("chooser.select", self.language),
            style="Choose.TButton",
            command=lambda pid=summary.playlist_id: self._select(pid),
        )
        button.grid(row=0, column=2, rowspan=2, padx=(12, 0))

        self.cards[summary.playlist_id] = {
            "frame": frame,
            "cover": cover,
            "name": name,
            "meta": meta,
            "button": button,
            "raw_name": summary.name or summary.playlist_id,
            "raw_meta": format_playlist_meta(summary, self.language),
            "summary": summary,
        }
        for widget in (frame, cover, name, meta):
            self._bind_wheel(widget)

    def _on_presorted_toggled(self) -> None:
        if self._on_presorted_change is not None:
            self._on_presorted_change(bool(self.presorted_var.get()))

    def _on_group_duplicates_toggled(self) -> None:
        if self._on_group_duplicates_change is not None:
            self._on_group_duplicates_change(
                bool(self.group_duplicates_var.get())
            )

    def _on_remove_missing_toggled(self) -> None:
        if self._on_remove_missing_change is not None:
            self._on_remove_missing_change(bool(self.remove_missing_var.get()))

    def _select(self, playlist_id: str) -> None:
        self._on_select(
            playlist_id,
            bool(self.presorted_var.get()),
            bool(self.group_duplicates_var.get()),
            bool(self.remove_missing_var.get()),
        )

    def update_highlight(self, playlist_id: Optional[str]) -> None:
        """Set the highlighted playlist ID and refresh card frames."""
        self.last_playlist_id = playlist_id
        self._refresh_card_highlights()

    def _language_selected(self, language: str) -> None:
        if self._on_language_change is not None:
            self._on_language_change(language)
        else:
            self.set_language(language)

    def _tooltips_selected(self, enabled: bool) -> None:
        if self._on_tooltips_enabled_change is not None:
            self._on_tooltips_enabled_change(bool(enabled))
        else:
            self.set_tooltips_enabled(bool(enabled))

    def set_tooltips_enabled(self, enabled: bool) -> None:
        """Enable or disable hover tooltips in this view."""
        enabled = bool(enabled)
        self._tooltips_enabled = enabled
        if hasattr(self, "tooltips_toggle"):
            self.tooltips_toggle.set_value(enabled)
        tooltips = getattr(self, "_tooltips", None)
        if tooltips is not None:
            tooltips.set_enabled(enabled)

    def set_language(self, language: str) -> None:
        """Apply a language to all chooser texts and controls."""
        self.language = normalize_language(language)
        self.language_toggle.set_language(self.language)
        if hasattr(self, "tooltips_toggle"):
            self.tooltips_toggle.set_language(self.language)
        self.heading_label.configure(text=tr("chooser.heading", self.language))
        self.subtitle_label.configure(text=tr("chooser.subtitle", self.language))
        if hasattr(self, "refresh_button"):
            self.refresh_button.configure(text=tr("chooser.refresh", self.language))
        self.presorted_checkbox.configure(text=tr("chooser.presorted", self.language))
        self.group_duplicates_checkbox.configure(
            text=tr("chooser.group_duplicates", self.language)
        )
        self.remove_missing_checkbox.configure(
            text=tr("chooser.remove_missing", self.language)
        )
        tooltips = getattr(self, "_tooltips", None)
        if tooltips is not None:
            tooltips.refresh_language()
        if hasattr(self, "empty_label"):
            self.empty_label.configure(text=tr("chooser.empty", self.language))
        if hasattr(self, "search_entry") and getattr(
            self, "_search_placeholder_active", False
        ):
            self.search_var.set(tr("chooser.search_placeholder", self.language))
        for card in self.cards.values():
            card["raw_meta"] = format_playlist_meta(card["summary"], self.language)
            card["button"].configure(text=tr("chooser.select", self.language))
        self._name_wrap_px = -1
        self._wrap_names(max(1, self.canvas.winfo_width()))

    # -- F22: playlist search -------------------------------------------------

    def _on_search_focus_in(self, _event=None) -> None:
        tooltips = getattr(self, "_tooltips", None)
        if tooltips is not None:
            tooltips.hide_hover()
        if not getattr(self, "_search_placeholder_active", False):
            return
        self._search_placeholder_active = False
        try:
            self.search_var.set("")
            self.search_entry.configure(fg=TEXT)
        except (AttributeError, tk.TclError):
            pass

    def _on_search_focus_out(self, _event=None) -> None:
        try:
            if self.search_var.get():
                return
            self._search_placeholder_active = True
            self._set_search_no_results(False)
            self.search_var.set(tr("chooser.search_placeholder", self.language))
            self.search_entry.configure(fg=MUTED)
        except (AttributeError, tk.TclError):
            pass

    def _set_search_no_results(self, active: bool) -> None:
        """F22: red search field border when Enter finds no playlists."""
        active = bool(active)
        if getattr(self, "_search_no_results", False) == active:
            return
        self._search_no_results = active
        entry = getattr(self, "search_entry", None)
        if entry is None:
            return
        try:
            entry.configure(
                highlightcolor=LOSS if active else ACCENT,
                highlightbackground=LOSS if active else CARD_BORDER,
            )
        except (AttributeError, tk.TclError):
            pass

    def _search_matching_ids(self, query: str) -> List[str]:
        needle = normalize_search_text(query)
        if not needle:
            return []
        return [
            summary.playlist_id
            for summary in self.playlists
            if needle in playlist_search_name(summary)
        ]

    def _refresh_card_highlights(self) -> None:
        match_id = getattr(self, "_search_match_id", None)
        last_id = getattr(self, "last_playlist_id", None)
        for pid, card in self.cards.items():
            border = ACCENT if pid == last_id else CARD_BORDER
            bg = CARD_SEARCH_BG if pid == match_id else CARD_BG
            frame = card.get("frame")
            if frame is not None:
                frame.configure(
                    bg=bg,
                    highlightbackground=border,
                    highlightcolor=border,
                )
            for key in ("cover", "name", "meta"):
                widget = card.get(key)
                if widget is not None:
                    try:
                        widget.configure(bg=bg)
                    except (AttributeError, tk.TclError):
                        pass

    def _on_search_text_changed(self, *_args) -> None:
        if getattr(self, "_search_placeholder_active", False):
            return
        active_query = getattr(self, "_search_query", None)
        has_match = getattr(self, "_search_match_id", None) is not None
        no_results = getattr(self, "_search_no_results", False)
        if active_query is None and not has_match and not no_results:
            return
        try:
            value = self.search_var.get()
        except (AttributeError, tk.TclError):
            return
        if normalize_search_text(value) == (active_query or ""):
            return
        self._search_query = None
        self._search_match_id = None
        self._set_search_no_results(False)
        if has_match:
            self._refresh_card_highlights()

    def _on_search_enter(self, _event=None) -> str:
        return self._navigate_search(backward=False)

    def _on_search_shift_enter(self, _event=None) -> str:
        return self._navigate_search(backward=True)

    def _navigate_search(self, *, backward: bool) -> str:
        if getattr(self, "_search_placeholder_active", False):
            return "break"
        query = normalize_search_text(self.search_var.get())
        previous_query = getattr(self, "_search_query", None)
        previous_match = getattr(self, "_search_match_id", None)
        if not query:
            self._search_query = None
            self._search_match_id = None
            self._set_search_no_results(False)
            if previous_match is not None:
                self._refresh_card_highlights()
            return "break"

        matches = self._search_matching_ids(query)
        if not matches:
            self._search_query = query
            self._search_match_id = None
            self._set_search_no_results(True)
            if previous_match is not None:
                self._refresh_card_highlights()
            return "break"

        if previous_query == query and previous_match in matches:
            step = -1 if backward else 1
            next_position = (matches.index(previous_match) + step) % len(matches)
        else:
            next_position = len(matches) - 1 if backward else 0
        chosen_id = matches[next_position]
        self._search_query = query
        self._search_match_id = chosen_id
        self._set_search_no_results(False)
        self._refresh_card_highlights()
        self._scroll_to_playlist(chosen_id)
        return "break"

    def _scroll_to_playlist(self, playlist_id: str) -> None:
        card = self.cards.get(playlist_id)
        frame = card.get("frame") if card else None
        if frame is None:
            return
        try:
            view_height = max(1, int(self.canvas.winfo_height()))
            content_height = max(1, int(self.grid_frame.winfo_reqheight()))
            row_top = int(frame.winfo_y())
            row_height = max(1, int(frame.winfo_height()))
        except (AttributeError, TypeError, ValueError, tk.TclError):
            return
        if content_height <= view_height:
            self.canvas.yview_moveto(0.0)
            return
        row_center = row_top + row_height / 2.0
        top_pixel = row_center - view_height / 2.0
        top_pixel = max(0.0, min(top_pixel, content_height - view_height))
        region_height = max(content_height, view_height)
        self.canvas.yview_moveto(top_pixel / region_height)

    def _blur_search_entry(self, target=None) -> bool:
        """F22: remove focus from the search field (Esc or click outside)."""
        if getattr(self, "search_entry", None) is None:
            return False
        candidates = []
        if target is not None and not self._is_search_entry_widget(target):
            candidates.append(target)
        for name in ("canvas", "grid_frame"):
            widget = getattr(self, name, None)
            if widget is not None and widget not in candidates:
                candidates.append(widget)
        root = getattr(self, "_toplevel", None)
        if root is not None and root not in candidates:
            candidates.append(root)
        for widget in candidates:
            try:
                widget.focus_set()
            except (AttributeError, tk.TclError):
                continue
            return True
        return False

    def _is_search_entry_widget(self, widget) -> bool:
        entry = getattr(self, "search_entry", None)
        if widget is None or entry is None:
            return False
        if widget is entry:
            return True
        entry_path = getattr(entry, "_w", None)
        widget_path = getattr(widget, "_w", None)
        return (
            entry_path is not None
            and widget_path is not None
            and str(entry_path) == str(widget_path)
        )

    def _on_search_escape(self, _event=None) -> str:
        tooltips = getattr(self, "_tooltips", None)
        if tooltips is not None:
            tooltips.handle_escape()
        self._blur_search_entry()
        return "break"

    def _on_root_escape(self, _event=None) -> None:
        tooltips = getattr(self, "_tooltips", None)
        if tooltips is not None:
            tooltips.handle_escape()
        return None

    def _on_root_click(self, event) -> None:
        """F22: click outside the search field removes its focus; F20 closes tooltips."""
        tooltips = getattr(self, "_tooltips", None)
        if tooltips is not None:
            tooltips.handle_root_click(event)
        if not getattr(self, "search_entry", None):
            return None
        widget = getattr(event, "widget", None)
        if self._is_search_entry_widget(widget):
            return None
        if not self._search_entry_has_focus():
            return None
        self._blur_search_entry(target=widget)
        return None

    def _search_selection_present(self, entry) -> bool:
        try:
            return bool(entry.selection_present())
        except (AttributeError, TypeError, tk.TclError):
            return False

    def _delete_search_selection(self, entry) -> bool:
        if not self._search_selection_present(entry):
            return False
        try:
            start = int(entry.index("sel.first"))
            end = int(entry.index("sel.last"))
            entry.delete(start, end)
            entry.icursor(start)
            return True
        except (AttributeError, TypeError, ValueError, tk.TclError):
            return False

    def _delete_search_word(self, direction: str) -> str:
        if getattr(self, "_search_placeholder_active", False):
            return "break"
        entry = getattr(self, "search_entry", None)
        if entry is None:
            return "break"
        try:
            if self._delete_search_selection(entry):
                return "break"
            text = entry.get()
            cursor = max(0, min(int(entry.index("insert")), len(text)))
            if direction == "left":
                start = search_word_left_boundary(text, cursor)
                if start < cursor:
                    entry.delete(start, cursor)
                    entry.icursor(start)
            else:
                end = search_word_right_boundary(text, cursor)
                if end > cursor:
                    entry.delete(cursor, end)
                    entry.icursor(cursor)
        except (AttributeError, TypeError, ValueError, tk.TclError):
            pass
        return "break"

    def _on_search_delete_word_left(self, _event=None) -> str:
        return self._delete_search_word("left")

    def _on_search_delete_word_right(self, _event=None) -> str:
        return self._delete_search_word("right")

    def _search_entry_has_focus(self) -> bool:
        entry = getattr(self, "search_entry", None)
        root = getattr(self, "_toplevel", None)
        if root is None:
            try:
                root = self.winfo_toplevel()
            except (AttributeError, tk.TclError):
                return False
        if entry is None or root is None:
            return False
        try:
            focused = root.focus_get()
        except (AttributeError, KeyError, tk.TclError):
            try:
                focused = root.tk.call("focus")
            except (AttributeError, tk.TclError):
                return False
        if focused is entry:
            return True
        entry_path = getattr(entry, "_w", None)
        return (
            focused not in (None, "")
            and entry_path is not None
            and str(focused) == str(entry_path)
        )

    # -- scrolling and size ----------------------------------------------------

    def _bind_wheel(self, widget) -> None:
        widget.bind("<MouseWheel>", self._on_mousewheel)
        widget.bind("<Button-4>", lambda _e: self._scroll(-3))
        widget.bind("<Button-5>", lambda _e: self._scroll(3))

    def _on_mousewheel(self, event) -> str:
        if event.delta:
            self._scroll(-3 if event.delta > 0 else 3)
        return "break"

    def _scroll(self, units: int) -> str:
        canvas = self.canvas
        top, bottom = canvas.yview()
        if (units < 0 and top <= 1e-9) or (units > 0 and bottom >= 1.0 - 1e-9):
            return "break"
        canvas.yview_scroll(units, "units")
        return "break"

    def _update_scrollregion(self, view_height: Optional[int] = None) -> None:
        try:
            canvas = self.canvas
            if not canvas.winfo_exists():
                return
            if view_height is None:
                view_height = canvas.winfo_height()
            view_height = max(1, int(view_height))
            width = max(1, int(canvas.winfo_width()))
            content = int(self.grid_frame.winfo_reqheight())
            canvas.configure(
                scrollregion=(0, 0, width, max(content, view_height))
            )
            if content <= view_height:
                canvas.yview_moveto(0.0)
        except tk.TclError:
            pass

    def _on_inner_configure(self, _event=None) -> None:
        self._update_scrollregion()

    def _on_canvas_configure(self, event) -> None:
        self._pending_canvas_width = max(1, int(event.width))
        self._pending_canvas_height = max(1, int(event.height))
        self._schedule_resize_layout()

    def _schedule_resize_layout(self) -> None:
        # Trailing debounce: every <Configure> resets the timer, so the card
        # layout (canvas window width, wrapping, scrollregion) is
        # recalculated once after dragging ends.
        job = self._resize_job
        if job is not None:
            self._resize_job = None
            try:
                self.after_cancel(job)
            except (AttributeError, tk.TclError):
                pass
        try:
            self._resize_job = self.after(
                CHOOSER_RESIZE_DELAY_MS, self._on_resize_timer
            )
        except tk.TclError:
            self._resize_job = None

    def _on_resize_timer(self) -> None:
        self._resize_job = None
        if primary_mouse_button_down():
            self._schedule_resize_layout()
            return
        self._apply_responsive_layout()

    def _apply_responsive_layout(self) -> None:
        self._resize_job = None
        width = self._pending_canvas_width
        height = self._pending_canvas_height
        if not width:
            return
        try:
            self.canvas.itemconfigure(self._window_id, width=width)
        except (AttributeError, tk.TclError):
            return
        self._wrap_names(width)
        self._update_scrollregion(height)

    def _wrap_names(self, width: int) -> None:
        cell = width / float(GRID_COLUMNS)
        wrap = max(140, int(cell) - 16 - 4 - 24 - COVER_SIZE - 12 - 92 - 12)
        if wrap == self._name_wrap_px:
            return
        self._name_wrap_px = wrap
        for card in self.cards.values():
            fitted = fit_title_lines(
                card["raw_name"],
                max(80, wrap - 4),
                self._name_font.measure,
                max_lines=2,
                ellipsis="[...]",
            )
            card["name"].set_text(fitted, copy_text=card["raw_name"])
            card["name"].configure(width=max(12, int(wrap / 7)))
            fitted_meta = fit_title_lines(
                card["raw_meta"],
                max(80, wrap - 4),
                self._meta_font.measure,
                max_lines=1,
                ellipsis="…",
            )
            card["meta"].configure(text=fitted_meta, wraplength=wrap)

    # -- playlist covers -------------------------------------------------------

    def _make_placeholder(self) -> ImageTk.PhotoImage:
        image = Image.new("RGB", (COVER_SIZE, COVER_SIZE), (44, 44, 48))
        draw = ImageDraw.Draw(image)
        color = (130, 130, 138)
        scale = COVER_SIZE / 16.0

        def s(value: float) -> float:
            return value * scale

        draw.ellipse((s(3), s(8), s(8), s(13)), fill=color)
        draw.rectangle((s(7), s(4), s(9), s(11)), fill=color)
        draw.polygon(
            [(s(9), s(4)), (s(13), s(5)), (s(13), s(8)), (s(9), s(6))],
            fill=color,
        )
        return ImageTk.PhotoImage(image, master=self)

    def _attach_cover(self, label: tk.Label, url: Optional[str]) -> None:
        if not url or self.cover_cache is None:
            label.configure(image=self._placeholder)
            return
        photo = self._images.get(url)
        if photo is not None:
            label.configure(image=photo)
            return
        label.configure(image=self._placeholder)
        self._cover_labels.setdefault(url, []).append(label)
        if url in self._requested_urls or url in self._failed_urls:
            return
        self._requested_urls.add(url)
        self._cover_queue.put(url)
        if not self._cover_fetching:
            self._cover_fetching = True
            worker = threading.Thread(target=self._cover_worker, daemon=True)
            worker.start()

    def _cover_worker(self) -> None:
        while True:
            try:
                url = self._cover_queue.get_nowait()
            except queue.Empty:
                self._cover_fetching = False
                if self._cover_queue.empty():
                    return
                continue
            try:
                path = self.cover_cache.fetch_to_cache(url)
            except Exception:
                path = None
            self._cover_results.put((url, str(path) if path else None))

    def _photo_from_path(self, path_str: str) -> Optional[ImageTk.PhotoImage]:
        try:
            with Image.open(path_str) as image:
                fitted = ImageOps.fit(
                    image.convert("RGB"),
                    (COVER_SIZE, COVER_SIZE),
                    method=Image.Resampling.LANCZOS,
                )
                return ImageTk.PhotoImage(fitted, master=self)
        except Exception:
            try:
                Path(path_str).unlink()
            except OSError:
                pass
            return None

    def _start_cover_poll(self) -> None:
        try:
            self._poll_job = self.after(80, self._poll_covers)
        except tk.TclError:
            self._poll_job = None

    def _poll_covers(self) -> None:
        try:
            if not self.winfo_exists():
                return
        except tk.TclError:
            return
        while True:
            try:
                url, path_str = self._cover_results.get_nowait()
            except queue.Empty:
                break
            photo = self._photo_from_path(path_str) if path_str else None
            if photo is None:
                self._failed_urls.add(url)
                continue
            self._images[url] = photo
            for label in self._cover_labels.get(url, []):
                try:
                    if label.winfo_exists():
                        label.configure(image=photo)
                except tk.TclError:
                    pass
        try:
            self._poll_job = self.after(80, self._poll_covers)
        except tk.TclError:
            self._poll_job = None

    def destroy(self) -> None:
        """Cancel timers, remove global bindings and destroy tooltips."""
        if self._poll_job is not None:
            try:
                self.after_cancel(self._poll_job)
            except tk.TclError:
                pass
            self._poll_job = None
        resize_job = getattr(self, "_resize_job", None)
        if resize_job is not None:
            self._resize_job = None
            try:
                self.after_cancel(resize_job)
            except (AttributeError, tk.TclError):
                pass
        tooltips = getattr(self, "_tooltips", None)
        if tooltips is not None:
            tooltips.destroy()
        if getattr(self, "_root_click_bound", False):
            self._root_click_bound = False
            try:
                self._toplevel.unbind("<Button-1>")
            except (AttributeError, tk.TclError):
                pass
        if getattr(self, "_root_escape_bound", False):
            self._root_escape_bound = False
            try:
                self._toplevel.unbind("<Escape>")
            except (AttributeError, tk.TclError):
                pass
        super().destroy()


class LoadingScreen(tk.Frame):
    """Simple loading screen with an animated progress bar, error and buttons."""

    def __init__(
        self,
        parent,
        title: Optional[str] = None,
        status: str = "",
        on_cancel: Optional[Callable[[], None]] = None,
        cancel_text: Optional[str] = None,
        language: str = "en",
    ):
        """Build the centered loading/error layout."""
        super().__init__(parent, bg=BASE_BG)
        configure_chooser_styles(self.winfo_toplevel())
        self._animating = False
        self._progress_determinate = False
        self._retry_cb: Optional[Callable[[], None]] = None
        self._back_cb: Optional[Callable[[], None]] = None
        self.language = normalize_language(language)
        title = title if title is not None else tr("loading.title", self.language)
        cancel_text = cancel_text or tr("loading.back", self.language)
        self._title_font = tkfont.Font(
            root=self.winfo_toplevel(), font=FONT_TITLE
        )

        center = tk.Frame(self, bg=BASE_BG)
        center.place(relx=0.5, rely=0.44, anchor="center")
        self.title_text = CopyableText(
            center,
            title,
            font=FONT_TITLE,
            fg=TEXT,
            bg=BASE_BG,
            height=1,
            width=60,
            justify="center",
            takefocus=1,
        )
        self.title_text.pack()
        self.status_label = CopyableText(
            center,
            status,
            font=FONT_SUBTITLE,
            fg=MUTED,
            bg=BASE_BG,
            height=1,
            width=60,
            justify="center",
            takefocus=1,
        )
        self.status_label.pack(pady=(8, 18))
        self.progress = ttk.Progressbar(
            center,
            mode="indeterminate",
            length=420,
            style="Loading.Horizontal.TProgressbar",
        )
        self.progress.pack()
        self.error_frame = tk.Frame(center, bg=BASE_BG)
        self.error_scrollbar = ttk.Scrollbar(
            self.error_frame,
            orient="vertical",
            command=lambda *args: self.error_label.yview(*args),
        )
        self.error_label = CopyableText(
            self.error_frame,
            font=FONT_SMALL,
            fg=WARN,
            bg=BASE_BG,
            justify="center",
            height=7,
            width=88,
            yscrollcommand=lambda first, last: self.error_scrollbar.set(first, last),
            takefocus=1,
        )
        self.error_label.pack(side="left", fill="both", expand=True)
        self.error_scrollbar.pack(side="right", fill="y")
        self.buttons = tk.Frame(center, bg=BASE_BG)
        self.retry_button = ttk.Button(
            self.buttons,
            text=tr("loading.retry", self.language),
            style="Choose.TButton",
            command=self._on_retry,
        )
        self.back_button = ttk.Button(
            self.buttons,
            text=cancel_text,
            style="Back.TButton",
            command=self._on_back,
        )

        if status is not None:
            self.set_loading(title, status, on_cancel=on_cancel, cancel_text=cancel_text)

    def fit_title(self, text: str, max_width: int = 780) -> str:
        """Shorten the title to fit one line within max_width pixels."""
        return fit_title_lines(
            text,
            max_width,
            self._title_font.measure,
            max_lines=1,
            ellipsis="…",
        )

    def _start_anim(self) -> None:
        if not self._animating:
            try:
                self.progress.configure(mode="indeterminate")
                self.progress.start(12)
                self._animating = True
                self._progress_determinate = False
            except tk.TclError:
                pass

    def _stop_anim(self) -> None:
        if self._animating:
            try:
                self.progress.stop()
            except tk.TclError:
                pass
            self._animating = False

    def set_progress(self, loaded: int, total: Optional[int], text: str) -> None:
        """Set the progress bar: determinate when total is known, animated otherwise."""
        self.status_label.set_text(text)
        if total is None:
            try:
                if self._progress_determinate:
                    self.progress.stop()
                    self.progress.configure(mode="indeterminate")
                    self._progress_determinate = False
            except tk.TclError:
                pass
            self._start_anim()
            return
        self._stop_anim()
        try:
            safe_total = max(0, int(total))
            safe_loaded = max(0, min(int(loaded), safe_total))
            maximum = float(safe_total) if safe_total > 0 else 1.0
            value = float(safe_loaded) if safe_total > 0 else 0.0
            self.progress.stop()
            self.progress.configure(
                mode="determinate", maximum=maximum, value=value
            )
            self._progress_determinate = True
        except tk.TclError:
            pass

    def set_loading(
        self,
        title: Optional[str],
        status: str,
        on_cancel: Optional[Callable[[], None]] = None,
        cancel_text: Optional[str] = None,
    ) -> None:
        """Switch the screen to the loading state with title, status and progress bar."""
        cancel_text = cancel_text or tr("loading.back", self.language)
        if title is not None:
            self.title_text.set_text(title)
        self.status_label.set_text(status)
        self.error_frame.pack_forget()
        self.buttons.pack_forget()
        self.retry_button.pack_forget()
        self.back_button.pack_forget()
        # Keep a fixed order: title, status, progress bar, optional error/buttons.
        self.status_label.pack_forget()
        self.progress.pack_forget()
        self.status_label.pack(pady=(8, 18))
        self.progress.pack()
        try:
            self.progress.stop()
            self.progress.configure(mode="indeterminate", value=0.0)
        except tk.TclError:
            pass
        self._animating = False
        self._progress_determinate = False
        self._start_anim()
        if on_cancel is not None:
            self._back_cb = on_cancel
            self.back_button.configure(text=cancel_text, command=self._on_back)
            self.back_button.pack(side="left")
            self.buttons.pack(pady=(18, 0))

    def show_error(
        self,
        message: str,
        on_retry: Optional[Callable[[], None]] = None,
        on_back: Optional[Callable[[], None]] = None,
        back_text: Optional[str] = None,
        title: Optional[str] = None,
    ) -> None:
        """Show an error message with optional retry and back buttons."""
        back_text = back_text or tr("loading.back", self.language)
        self._stop_anim()
        if title is not None:
            self.title_text.set_text(self.fit_title(title))
        self.error_label.set_text(message)
        self.status_label.set_text("")
        self.progress.pack_forget()
        self.error_frame.pack(fill="x", pady=(10, 16))
        self.buttons.pack_forget()
        self.retry_button.pack_forget()
        self.back_button.pack_forget()
        if on_retry is not None:
            self._retry_cb = on_retry
            self.retry_button.configure(command=self._on_retry)
            self.retry_button.pack(side="left", padx=(0, 8))
        else:
            self._retry_cb = None
        if on_back is not None:
            self._back_cb = on_back
            self.back_button.configure(text=back_text, command=self._on_back)
            self.back_button.pack(side="left")
        else:
            self._back_cb = None
        if on_retry is not None or on_back is not None:
            self.buttons.pack(pady=(14, 0))

    def _on_retry(self) -> None:
        if self._retry_cb is not None:
            callback = self._retry_cb
            callback()

    def _on_back(self) -> None:
        if self._back_cb is not None:
            callback = self._back_cb
            callback()

    def destroy(self) -> None:
        """Stop animations and destroy the loading screen."""
        self._stop_anim()
        super().destroy()
