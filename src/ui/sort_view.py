"""Tkinter/ttk window: comparing two tracks, progress bar and ready status."""

import queue
import re
import threading
import time
import tkinter as tk
import tkinter.font as tkfont
import unicodedata
from pathlib import Path
from tkinter import ttk
from typing import Callable, Dict, List, Mapping, Optional, Tuple

from PIL import Image, ImageDraw, ImageFont, ImageOps, ImageTk

from covers import CoverCache
from defaults import (
    PLAY_QUARTER_START_PERCENT,
    SEED_MIN_RATING,
    TITLE_SANITIZE_DASHES,
    TITLE_SANITIZE_WORDS,
    UNDO_WINDOW_MINUTES,
)
from elo import round_rating
from local_files import is_local_file_track
from matcher import get_matchmaking_method, get_matchmaking_methods
from models import (
    UNDO_IMPORTED,
    UNDO_NO_COMPARISON,
    UNDO_OK,
    UNDO_STATE_CHANGED,
    UNDO_TOO_OLD,
    UNDO_UNAVAILABLE,
)
from playback import PlaybackController, PlaybackError
from publisher import Publisher, PublishError, PublishResult
from seeding import position_offsets
from sorter import SortSession
from ui.branding import SpotifyLink
from ui.copyable_text import CopyableText, ask_ok_cancel, showwarning
from ui.language_toggle import LanguageToggle
from ui.resize import RESIZE_DEBOUNCE_MS, primary_mouse_button_down
from ui.shortcuts import (
    SEARCH_NEXT_DISPLAY,
    SEARCH_NEXT_SEQUENCE,
    SEARCH_PREVIOUS_DISPLAY,
    SEARCH_PREVIOUS_SEQUENCE,
    SORT_SHORTCUTS,
    shortcut_display,
)
from ui.tooltip import TooltipManager, TooltipToggle, make_help_button
from ui.translations import (
    matchmaking_label,
    normalize_language,
    playback_error_text,
    tr,
)

BASE_BG = "#121212"
PANEL_BG = "#181818"
CARD_BG = "#1f1f1f"
CARD_BORDER = "#2c2c2c"
TEXT = "#f5f5f5"
MUTED = "#a7a7a7"
ACCENT = "#1DB954"
ACCENT_ACTIVE = "#1ed760"
ACCENT_PRESSED = "#169c46"
WARN = "#f0b232"
LOSS = "#f15e6c"

FONT_TITLE = ("Segoe UI", 20, "bold")
FONT_SUBTITLE = ("Segoe UI", 10)
FONT_TRACK = ("Segoe UI", 17, "bold")
FONT_ARTIST = ("Segoe UI", 12)
FONT_META = ("Segoe UI", 9)
FONT_CARD_ELO = ("Segoe UI", 9, "bold")
FONT_STATUS = ("Segoe UI", 11, "bold")
FONT_SMALL = ("Segoe UI", 10)
FONT_VS = ("Segoe UI", 18, "bold")
FONT_RANKING = ("Segoe UI", 10)
FONT_RANKING_ELO = ("Segoe UI", 10, "bold")
# F15: position change arrow (commented out after U16):
# FONT_RANKING_ARROW = ("Segoe UI", 9, "bold")
# U16: position change amount (+N/-N/0).
FONT_RANKING_CHANGE = ("Segoe UI", 9, "bold")

TITLE_WRAP_PX = 320
TITLE_MAX_LINES = 2
TITLE_ELLIPSIS = "[...]"
# Two title lines must fit in the card together with the playback buttons.
DEFAULT_WINDOW_HEIGHT = 880
# Minimum fits the card with MIN_CARD_COVER_SIZE cover and the whole playback row.
MIN_WINDOW_HEIGHT = 680
# The sorting card cover shrinks with the window (max from config.IMG_SIZE).
MIN_CARD_COVER_SIZE = 96
CARD_COVER_RESIZE_DELAY_MS = RESIZE_DEBOUNCE_MS
# Margin for the taskbar/window frame when fitting initial geometry.
WINDOW_SCREEN_MARGIN_X = 24
WINDOW_SCREEN_MARGIN_Y = 100
# Left ranking panel (F6). U15: narrower panel at the cost of earlier title truncation.
RANKING_CANVAS_WIDTH = 440
# Minimum panel width at the minimum window size (fixed columns unchanged).
RANKING_MIN_CANVAS_WIDTH = 320
RANKING_RESIZE_DELAY_MS = RESIZE_DEBOUNCE_MS
RANKING_ROW_HEIGHT = 28
RANKING_COVER_SIZE = 16
RANKING_PADDING_X = 10
RANKING_COVER_GAP = 8
RANKING_ELO_WIDTH = 82
RANKING_ELO_GAP = 8
# Fixed games column: changing (1) to (10) does not move ELO or the gap.
RANKING_GAMES_WIDTH = 44
RANKING_ELO_GAMES_GAP = 8
RANKING_HEADER_HEIGHT = 24
# F15: position number is shown in both modes; position change only in "Pre-sorted".
RANKING_POSITION_COLUMN_WIDTH = 34
RANKING_POSITION_GAP = 6
RANKING_POSITION_RIGHT_X = RANKING_PADDING_X + RANKING_POSITION_COLUMN_WIDTH
RANKING_DEFAULT_COVER_X = RANKING_POSITION_RIGHT_X + RANKING_POSITION_GAP
RANKING_TEXT_X = RANKING_DEFAULT_COVER_X + RANKING_COVER_SIZE + RANKING_COVER_GAP
RANKING_TEXT_MAX_WIDTH = (
    RANKING_CANVAS_WIDTH
    - RANKING_TEXT_X
    - RANKING_ELO_WIDTH
    - RANKING_ELO_GAP
    - RANKING_PADDING_X
)
# F15: position change arrow (commented out after U16 so it is easy to restore):
# RANKING_ARROW_WIDTH = 12
# RANKING_ARROW_GAP = 6
# RANKING_ARROW_CENTER_X = (
#     RANKING_POSITION_RIGHT_X + RANKING_POSITION_GAP + RANKING_ARROW_WIDTH // 2
# )
# U16: fixed column for a multi-digit position change amount (+N/-N/0).
RANKING_CHANGE_COLUMN_WIDTH = 38
RANKING_CHANGE_GAP = 6
RANKING_CHANGE_CENTER_X = (
    RANKING_POSITION_RIGHT_X
    + RANKING_POSITION_GAP
    + RANKING_CHANGE_COLUMN_WIDTH // 2
)
RANKING_PRESORTED_COVER_X = (
    RANKING_PADDING_X
    + RANKING_POSITION_COLUMN_WIDTH
    + RANKING_POSITION_GAP
    + RANKING_CHANGE_COLUMN_WIDTH
    + RANKING_CHANGE_GAP
)
RANKING_PRESORTED_TEXT_X = (
    RANKING_PRESORTED_COVER_X + RANKING_COVER_SIZE + RANKING_COVER_GAP
)
RANKING_PRESORTED_TEXT_MAX_WIDTH = (
    RANKING_CANVAS_WIDTH
    - RANKING_PRESORTED_TEXT_X
    - RANKING_ELO_WIDTH
    - RANKING_ELO_GAP
    - RANKING_PADDING_X
)
# F15: previous arrow markers (commented out after U16):
# POSITION_ARROW_UP = "↑"
# POSITION_ARROW_DOWN = "↓"
# POSITION_ARROW_SAME = "-"
# U16: no change / no starting position.
POSITION_CHANGE_SAME = "0"
RANKING_ROW_BG = "#242424"
# F23: subtle background of a row matched by track search.
RANKING_SEARCH_ROW_BG = "#2a4033"
# Fixed area for notices (publish/reset): 2 lines so the layout does not jump.
NOTICE_LINES = 2
# Max playback status width in the header: always one line.
PLAYBACK_STATUS_MAX_PX = 460
DEFAULT_WINDOW_WIDTH = 1540
# U15: lower minimum (was 1320); a narrower ranking keeps cards unclipped.
MIN_WINDOW_WIDTH = 1240
# Vertical gaps of fixed card rows (without the cover), included in scaling.
CARD_ELO_BOTTOM_PAD = 3
CARD_PLAY_ROW_TOP_PAD = 2
CARD_VOTE_BUTTON_PAD_Y = 5


def fit_ranking_width(window_width: int) -> int:
    """Ranking panel width fitted to the window width (U15).

    At the default (and wider) window the current default width stays; when
    the window narrows the panel shrinks linearly to the minimum, leaving more
    room for cards and truncating ranking titles earlier.
    """
    width = int(window_width)
    if width <= MIN_WINDOW_WIDTH:
        return RANKING_MIN_CANVAS_WIDTH
    if width >= DEFAULT_WINDOW_WIDTH:
        return RANKING_CANVAS_WIDTH
    window_span = DEFAULT_WINDOW_WIDTH - MIN_WINDOW_WIDTH
    ranking_span = RANKING_CANVAS_WIDTH - RANKING_MIN_CANVAS_WIDTH
    if window_span <= 0:
        return RANKING_CANVAS_WIDTH
    offset = (width - MIN_WINDOW_WIDTH) * ranking_span / window_span
    return RANKING_MIN_CANVAS_WIDTH + int(round(offset))


def fit_cover_size(
    inner_width: int,
    inner_height: int,
    chrome_height: int,
    max_size: int,
    min_size: int = MIN_CARD_COVER_SIZE,
) -> int:
    """Fit a square cover to the available card width and height.

    `chrome_height` is the total height of fixed card elements (without the cover);
    the result is clamped to `[min_size, max_size]` (safe when `min_size > max_size`).
    """
    maximum = max(1, int(max_size))
    minimum = max(1, min(int(min_size), maximum))
    available_width = max(1, int(inner_width))
    available_height = max(1, int(inner_height) - max(0, int(chrome_height)))
    return max(minimum, min(maximum, available_width, available_height))


def fit_window_size(screen_width: int, screen_height: int) -> Tuple[int, int]:
    """Initial window size: default, fitted to a smaller screen."""
    screen_width = max(1, int(screen_width))
    screen_height = max(1, int(screen_height))
    width = min(
        DEFAULT_WINDOW_WIDTH,
        max(MIN_WINDOW_WIDTH, screen_width - WINDOW_SCREEN_MARGIN_X),
    )
    height = min(
        DEFAULT_WINDOW_HEIGHT,
        max(MIN_WINDOW_HEIGHT, screen_height - WINDOW_SCREEN_MARGIN_Y),
    )
    return width, height


def format_duration(duration_ms: int) -> str:
    """Format milliseconds as m:ss."""
    total_seconds = max(0, int(duration_ms) // 1000)
    minutes, seconds = divmod(total_seconds, 60)
    return f"{minutes}:{seconds:02d}"


def format_elo(rating: float) -> str:
    """ELO for UI presentation: integer (computations stay float)."""
    return str(round_rating(rating))


def format_progress_percent(percent: float) -> str:
    """Progress percentage in the UI: 0-100 range, rounded down."""
    value = max(0.0, min(100.0, float(percent)))
    return f"{int(value)}%"


def format_reset_success(
    track_count: int,
    initial_rating: float,
    backup_path,
    timestamp: Optional[str] = None,
    rating_mode: str = "default",
    language: str = "pl",
) -> str:
    """Message after a successful reset: time, track count, starting mode and backup."""
    stamp = time.strftime("%H:%M") if timestamp is None else str(timestamp)
    backup = str(backup_path) if backup_path else "—"
    count = int(track_count)
    if rating_mode == "presorted":
        if count > 0:
            offsets = position_offsets(count)
            floor = float(SEED_MIN_RATING)
            top = max(floor, float(initial_rating) + offsets[0])
            bottom = max(floor, float(initial_rating) + offsets[-1])
            detail = tr(
                "status.reset.positional",
                language,
                top=format_elo(top),
                bottom=format_elo(bottom),
                backup=backup,
            )
        else:
            detail = tr("status.reset.positional_empty", language, backup=backup)
        return tr(
            "status.reset.success_prefix", language, stamp=stamp, count=count
        ) + detail
    return tr(
        "status.reset.success_prefix", language, stamp=stamp, count=count
    ) + tr(
        "status.reset.initial",
        language,
        rating=format_elo(initial_rating),
        backup=backup,
    )


def first_artist(artists, language: str = "pl") -> str:
    """First artist from the 'A, B, C' field (presentation only, database unchanged)."""
    text = " ".join(str(artists or "").split())
    if not text:
        return tr("track.unknown_artist", language)
    return text.split(", ", 1)[0].strip() or tr("track.unknown_artist", language)


_TITLE_PAREN_RE = re.compile(r"\(([^()]*)\)")
_TITLE_SANITIZE_WORD_RE = re.compile(
    "|".join(
        rf"(?<!\w){re.escape(word)}(?!\w)"
        for word in sorted(TITLE_SANITIZE_WORDS, key=len, reverse=True)
    ),
    re.IGNORECASE,
)


def _contains_title_sanitize_word(text: str) -> bool:
    return _TITLE_SANITIZE_WORD_RE.search(str(text or "")) is not None


def sanitize_title(title) -> str:
    """Shorten title for presentation only: parentheses and trailing segment after a dash."""
    original = " ".join(str(title or "").split())
    if not original:
        return ""
    text = _TITLE_PAREN_RE.sub(
        lambda match: (
            "" if _contains_title_sanitize_word(match.group(1)) else match.group(0)
        ),
        original,
    )
    text = " ".join(text.split())
    while True:
        best_pos = -1
        best_sep = ""
        for sep in TITLE_SANITIZE_DASHES:
            pos = text.rfind(sep)
            if pos > best_pos:
                best_pos = pos
                best_sep = sep
        if best_pos <= 0:
            break
        tail = text[best_pos + len(best_sep):].strip()
        if not _contains_title_sanitize_word(tail):
            break
        text = text[:best_pos].rstrip()
    text = " ".join(text.split())
    for sep in TITLE_SANITIZE_DASHES:
        marker = sep.strip()
        if text.endswith(marker):
            text = text[: -len(marker)].rstrip()
    return text or original


def format_ranking_label(track, language: str = "pl") -> str:
    """Ranking row: 'Artist - Title' with safe fallbacks."""
    artist = first_artist(track.artists, language)
    title = sanitize_title(track.name) or "—"
    return f"{artist} - {title}"


def normalize_search_text(text) -> str:
    """Normalize text for searching (NFC, case-insensitive, whitespace collapsed)."""
    clean = " ".join(str(text or "").split())
    return unicodedata.normalize("NFC", clean).casefold()


def ranking_search_text(track, language: str = "pl") -> str:
    """F23: text searched for a track: 'Artist Title' without a dash."""
    artist = first_artist(track.artists, language)
    title = sanitize_title(track.name)
    return normalize_search_text(f"{artist} {title}")


def search_word_left_boundary(text: str, cursor: int) -> int:
    """Start of the word to the left of the cursor (skipping spaces before the cursor)."""
    index = max(0, min(int(cursor), len(text)))
    while index > 0 and text[index - 1].isspace():
        index -= 1
    while index > 0 and not text[index - 1].isspace():
        index -= 1
    return index


def search_word_right_boundary(text: str, cursor: int) -> int:
    """End of the word to the right of the cursor plus following spaces."""
    index = max(0, min(int(cursor), len(text)))
    length = len(text)
    while index < length and text[index].isspace():
        index += 1
    while index < length and not text[index].isspace():
        index += 1
    while index < length and text[index].isspace():
        index += 1
    return index


def format_ranking_elo(track) -> str:
    """Track ELO and comparison count."""
    elo, games = format_ranking_elo_parts(track)
    return f"{elo} {games}"


def format_ranking_copy_text(track, language: str = "pl") -> str:
    """Complete visible ranking row in a tab-separated clipboard format."""
    return f"{format_ranking_label(track, language)}\t{format_ranking_elo(track)}"


def selected_ranking_text(rows: List[dict], start, end) -> str:
    """Return a dragged text range from the ranking's logical row strings."""
    if start is None or end is None or start == end:
        return ""
    if start > end:
        start, end = end, start
    pieces = []
    for row_index in range(start[0], end[0] + 1):
        text = rows[row_index]["text"]
        left = start[1] if row_index == start[0] else 0
        right = end[1] if row_index == end[0] else len(text)
        pieces.append(text[left:right])
    return "\n".join(pieces)


def format_sync_changes(sync, language: str = "en") -> str:
    """Format a short human-readable list of sync changes."""
    parts = []
    if sync.new_keys:
        parts.append(tr("sync.new", language, count=len(sync.new_keys)))
    if sync.removed_keys:
        parts.append(tr("sync.removed", language, count=len(sync.removed_keys)))
    if sync.reactivated_keys:
        parts.append(
            tr("sync.reactivated", language, count=len(sync.reactivated_keys))
        )
    return ", ".join(parts)


def format_ranking_elo_parts(track) -> Tuple[str, str]:
    """Split ELO and games count so they can be colored independently."""
    return format_elo(track.rating), f"({int(track.games)})"


def ranking_text_max_width(canvas_width: int, presorted: bool = False) -> int:
    """Width of the ranking title column at the given panel width."""
    text_x = RANKING_PRESORTED_TEXT_X if presorted else RANKING_TEXT_X
    return max(
        0,
        int(canvas_width)
        - text_x
        - RANKING_ELO_WIDTH
        - RANKING_ELO_GAP
        - RANKING_PADDING_X,
    )


def ranking_elo_games_positions(
    elo_text: str,
    games_text: str,
    measure,
    canvas_width: int = RANKING_CANVAS_WIDTH,
) -> Tuple[float, float, float, float]:
    """Fixed positions of ELO and games count in a ranking row.

    ELO is right-aligned in a fixed column, and the games count starts after a
    fixed gap from it (left-aligned), so changing the number of digits in the
    count does not move ELO or the gap between them.
    """
    games_left_x = int(canvas_width) - RANKING_PADDING_X - RANKING_GAMES_WIDTH
    elo_right_x = games_left_x - RANKING_ELO_GAMES_GAP
    elo_left_x = elo_right_x - measure(elo_text)
    games_right_x = games_left_x + measure(games_text)
    return elo_left_x, elo_right_x, games_left_x, games_right_x


def format_ranking_position(position: int) -> str:
    """Current 1-based position right-aligned in a fixed 4-character column."""
    return f"{int(position):>4d}"


# F15: previous arrow indicator (commented out after U16):
# def ranking_position_arrow(
#     current_position: int,
#     starting_position: Optional[int],
# ) -> Tuple[str, str]:
#     """Return `(marker, color)` for the F15 indicator: up / down / unchanged."""
#     if starting_position is None:
#         return POSITION_ARROW_SAME, MUTED
#     current = int(current_position)
#     starting = int(starting_position)
#     if current < starting:
#         return POSITION_ARROW_UP, ACCENT
#     if current > starting:
#         return POSITION_ARROW_DOWN, LOSS
#     return POSITION_ARROW_SAME, MUTED
def ranking_position_change(
    current_position: int,
    starting_position: Optional[int],
) -> Tuple[str, str]:
    """Return `(places, color)` for the U16 change: `+N`, `-N` or `0`."""
    if starting_position is None:
        return POSITION_CHANGE_SAME, MUTED
    current = int(current_position)
    starting = int(starting_position)
    change = starting - current
    if change > 0:
        return f"+{change}", ACCENT
    if change < 0:
        return str(change), LOSS
    return POSITION_CHANGE_SAME, MUTED


def ranking_elo_color(
    track,
    initial_rating: float,
    highlight: Optional[str] = None,
) -> str:
    """ELO color in the ranking.

    - `highlight` color for tracks from the last comparison, cleared on the
      next comparison (green/red for a pick, yellow for a draw),
    - yellow for tracks with default ELO (0 games, initial rating),
    - neutral for the rest.
    """
    if highlight is not None:
        return highlight
    if int(track.games) == 0 and abs(float(track.rating) - float(initial_rating)) < 1e-9:
        return WARN
    return TEXT


def _line_with_ellipsis(line: str, ellipsis: str, max_width: int, measure) -> str:
    """Shorten `line` so that after adding ` [...]` it fits in `max_width`."""
    suffix = f" {ellipsis}" if line else ellipsis
    if measure(line + suffix) <= max_width:
        return line + suffix

    words = line.split(" ") if line else []
    while words and measure(" ".join(words) + suffix) > max_width:
        words.pop()
    if words:
        return " ".join(words) + suffix

    base = line
    while base and measure(base + suffix) > max_width:
        base = base[:-1]
    base = base.rstrip()
    return f"{base}{suffix}" if base else ellipsis


def fit_title_lines(
    text: str,
    max_width: int,
    measure,
    max_lines: int = TITLE_MAX_LINES,
    ellipsis: str = TITLE_ELLIPSIS,
) -> str:
    """Wrap a title into at most `max_lines` lines; overflow ends with `[...]`.

    Every returned line (except in an extremely narrow container) has width
    <= `max_width` according to `measure`. Returns lines separated by a newline.
    """
    clean = " ".join(str(text or "").split())
    if not clean:
        return ""
    if max_lines <= 0:
        return ""
    if measure(clean) <= max_width:
        return clean

    words = clean.split(" ")
    lines = []
    current = ""
    truncated = False
    index = 0
    while index < len(words):
        word = words[index]
        candidate = word if not current else f"{current} {word}"
        if measure(candidate) <= max_width:
            current = candidate
            index += 1
            continue
        if current:
            lines.append(current)
            current = ""
            if len(lines) >= max_lines:
                truncated = True
                break
            continue

        # A single word wider than the line — split it into chunks.
        cut = len(word)
        while cut > 1 and measure(word[:cut]) > max_width:
            cut -= 1
        prefix, rest = word[:cut], word[cut:]
        if not rest:
            current = prefix
            index += 1
            continue
        lines.append(prefix)
        if len(lines) >= max_lines:
            truncated = True
            break
        words[index] = rest

    if not truncated:
        if current:
            lines.append(current)
        return "\n".join(lines[:max_lines])

    # After truncation `lines` has `max_lines` full lines — the last gets `[...]`.
    last = lines[-1] if lines else ""
    kept = lines[:-1] if lines else []
    kept.append(_line_with_ellipsis(last, ellipsis, max_width, measure))
    return "\n".join(kept[:max_lines])


class FixedLinesLabel:
    """Label with a fixed height of `max_lines` lines.

    Height is reserved upfront and does not depend on text length, so showing or
    changing a message never shifts the rest of the layout. The text of `variable`
    is wrapped to the current width and shortened with `…` when it does not fit
    `max_lines`. The variable itself keeps the full text.
    """

    def __init__(
        self,
        parent: tk.Misc,
        *,
        variable: tk.StringVar,
        font: tkfont.Font,
        max_lines: int,
        bg: str,
        fg: str = MUTED,
        anchor: str = "w",
    ):
        """Create a label with reserved height and wrap-to-width text."""
        self._source = variable
        self._font = font
        self._max_lines = max(1, int(max_lines))
        self._width = 0
        height = self._max_lines * int(font.metrics("linespace")) + 4
        # pack_propagate(False): height is fixed and width comes from the parent.
        self.frame = tk.Frame(parent, bg=bg, height=height)
        self.frame.pack_propagate(False)
        self.label = CopyableText(
            self.frame,
            text="",
            font=font,
            fg=fg,
            bg=bg,
            height=self._max_lines,
            wrap="word",
            justify="left",
            takefocus=1,
        )
        self.label.pack(fill="both", expand=True)
        self.frame.bind("<Configure>", self._on_configure)
        self._source.trace_add("write", lambda *_args: self._refresh())
        self._refresh()

    def _on_configure(self, event) -> None:
        width = int(event.width)
        if width != self._width:
            self._width = width
            self._refresh()

    def _refresh(self) -> None:
        raw = self._source.get()
        display = raw
        if self._width > 16 and raw:
            display = fit_title_lines(
                raw,
                self._width - 8,
                self._font.measure,
                max_lines=self._max_lines,
                ellipsis="…",
            )
        self.label.set_text(display, copy_text=raw)


class SortView:
    """Main sorting screen: comparison cards, ranking panel, controls and shortcuts."""
    def __init__(
        self,
        root: tk.Tk,
        session: SortSession,
        playlist_name: str,
        cover_cache: CoverCache,
        playback: Optional[PlaybackController] = None,
        publisher: Optional[Publisher] = None,
        img_size: int = 300,
        backup_dir: Optional[Path] = None,
        on_back: Optional[Callable[[], None]] = None,
        manage_window: bool = True,
        language: str = "en",
        on_language_change: Optional[Callable[[str], None]] = None,
        track_availability: Optional[Mapping[str, bool]] = None,
        tooltips_enabled: bool = True,
        on_tooltips_enabled_change: Optional[Callable[[bool], None]] = None,
    ):
        """Store dependencies, initialize state, build styles/layout and start polling."""
        self.root = root
        self.session = session
        self.playlist_name = playlist_name
        self.cover_cache = cover_cache
        self.playback = playback
        self.publisher = publisher
        self.img_size = int(img_size)
        self._base_img_size = max(1, self.img_size)
        self.backup_dir = backup_dir
        self.language = normalize_language(language)
        self._on_language_change = on_language_change
        self._tooltips_enabled = bool(tooltips_enabled)
        self._on_tooltips_enabled_change = on_tooltips_enabled_change
        self._tooltips = TooltipManager(
            self.root, enabled=self._tooltips_enabled
        )
        # Transient map track_key -> is_playable from the fetched playlist.
        self.track_availability: Dict[str, bool] = dict(track_availability or {})
        self._on_back_callback = on_back
        self._manage_window = bool(manage_window)
        self._shutdown = False
        self.auto_pause_var = tk.BooleanVar(
            master=self.root, value=self._load_auto_pause_preference()
        )
        self.auto_open_var = tk.BooleanVar(
            master=self.root, value=self._load_auto_open_preference()
        )
        matchmaking_methods = get_matchmaking_methods()
        current_matchmaking_method = get_matchmaking_method(
            self.session.matchmaking_method
        )
        self._matchmaking_key = current_matchmaking_method.key
        self._matchmaking_label_to_key = {
            matchmaking_label(method.key, self.language): method.key
            for method in matchmaking_methods
        }
        self.matchmaking_var = tk.StringVar(
            master=self.root,
            value=matchmaking_label(current_matchmaking_method.key, self.language),
        )
        self._matchmaking_click_interaction = False
        self._matchmaking_labels = [
            matchmaking_label(method.key, self.language)
            for method in matchmaking_methods
        ]

        self.cards: Dict[str, dict] = {}
        self._card_images: Dict[str, ImageTk.PhotoImage] = {}
        self._placeholder_photos: Dict[Tuple[str, int], ImageTk.PhotoImage] = {}
        self._placeholder_font = None
        self._placeholder_font_size = None
        self._cover_generation = {"left": 0, "right": 0}
        self._displayed_key = {"left": None, "right": None}
        self._displayed_track = {"left": None, "right": None}
        self._cover_queue: "queue.Queue" = queue.Queue()
        self._poll_job: Optional[str] = None
        self._cover_resize_job: Optional[str] = None
        self._last_vote_ts = 0.0
        self._ranking_canvas_width = RANKING_CANVAS_WIDTH
        self._pending_ranking_width = RANKING_CANVAS_WIDTH
        self._ranking_resize_job: Optional[str] = None
        self._playback_queue: "queue.Queue" = queue.Queue()
        self._playback_pending = 0
        self._playback_active = False
        self._publish_queue: "queue.Queue" = queue.Queue()
        self._publishing = False
        self._publish_waiting_for_vote = False
        self._undo_blocked_until_vote = False

        # Left ranking panel (F6): colors state and mini covers.
        self._ranking_tracks: List = []
        self._ranking_copy_rows: List[dict] = []
        self._ranking_selection_start: Optional[Tuple[int, int]] = None
        self._ranking_selection_end: Optional[Tuple[int, int]] = None
        self._playback_status_spec = None
        self._availability_warning_active = False
        self._ranking_highlights: Dict[str, str] = {}
        self._mini_photos: Dict[str, ImageTk.PhotoImage] = {}
        self._mini_placeholder: Optional[ImageTk.PhotoImage] = None
        self._mini_fetch_queue: "queue.Queue" = queue.Queue()
        self._mini_result_queue: "queue.Queue" = queue.Queue()
        self._mini_requested: set = set()
        self._mini_failed: set = set()
        self._mini_fetching = False
        self._ranking_photo_items: Dict[str, List[int]] = {}
        self._ranking_content_height = 0
        # F23: track search state in the ranking.
        self._search_placeholder_active = False
        self._search_query: Optional[str] = None
        self._search_match_key: Optional[str] = None
        self._search_no_results = False
        # Shared notice area: the last non-empty text set is active.
        self._notice_source: Optional[str] = None

        self.header_stats_var = tk.StringVar(value="")
        self.progress_text_var = tk.StringVar(value="")
        self.percent_var = tk.StringVar(value="0%")
        self.progress_var = tk.DoubleVar(value=0.0)
        self.ready_text_var = tk.StringVar(value="")
        self.stats_text_var = tk.StringVar(value="")
        self.last_vote_var = tk.StringVar(value="")
        self.playback_status_var = tk.StringVar(value="")
        self.publish_status_var = tk.StringVar(value="")
        self.reset_status_var = tk.StringVar(value="")
        self.import_status_var = tk.StringVar(value="")
        self.undo_status_var = tk.StringVar(value="")

        self._title_font = tkfont.Font(root=self.root, font=FONT_TRACK)
        self._header_title_font = tkfont.Font(root=self.root, font=FONT_TITLE)
        self._ranking_font = tkfont.Font(root=self.root, font=FONT_RANKING)
        self._ranking_elo_font = tkfont.Font(root=self.root, font=FONT_RANKING_ELO)
        # F15: self._ranking_arrow_font = tkfont.Font(...); U16:
        self._ranking_change_font = tkfont.Font(
            root=self.root, font=FONT_RANKING_CHANGE
        )
        self._small_font = tkfont.Font(root=self.root, font=FONT_SMALL)
        self._status_font = tkfont.Font(root=self.root, font=FONT_STATUS)
        self._small_linespace = int(self._small_font.metrics("linespace"))
        # Reserve a fixed height for notices (2 lines + margin).
        self._notice_height = NOTICE_LINES * self._small_linespace + 4
        self._setup_window()
        self._build_styles()
        self._build_layout()
        self._bind_events()
        self._render_pair(self.session.left, self.session.right)
        self._render_ranking()
        self._update_controls()
        self._schedule_cover_resize()
        self._poll_queues()

    # -- window and style ---------------------------------------------------

    def _setup_window(self) -> None:
        self.root.title(tr("app.sort_title", self.language, name=self.playlist_name))
        self.root.configure(bg=BASE_BG)
        if not self._manage_window:
            return
        width, height = fit_window_size(
            self.root.winfo_screenwidth(), self.root.winfo_screenheight()
        )
        x = max(0, (self.root.winfo_screenwidth() - width) // 2)
        y = max(0, (self.root.winfo_screenheight() - height) // 2 - 20)
        self.root.geometry(f"{width}x{height}+{x}+{y}")
        self.root.minsize(MIN_WINDOW_WIDTH, MIN_WINDOW_HEIGHT)

    def set_language(self, language: str) -> None:
        """Apply a language to all sorter texts, labels and controls."""
        language = normalize_language(language)
        if language == self.language:
            return
        self.language = language
        self.root.title(tr("app.sort_title", language, name=self.playlist_name))
        self.language_toggle.set_language(language)
        if hasattr(self, "tooltips_toggle"):
            self.tooltips_toggle.set_language(language)
        tooltips = getattr(self, "_tooltips", None)
        if tooltips is not None:
            tooltips.refresh_language()
        methods = get_matchmaking_methods()
        self._matchmaking_label_to_key = {
            matchmaking_label(method.key, language): method.key for method in methods
        }
        self._matchmaking_labels = [
            matchmaking_label(method.key, language) for method in methods
        ]
        self.matchmaking_selector.configure(values=self._matchmaking_labels)
        self.matchmaking_var.set(matchmaking_label(self._matchmaking_key, language))
        if hasattr(self, "back_button"):
            self.back_button.configure(text=tr("sort.back", language))
            self.auto_open_checkbox.configure(text=tr("sort.auto_open", language))
        if hasattr(self, "import_button"):
            self.import_button.configure(
                text=tr("sort.import_comparisons", language)
            )
        self.matchmaking_label.configure(text=tr("sort.matchmaking", language))
        self.auto_pause_checkbox.configure(text=tr("sort.auto_pause", language))
        self.pause_button.configure(text=tr("sort.pause", language))
        self.draw_button.configure(text=tr("sort.draw", language))
        if hasattr(self, "undo_button"):
            self.undo_button.configure(text=tr("sort.undo", language))
        self.publish_button.configure(text=tr("sort.publish", language))
        self.reset_button.configure(text=tr("sort.reset_ratings", language))
        self.reset_removal_button.configure(text=tr("sort.reset_marks", language))
        self.ranking_title_label.configure(text=tr("ranking.title", language))
        if hasattr(self, "search_entry") and getattr(
            self, "_search_placeholder_active", False
        ):
            self.search_var.set(tr("ranking.search_placeholder", language))
        for _side, card in self.cards.items():
            card["remove_checkbox"].configure(text=tr("sort.removal", language))
            card["play0"].configure(text=tr("sort.play_start", language))
            card["play1"].configure(text=tr("sort.play_minute", language))
            card["play_quarter"].configure(text=tr("sort.play_quarter", language))
        self.last_vote_var.set("")
        self.publish_status_var.set("")
        self.reset_status_var.set("")
        self.import_status_var.set("")
        if hasattr(self, "undo_status_var"):
            self.undo_status_var.set("")
        self._notice_source = None
        self._render_pair(self.session.left, self.session.right)
        self._render_ranking()
        self._refresh_playback_status_language()
        self._update_controls()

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
        """Enable or disable hover tooltips in the sorter."""
        enabled = bool(enabled)
        self._tooltips_enabled = enabled
        if hasattr(self, "tooltips_toggle"):
            self.tooltips_toggle.set_value(enabled)
        tooltips = getattr(self, "_tooltips", None)
        if tooltips is not None:
            tooltips.set_enabled(enabled)

    def _refresh_tooltips_hover(self) -> None:
        tooltips = getattr(self, "_tooltips", None)
        if tooltips is not None:
            tooltips.refresh()

    def _build_styles(self) -> None:
        style = ttk.Style(self.root)
        try:
            style.theme_use("clam")
        except tk.TclError:
            pass
        style.configure(
            "Vote.TButton",
            font=("Segoe UI", 12, "bold"),
            padding=(18, 7),
            background=ACCENT,
            foreground="#000000",
            borderwidth=0,
            focuscolor=ACCENT,
        )
        style.map(
            "Vote.TButton",
            background=[
                ("disabled", "#343434"),
                ("pressed", ACCENT_PRESSED),
                ("active", ACCENT_ACTIVE),
            ],
            foreground=[("disabled", "#777777")],
        )
        style.configure(
            "Green.Horizontal.TProgressbar",
            troughcolor="#2a2a2a",
            background=ACCENT,
            bordercolor="#2a2a2a",
            lightcolor=ACCENT,
            darkcolor=ACCENT,
            thickness=14,
        )
        style.configure(
            "Play.TButton",
            font=("Segoe UI", 9, "bold"),
            padding=(10, 4),
            background="#2b2b2b",
            foreground=TEXT,
            borderwidth=0,
            focuscolor="#2b2b2b",
        )
        style.map(
            "Play.TButton",
            background=[
                ("disabled", "#232323"),
                ("pressed", "#3d3d3d"),
                ("active", "#363636"),
            ],
            foreground=[("disabled", "#666666")],
        )
        style.configure(
            "Draw.TButton",
            font=("Segoe UI", 10, "bold"),
            padding=(10, 5),
            background="#2b2b2b",
            foreground=TEXT,
            borderwidth=0,
            focuscolor="#2b2b2b",
        )
        style.map(
            "Draw.TButton",
            background=[
                ("disabled", "#232323"),
                ("pressed", "#3d3d3d"),
                ("active", "#363636"),
            ],
            foreground=[("disabled", "#666666")],
        )
        style.configure(
            "Pause.TButton",
            font=("Segoe UI", 10, "bold"),
            padding=(12, 6),
            background="#2b2b2b",
            foreground=TEXT,
            borderwidth=0,
            focuscolor="#2b2b2b",
        )
        style.map(
            "Pause.TButton",
            background=[
                ("disabled", "#232323"),
                ("pressed", "#3d3d3d"),
                ("active", "#363636"),
            ],
            foreground=[("disabled", "#666666")],
        )
        style.configure(
            "Removal.TCheckbutton",
            font=FONT_SMALL,
            background=CARD_BG,
            foreground=MUTED,
        )
        style.map(
            "Removal.TCheckbutton",
            background=[("active", CARD_BG)],
            foreground=[("disabled", "#666666")],
        )
        style.configure(
            "Reset.TButton",
            font=("Segoe UI", 9, "bold"),
            padding=(10, 5),
            background="#2b2b2b",
            foreground=WARN,
            borderwidth=0,
            focuscolor="#2b2b2b",
        )
        style.map(
            "Reset.TButton",
            background=[
                ("disabled", "#232323"),
                ("pressed", "#3d3d3d"),
                ("active", "#363636"),
            ],
            foreground=[("disabled", "#666666")],
        )
        style.configure(
            "Ranking.Vertical.TScrollbar",
            background="#3a3a3a",
            troughcolor=PANEL_BG,
            bordercolor=PANEL_BG,
            darkcolor="#3a3a3a",
            lightcolor="#3a3a3a",
            arrowcolor=MUTED,
        )
        style.map(
            "Ranking.Vertical.TScrollbar",
            background=[("pressed", "#565656"), ("active", "#4a4a4a")],
        )
        style.configure(
            "Publish.TButton",
            font=("Segoe UI", 11, "bold"),
            padding=(16, 8),
            background=ACCENT,
            foreground="#000000",
            borderwidth=0,
            focuscolor=ACCENT,
        )
        style.map(
            "Publish.TButton",
            background=[
                ("disabled", "#343434"),
                ("pressed", ACCENT_PRESSED),
                ("active", ACCENT_ACTIVE),
            ],
            foreground=[("disabled", "#777777")],
        )
        style.configure(
            "PublishIdle.TButton",
            font=("Segoe UI", 11, "bold"),
            padding=(16, 8),
            background="#2b2b2b",
            foreground=TEXT,
            borderwidth=0,
            focuscolor="#2b2b2b",
        )
        style.map(
            "PublishIdle.TButton",
            background=[
                ("disabled", "#232323"),
                ("pressed", "#3d3d3d"),
                ("active", "#363636"),
            ],
            foreground=[("disabled", "#666666")],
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

    def _make_card(self, parent: tk.Frame, side: str) -> dict:
        frame = tk.Frame(
            parent,
            bg=CARD_BG,
            highlightbackground=CARD_BORDER,
            highlightthickness=1,
            padx=20,
            pady=5,
        )
        inner = tk.Frame(frame, bg=CARD_BG)
        inner.pack(fill="both", expand=True)
        inner.grid_columnconfigure(0, weight=1)
        # Row 6 is a flexible spacer: cover and title are always at the top,
        # and buttons are always at the bottom of the card — regardless of text length.
        inner.grid_rowconfigure(6, weight=1)

        header_row = tk.Frame(inner, bg=CARD_BG)
        header_row.grid(row=0, column=0, sticky="ew", pady=(0, 0))

        remove_var = tk.BooleanVar(value=False)
        remove_group = tk.Frame(header_row, bg=CARD_BG)
        remove_group.pack(side="right")
        remove_checkbox = ttk.Checkbutton(
            remove_group,
            text=tr("sort.removal", self.language),
            variable=remove_var,
            style="Removal.TCheckbutton",
        )
        remove_checkbox.pack(side="left")
        remove_help = make_help_button(
            remove_group,
            self._tooltips,
            lambda: tr("sort.removal_help", self.language),
            bg=CARD_BG,
            border="#3a3a3a",
            normal_fg=MUTED,
            active_fg=ACCENT,
        )
        remove_help.pack(side="left", padx=(2, 0))

        cover = tk.Label(inner, bg=CARD_BG, bd=0)
        cover.grid(row=1, column=0, pady=(0, 0))
        inner.bind("<Configure>", self._on_card_resize)

        title = CopyableText(
            inner,
            text="",
            font=self._title_font,
            fg=TEXT,
            bg=CARD_BG,
            justify="center",
            height=TITLE_MAX_LINES,
            width=34,
            wrap="word",
            takefocus=1,
        )
        title.grid(row=2, column=0, sticky="ew")

        artist = CopyableText(
            inner,
            text="",
            font=FONT_ARTIST,
            fg=MUTED,
            bg=CARD_BG,
            justify="center",
            height=1,
            width=38,
            wrap="word",
            pady=1,
            takefocus=1,
        )
        artist.grid(row=3, column=0, sticky="ew")

        meta = tk.Label(
            inner,
            text="",
            font=FONT_META,
            fg=MUTED,
            bg=CARD_BG,
            wraplength=320,
            justify="center",
        )
        meta.grid(row=4, column=0)

        elo = tk.Label(
            inner,
            text="",
            font=FONT_CARD_ELO,
            fg=MUTED,
            bg=CARD_BG,
        )
        elo.grid(row=5, column=0, pady=(0, CARD_ELO_BOTTOM_PAD))

        button = ttk.Button(
            inner,
            text=tr("sort.vote", self.language),
            style="Vote.TButton",
            command=lambda: self._vote(side),
        )
        button.grid(
            row=7,
            column=0,
            pady=(CARD_VOTE_BUTTON_PAD_Y, CARD_VOTE_BUTTON_PAD_Y),
        )

        play_row = tk.Frame(inner, bg=CARD_BG)
        play_row.grid(row=8, column=0, pady=(CARD_PLAY_ROW_TOP_PAD, 0))

        play0 = ttk.Button(
            play_row,
            text=tr("sort.play_start", self.language),
            style="Play.TButton",
            command=lambda: self._play(side, 0),
        )
        play0.pack(side="left", padx=(0, 6))

        play1 = ttk.Button(
            play_row,
            text=tr("sort.play_minute", self.language),
            style="Play.TButton",
            command=lambda: self._play(side, 60000),
        )
        play1.pack(side="left", padx=(0, 6))

        play_quarter = ttk.Button(
            play_row,
            text=tr("sort.play_quarter", self.language),
            style="Play.TButton",
            command=lambda: self._play_quarter(side),
        )
        play_quarter.pack(side="left")

        vote_key = "vote_left" if side == "left" else "vote_right"
        start_key = "play_start_left" if side == "left" else "play_start_right"
        minute_key = "play_minute_left" if side == "left" else "play_minute_right"
        quarter_key = (
            "play_quarter_left" if side == "left" else "play_quarter_right"
        )
        self._tooltips.register_hover(
            button,
            lambda key=vote_key: tr(
                "sort.tip_vote",
                self.language,
                shortcut=shortcut_display(key),
            ),
        )
        self._tooltips.register_hover(
            play0,
            lambda key=start_key: tr(
                "sort.tip_play_start",
                self.language,
                shortcut=shortcut_display(key),
            ),
        )
        self._tooltips.register_hover(
            play1,
            lambda key=minute_key: tr(
                "sort.tip_play_minute",
                self.language,
                shortcut=shortcut_display(key),
            ),
        )
        self._tooltips.register_hover(
            play_quarter,
            lambda key=quarter_key: tr(
                "sort.tip_play_quarter",
                self.language,
                percent=PLAY_QUARTER_START_PERCENT,
                shortcut=shortcut_display(key),
            ),
        )

        return {
            "frame": frame,
            "inner": inner,
            "remove_var": remove_var,
            "header_row": header_row,
            "remove_group": remove_group,
            "remove_checkbox": remove_checkbox,
            "remove_help": remove_help,
            "cover": cover,
            "title": title,
            "artist": artist,
            "meta": meta,
            "elo": elo,
            "button": button,
            "play_row": play_row,
            "play0": play0,
            "play_quarter": play_quarter,
            "play1": play1,
        }

    def _build_layout(self) -> None:
        self.container = tk.Frame(self.root, bg=BASE_BG)
        self.container.pack(fill="both", expand=True)
        layout = tk.Frame(self.container, bg=BASE_BG)
        layout.pack(fill="both", expand=True)
        # Header and main content share the same two grid columns, so the vertical
        # split above the ranking falls exactly on the ranking/comparison boundary
        # (also when the ranking narrows responsively).
        layout.grid_columnconfigure(0, weight=0)
        layout.grid_columnconfigure(1, weight=1)
        layout.grid_rowconfigure(2, weight=1)

        # Left header part (above the ranking): playlist name, ID and counters.
        header_left = tk.Frame(layout, bg=BASE_BG)
        header_left.grid(
            row=0, column=0, sticky="nsew", padx=(16, 12), pady=(16, 6)
        )
        self._header_title_text: Optional[str] = None
        self.title_label = CopyableText(
            header_left,
            text=self.playlist_name,
            font=FONT_TITLE,
            fg=TEXT,
            bg=BASE_BG,
            height=1,
            width=1,
            wrap="none",
            justify="left",
            takefocus=1,
        )
        self.title_label.pack(side="top", fill="x", anchor="w")
        CopyableText(
            header_left,
            textvariable=self.header_stats_var,
            font=FONT_SUBTITLE,
            fg=MUTED,
            bg=BASE_BG,
            height=1,
            width=1,
            wrap="none",
            takefocus=1,
        ).pack(side="top", fill="x", anchor="w", pady=(2, 0))
        header_left.bind("<Configure>", self._on_header_left_configure)

        # Right header part (above the cards): actions + language, below them
        # pairing + auto-pause/pause, and below that playback status.
        header_right = tk.Frame(layout, bg=BASE_BG)
        header_right.grid(
            row=0, column=1, sticky="nsew", padx=(0, 24), pady=(16, 6)
        )
        header_top = tk.Frame(header_right, bg=BASE_BG)
        header_top.pack(side="top", fill="x")
        header_actions = tk.Frame(header_top, bg=BASE_BG)
        header_actions.pack(side="left", anchor="w")
        if self._on_back_callback is not None:
            self.back_button = ttk.Button(
                header_actions,
                text=tr("sort.back", self.language),
                style="Back.TButton",
                command=self._request_back,
            )
            self.back_button.pack(side="left", padx=(0, 10))
            auto_open_group = tk.Frame(header_actions, bg=BASE_BG)
            auto_open_group.pack(side="left", padx=(0, 10))
            self.auto_open_checkbox = tk.Checkbutton(
                auto_open_group,
                text=tr("sort.auto_open", self.language),
                variable=self.auto_open_var,
                command=self._save_auto_open_preference,
                font=FONT_SMALL,
                fg=MUTED,
                bg=BASE_BG,
                activeforeground=TEXT,
                activebackground=BASE_BG,
                selectcolor="#2b2b2b",
                highlightthickness=0,
                bd=0,
                padx=4,
            )
            self.auto_open_checkbox.pack(side="left")
            auto_open_help = make_help_button(
                auto_open_group,
                self._tooltips,
                lambda: tr("sort.auto_open_help", self.language),
                bg=BASE_BG,
            )
            auto_open_help.pack(side="left", padx=(2, 0))
            self.auto_open_help = auto_open_help
        self.import_button = ttk.Button(
            header_actions,
            text=tr("sort.import_comparisons", self.language),
            style="Back.TButton",
            command=self._import_comparisons,
        )
        self.import_button.pack(side="left")
        self._tooltips.register_hover(
            self.import_button,
            lambda: tr("sort.tip_import", self.language),
        )
        self.language_toggle = LanguageToggle(
            header_top, self.language, self._language_selected
        )
        self.language_toggle.pack(side="right", anchor="ne", padx=(10, 0))
        self.tooltips_toggle = TooltipToggle(
            header_top,
            self._tooltips_enabled,
            self._tooltips_selected,
            self.language,
            bg=BASE_BG,
        )
        self.tooltips_toggle.pack(side="right", anchor="ne", padx=(8, 0))

        header_controls = tk.Frame(header_right, bg=BASE_BG)
        header_controls.pack(side="top", fill="x", pady=(6, 0))
        matchmaking_row = tk.Frame(header_controls, bg=BASE_BG)
        matchmaking_row.pack(side="left", anchor="w")
        self.matchmaking_label = tk.Label(
            matchmaking_row,
            text=tr("sort.matchmaking", self.language),
            font=FONT_SMALL,
            fg=MUTED,
            bg=BASE_BG,
        )
        self.matchmaking_label.pack(side="left", padx=(0, 4))
        self.matchmaking_selector = ttk.Combobox(
            matchmaking_row,
            textvariable=self.matchmaking_var,
            values=self._matchmaking_labels,
            state="readonly",
            width=31,
        )
        self.matchmaking_selector.pack(side="left")
        matchmaking_help = make_help_button(
            matchmaking_row,
            self._tooltips,
            lambda: tr("sort.matchmaking_help", self.language),
            bg=BASE_BG,
        )
        matchmaking_help.pack(side="left", padx=(3, 0))
        self.matchmaking_help = matchmaking_help
        self.matchmaking_selector.bind(
            "<<ComboboxSelected>>", self._on_matchmaking_selected
        )
        self.matchmaking_selector.bind(
            "<Button-1>", self._on_matchmaking_clicked, add="+"
        )
        self.matchmaking_selector.bind(
            "<FocusIn>", self._on_matchmaking_focus_in, add="+"
        )
        pause_controls = tk.Frame(header_controls, bg=BASE_BG)
        pause_controls.pack(side="right", anchor="e")
        auto_pause_group = tk.Frame(pause_controls, bg=BASE_BG)
        auto_pause_group.pack(side="left", padx=(0, 6))
        self.auto_pause_checkbox = tk.Checkbutton(
            auto_pause_group,
            text=tr("sort.auto_pause", self.language),
            variable=self.auto_pause_var,
            command=self._save_auto_pause_preference,
            font=FONT_SMALL,
            fg=MUTED,
            bg=BASE_BG,
            activeforeground=TEXT,
            activebackground=BASE_BG,
            selectcolor="#2b2b2b",
            highlightthickness=0,
            bd=0,
            padx=4,
        )
        self.auto_pause_checkbox.pack(side="left")
        auto_pause_help = make_help_button(
            auto_pause_group,
            self._tooltips,
            lambda: tr("sort.auto_pause_help", self.language),
            bg=BASE_BG,
        )
        auto_pause_help.pack(side="left", padx=(2, 0))
        self.auto_pause_help = auto_pause_help
        self.pause_button = ttk.Button(
            pause_controls,
            text=tr("sort.pause", self.language),
            style="Pause.TButton",
            command=self._pause,
        )
        self.pause_button.pack(side="left")
        self._tooltips.register_hover(
            self.pause_button,
            lambda: tr(
                "sort.tip_pause",
                self.language,
                shortcut=shortcut_display("pause"),
            ),
        )
        self.playback_status_label = CopyableText(
            header_right,
            textvariable=self.playback_status_var,
            font=FONT_SMALL,
            fg=MUTED,
            bg=BASE_BG,
            height=1,
            width=58,
            wrap="none",
            justify="right",
            takefocus=1,
        )
        self.playback_status_label.pack(side="top", anchor="e", pady=(4, 0))

        separator = tk.Frame(layout, bg=CARD_BORDER, height=1)
        separator.grid(
            row=1, column=0, columnspan=2, sticky="ew", padx=(16, 24)
        )

        # Left column: ranking for the full height, below the header.
        self.ranking_panel = self._make_ranking_panel(layout)
        self.ranking_panel.grid(
            row=2, column=0, sticky="nsew", padx=(16, 12), pady=(8, 12)
        )

        # Right column: comparison cards on top, controls below them.
        right = tk.Frame(layout, bg=BASE_BG)
        right.grid(
            row=2, column=1, sticky="nsew", padx=(0, 24), pady=(8, 12)
        )

        # Pack controls first (side="bottom") so the cards get all remaining space.
        controls = self._build_controls(right)
        controls.pack(side="bottom", fill="x", pady=(10, 0))

        comparison = tk.Frame(right, bg=BASE_BG)
        comparison.pack(side="top", fill="both", expand=True)
        comparison.grid_columnconfigure(0, weight=1, uniform="cards")
        comparison.grid_columnconfigure(2, weight=1, uniform="cards")
        comparison.grid_columnconfigure(1, weight=0)
        comparison.grid_rowconfigure(0, weight=1)

        self.cards["left"] = self._make_card(comparison, "left")
        self.cards["left"]["frame"].grid(row=0, column=0, sticky="nsew")
        versus = tk.Frame(comparison, bg=BASE_BG)
        versus.grid(row=0, column=1, padx=16, sticky="ns")
        versus.grid_columnconfigure(0, weight=1)
        versus.grid_rowconfigure(0, weight=1)
        versus.grid_rowconfigure(2, weight=1)
        versus_center = tk.Frame(versus, bg=BASE_BG)
        versus_center.grid(row=1, column=0)
        tk.Label(
            versus_center, text="VS", font=FONT_VS, fg=MUTED, bg=BASE_BG
        ).pack()
        self.draw_button = ttk.Button(
            versus_center,
            text=tr("sort.draw", self.language),
            style="Draw.TButton",
            command=lambda: self._vote("draw"),
        )
        self.draw_button.pack(pady=(12, 0))
        self._tooltips.register_hover(
            self.draw_button,
            lambda: tr(
                "sort.tip_draw",
                self.language,
                shortcut=shortcut_display("draw"),
            ),
        )
        self.undo_button = ttk.Button(
            versus,
            text=tr("sort.undo", self.language),
            style="Back.TButton",
            command=self._undo,
        )
        self.undo_button.grid(row=3, column=0, pady=(0, 2))
        self._tooltips.register_hover(
            self.undo_button,
            lambda: tr(
                "sort.tip_undo",
                self.language,
                shortcut=shortcut_display("undo"),
            ),
        )
        self.cards["right"] = self._make_card(comparison, "right")
        self.cards["right"]["frame"].grid(row=0, column=2, sticky="nsew")
        self.container.bind("<Configure>", self._on_container_configure)

    def _on_container_configure(self, event) -> None:
        if getattr(self, "_shutdown", False):
            return
        width = fit_ranking_width(int(event.width))
        current = self._ranking_width()
        if width == self._pending_ranking_width and width == current:
            return
        self._pending_ranking_width = width
        if width == current:
            self._cancel_after_job("_ranking_resize_job")
            return
        self._schedule_ranking_resize()

    def _cancel_after_job(self, attribute: str) -> None:
        """Cancel a scheduled `after` job (trailing debounce resize)."""
        job = getattr(self, attribute, None)
        if job is None:
            return
        setattr(self, attribute, None)
        try:
            self.root.after_cancel(job)
        except (AttributeError, tk.TclError):
            pass

    def _schedule_ranking_resize(self) -> None:
        if getattr(self, "_shutdown", False):
            return
        # Trailing debounce: every <Configure> resets the timer, so the full
        # ranking render runs once after dragging ends.
        self._cancel_after_job("_ranking_resize_job")
        try:
            self._ranking_resize_job = self.root.after(
                RANKING_RESIZE_DELAY_MS, self._on_ranking_resize_timer
            )
        except tk.TclError:
            self._ranking_resize_job = None

    def _on_ranking_resize_timer(self) -> None:
        self._ranking_resize_job = None
        if getattr(self, "_shutdown", False):
            return
        if primary_mouse_button_down():
            self._schedule_ranking_resize()
            return
        self._apply_responsive_ranking_width()

    def _apply_responsive_ranking_width(self) -> None:
        self._ranking_resize_job = None
        if getattr(self, "_shutdown", False):
            return
        width = int(
            getattr(self, "_pending_ranking_width", self._ranking_width())
        )
        if width == self._ranking_width():
            return
        self._ranking_canvas_width = width
        try:
            self.ranking_canvas.configure(width=width)
            self.ranking_header_canvas.configure(width=width)
        except tk.TclError:
            return
        self._render_ranking()

    def _ranking_width(self) -> int:
        return int(getattr(self, "_ranking_canvas_width", RANKING_CANVAS_WIDTH))

    def _on_header_left_configure(self, event) -> None:
        width = max(80, int(event.width) - 2)
        fitted = fit_title_lines(
            self.playlist_name,
            width,
            self._header_title_font.measure,
            max_lines=1,
            ellipsis="…",
        )
        if fitted != self._header_title_text:
            self._header_title_text = fitted
            self.title_label.set_text(fitted, copy_text=self.playlist_name)

    def _build_controls(self, parent: tk.Frame) -> tk.Frame:
        """Compact control panel (progress, actions, notices) below the cards.

        Panel height is fixed: all notices have space reserved upfront,
        so their appearance does not move the cards or the ranking.
        """
        controls = tk.Frame(
            parent,
            bg=PANEL_BG,
            padx=24,
            pady=10,
            highlightbackground=CARD_BORDER,
            highlightthickness=1,
        )

        progress_row = tk.Frame(controls, bg=PANEL_BG)
        progress_row.pack(fill="x")
        CopyableText(
            progress_row,
            textvariable=self.progress_text_var,
            font=FONT_SMALL,
            fg=TEXT,
            bg=PANEL_BG,
            height=1,
            width=45,
            wrap="none",
            takefocus=1,
        ).pack(side="left")
        CopyableText(
            progress_row,
            textvariable=self.percent_var,
            font=FONT_STATUS,
            fg=ACCENT,
            bg=PANEL_BG,
            height=1,
            width=6,
            wrap="none",
            justify="right",
            takefocus=1,
        ).pack(side="right")
        CopyableText(
            progress_row,
            textvariable=self.stats_text_var,
            font=FONT_SMALL,
            fg=MUTED,
            bg=PANEL_BG,
            height=1,
            width=60,
            wrap="none",
            justify="right",
            takefocus=1,
        ).pack(side="right", padx=(0, 1))

        self.progress_bar = ttk.Progressbar(
            controls,
            variable=self.progress_var,
            maximum=100.0,
            mode="determinate",
            style="Green.Horizontal.TProgressbar",
        )
        self.progress_bar.pack(fill="x", pady=(4, 8))

        action_row = tk.Frame(controls, bg=PANEL_BG)
        action_row.pack(fill="x")
        self.publish_button = ttk.Button(
            action_row,
            text=tr("sort.publish", self.language),
            style="PublishIdle.TButton",
            command=self._publish,
        )
        self.publish_button.pack(side="left")
        self.reset_button = ttk.Button(
            action_row,
            text=tr("sort.reset_ratings", self.language),
            style="Reset.TButton",
            command=self._reset_ratings,
        )
        self.reset_button.pack(side="right", padx=(8, 0))
        self.reset_removal_button = ttk.Button(
            action_row,
            text=tr("sort.reset_marks", self.language),
            style="Reset.TButton",
            command=self._reset_removal_marks,
        )
        self.reset_removal_button.pack(side="right", padx=(8, 0))
        self._tooltips.register_hover(
            self.publish_button,
            lambda: tr("sort.tip_publish", self.language),
        )
        self._tooltips.register_hover(
            self.reset_button,
            lambda: tr("sort.tip_reset_ratings", self.language),
        )
        self._tooltips.register_hover(
            self.reset_removal_button,
            lambda: tr("sort.tip_reset_marks", self.language),
        )
        # Ready status: always one line (shortened with an ellipsis).
        ready_notice = FixedLinesLabel(
            action_row,
            variable=self.ready_text_var,
            font=self._status_font,
            max_lines=1,
            bg=PANEL_BG,
            fg=TEXT,
        )
        ready_notice.frame.pack(
            side="left", fill="x", expand=True, padx=(14, 0)
        )
        self.ready_label = ready_notice.label

        # Shared fixed notice area for publish/reset (2 lines).
        # Both labels coexist in the same grid cell;
        # the one set most recently is shown on top (lift).
        notice = tk.Frame(controls, bg=PANEL_BG, height=self._notice_height)
        notice.pack_propagate(False)
        notice.pack(fill="x", pady=(4, 0))
        notice.grid_rowconfigure(0, weight=1)
        notice.grid_columnconfigure(0, weight=1)
        publish_notice = FixedLinesLabel(
            notice,
            variable=self.publish_status_var,
            font=self._small_font,
            max_lines=NOTICE_LINES,
            bg=PANEL_BG,
        )
        publish_notice.frame.grid(row=0, column=0, sticky="nsew")
        reset_notice = FixedLinesLabel(
            notice,
            variable=self.reset_status_var,
            font=self._small_font,
            max_lines=NOTICE_LINES,
            bg=PANEL_BG,
        )
        reset_notice.frame.grid(row=0, column=0, sticky="nsew")
        import_notice = FixedLinesLabel(
            notice,
            variable=self.import_status_var,
            font=self._small_font,
            max_lines=NOTICE_LINES,
            bg=PANEL_BG,
        )
        import_notice.frame.grid(row=0, column=0, sticky="nsew")
        undo_notice = FixedLinesLabel(
            notice,
            variable=self.undo_status_var,
            font=self._small_font,
            max_lines=NOTICE_LINES,
            bg=PANEL_BG,
        )
        undo_notice.frame.grid(row=0, column=0, sticky="nsew")
        self.publish_status_label = publish_notice.label
        self.reset_status_label = reset_notice.label
        self.import_status_label = import_notice.label
        self.undo_status_label = undo_notice.label
        self._notice_frames = {
            "publish": publish_notice.frame,
            "reset": reset_notice.frame,
            "import": import_notice.frame,
            "undo": undo_notice.frame,
        }
        self._refresh_notice()

        last_vote_notice = FixedLinesLabel(
            controls,
            variable=self.last_vote_var,
            font=self._small_font,
            max_lines=NOTICE_LINES,
            bg=PANEL_BG,
            fg=TEXT,
            anchor="nw",
        )
        last_vote_notice.frame.pack(fill="x", pady=(2, 0))
        self.last_vote_label = last_vote_notice.label
        return controls

    def _make_ranking_panel(self, parent: tk.Frame) -> tk.Frame:
        panel = tk.Frame(
            parent,
            bg=PANEL_BG,
            highlightbackground=CARD_BORDER,
            highlightthickness=1,
        )
        ranking_header = tk.Frame(panel, bg=PANEL_BG)
        ranking_header.pack(fill="x", padx=12, pady=(10, 6))
        self.ranking_title_label = tk.Label(
            ranking_header,
            text=tr("ranking.title", self.language),
            font=FONT_STATUS,
            fg=TEXT,
            bg=PANEL_BG,
            anchor="w",
        )
        self.ranking_title_label.pack(side="left")

        # F23: small search field next to the ranking header.
        self._search_placeholder_active = True
        self.search_var = tk.StringVar(
            master=self.root,
            value=tr("ranking.search_placeholder", self.language),
        )
        self.search_entry = tk.Entry(
            ranking_header,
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
        self.search_entry.pack(side="right", padx=(8, 0))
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

        # F24: Spotify attribution in the ranking panel footer (white logo on #121212,
        # 14 px exclusion zone = half the icon height).
        branding_footer = tk.Frame(panel, bg=BASE_BG)
        branding_footer.pack(side="bottom", fill="x")
        self.spotify_link = SpotifyLink(
            branding_footer,
            background=BASE_BG,
            playlist_id=self.session.playlist_id,
        )
        self.spotify_link.pack(side="left", padx=14, pady=14)
        self.branding_footer = branding_footer

        list_frame = tk.Frame(panel, bg=PANEL_BG)
        list_frame.pack(fill="both", expand=True, padx=(8, 4), pady=(0, 8))

        header_canvas = tk.Canvas(
            list_frame,
            bg=PANEL_BG,
            highlightthickness=0,
            bd=0,
            width=self._ranking_width(),
            height=RANKING_HEADER_HEIGHT,
        )
        header_canvas.pack(fill="x")
        self.ranking_header_canvas = header_canvas

        canvas = tk.Canvas(
            list_frame,
            bg=PANEL_BG,
            highlightthickness=0,
            bd=0,
            width=self._ranking_width(),
            height=200,
            yscrollincrement=RANKING_ROW_HEIGHT,
        )
        scrollbar = ttk.Scrollbar(
            list_frame,
            orient="vertical",
            command=canvas.yview,
            style="Ranking.Vertical.TScrollbar",
        )
        canvas.configure(yscrollcommand=scrollbar.set)
        canvas.pack(side="left", fill="both", expand=True)
        scrollbar.pack(side="right", fill="y")
        # When the panel height changes, scrollregion must follow the window.
        canvas.bind(
            "<Configure>", lambda e: self._update_ranking_scrollregion(e.height)
        )
        canvas.bind("<MouseWheel>", self._on_ranking_mousewheel)
        canvas.bind("<Button-4>", lambda _e: self._scroll_ranking(-3))
        canvas.bind("<Button-5>", lambda _e: self._scroll_ranking(3))
        canvas.bind("<Button-1>", self._start_ranking_selection)
        canvas.bind("<B1-Motion>", self._update_ranking_selection)
        canvas.bind("<Control-c>", self._copy_ranking_selection)
        canvas.bind("<Control-C>", self._copy_ranking_selection)
        self.ranking_canvas = canvas
        self.ranking_scrollbar = scrollbar
        return panel

    def _update_ranking_scrollregion(self, view_height: Optional[int] = None) -> None:
        """Set scrollregion to at least the visible list area.

        When the region is lower than the window (short list), Tk allows scrolling
        the view above the first row and shows empty space. A region at least as
        tall as the window completely disables scrolling in that case.
        """
        canvas = self.ranking_canvas
        if view_height is None:
            view_height = canvas.winfo_height()
        view_height = max(1, int(view_height))
        content = int(self._ranking_content_height)
        canvas.configure(
            scrollregion=(0, 0, self._ranking_width(), max(content, view_height))
        )
        if content <= view_height:
            canvas.yview_moveto(0.0)

    def _scroll_ranking(self, units: int) -> str:
        canvas = self.ranking_canvas
        top, bottom = canvas.yview()
        # At the edge (or when the list fits in the window) there is nowhere to scroll.
        if (units < 0 and top <= 1e-9) or (units > 0 and bottom >= 1.0 - 1e-9):
            return "break"
        canvas.yview_scroll(units, "units")
        return "break"

    def _on_ranking_mousewheel(self, event) -> str:
        if event.delta:
            return self._scroll_ranking(-3 if event.delta > 0 else 3)
        return "break"

    # -- F23: track search in the ranking ---------------------------------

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
            self.search_var.set(tr("ranking.search_placeholder", self.language))
            self.search_entry.configure(fg=MUTED)
        except (AttributeError, tk.TclError):
            pass

    def _set_search_no_results(self, active: bool) -> None:
        """F23: red search field border when Enter found no matches."""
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

    def _on_search_text_changed(self, *_args) -> None:
        if getattr(self, "_search_placeholder_active", False):
            return
        active_query = getattr(self, "_search_query", None)
        has_highlight = getattr(self, "_search_match_key", None) is not None
        no_results = getattr(self, "_search_no_results", False)
        if active_query is None and not has_highlight and not no_results:
            return
        try:
            value = self.search_var.get()
        except (AttributeError, tk.TclError):
            return
        if normalize_search_text(value) == (active_query or ""):
            return
        self._search_query = None
        self._search_match_key = None
        self._set_search_no_results(False)
        if has_highlight:
            self._render_ranking()

    def _search_matching_indices(self, query: str) -> List[int]:
        needle = normalize_search_text(query)
        if not needle:
            return []
        language = getattr(self, "language", "pl")
        tracks = getattr(self, "_ranking_tracks", None) or ()
        return [
            index
            for index, track in enumerate(tracks)
            if needle in ranking_search_text(track, language)
        ]

    def _blur_search_entry(self, target=None) -> bool:
        """F23: remove focus from the search field (Esc or click outside)."""
        if getattr(self, "search_entry", None) is None:
            return False
        candidates = []
        if target is not None and not self._is_search_entry_widget(target):
            candidates.append(target)
        for name in ("ranking_canvas", "container", "root"):
            widget = getattr(self, name, None)
            if widget is not None and widget not in candidates:
                candidates.append(widget)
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
        """F23: click outside the search field removes its focus; F20 closes tooltips."""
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

    def _on_search_enter(self, _event=None) -> str:
        return self._navigate_search(backward=False)

    def _on_search_shift_enter(self, _event=None) -> str:
        return self._navigate_search(backward=True)

    def _navigate_search(self, *, backward: bool) -> str:
        if getattr(self, "_search_placeholder_active", False):
            return "break"
        query = normalize_search_text(self.search_var.get())
        tracks = list(getattr(self, "_ranking_tracks", None) or ())
        previous_query = getattr(self, "_search_query", None)
        previous_key = getattr(self, "_search_match_key", None)
        if not query:
            self._search_query = None
            self._search_match_key = None
            self._set_search_no_results(False)
            if previous_key is not None:
                self._render_ranking()
            return "break"

        matches = self._search_matching_indices(query)
        if not matches:
            self._search_query = query
            self._search_match_key = None
            self._set_search_no_results(True)
            if previous_key is not None:
                self._render_ranking()
            return "break"

        match_keys = [tracks[index].track_key for index in matches]
        if previous_query == query and previous_key in match_keys:
            step = -1 if backward else 1
            next_position = (
                match_keys.index(previous_key) + step
            ) % len(matches)
        else:
            next_position = len(matches) - 1 if backward else 0
        chosen_index = matches[next_position]
        self._search_query = query
        self._search_match_key = tracks[chosen_index].track_key
        self._set_search_no_results(False)
        self._render_ranking()
        self._scroll_ranking_to_index(chosen_index)
        return "break"

    def _scroll_ranking_to_index(self, row_index: int) -> None:
        tracks = getattr(self, "_ranking_tracks", None) or ()
        if not tracks:
            return
        row_index = max(0, min(int(row_index), len(tracks) - 1))
        canvas = self.ranking_canvas
        try:
            view_height = max(1, int(canvas.winfo_height()))
        except (AttributeError, TypeError, ValueError, tk.TclError):
            view_height = RANKING_ROW_HEIGHT
        content_height = max(
            int(getattr(self, "_ranking_content_height", 0) or 0),
            len(tracks) * RANKING_ROW_HEIGHT,
        )
        if content_height <= view_height:
            canvas.yview_moveto(0.0)
            return
        region_height = max(content_height, view_height)
        row_center = row_index * RANKING_ROW_HEIGHT + RANKING_ROW_HEIGHT / 2.0
        top_pixel = row_center - view_height / 2.0
        max_top = content_height - view_height
        top_pixel = max(0.0, min(top_pixel, max_top))
        canvas.yview_moveto(top_pixel / region_height)

    # -- left ranking panel (F6, read-only) --------------------------------

    def _mini_placeholder_photo(self) -> ImageTk.PhotoImage:
        if self._mini_placeholder is None:
            image = Image.new(
                "RGB", (RANKING_COVER_SIZE, RANKING_COVER_SIZE), (44, 44, 48)
            )
            draw = ImageDraw.Draw(image)
            color = (130, 130, 138)
            draw.ellipse((3, 8, 8, 13), fill=color)
            draw.rectangle((7, 4, 9, 11), fill=color)
            draw.polygon([(9, 4), (13, 5), (13, 8), (9, 6)], fill=color)
            self._mini_placeholder = ImageTk.PhotoImage(image, master=self.root)
        return self._mini_placeholder

    def _mini_photo_from_path(self, path) -> Optional[ImageTk.PhotoImage]:
        try:
            with Image.open(path) as image:
                fitted = ImageOps.fit(
                    image.convert("RGB"),
                    (RANKING_COVER_SIZE, RANKING_COVER_SIZE),
                    method=Image.Resampling.LANCZOS,
                )
                return ImageTk.PhotoImage(fitted, master=self.root)
        except Exception:
            try:
                Path(path).unlink()
            except OSError:
                pass
            return None

    def _queue_mini_cover(self, url: str) -> None:
        if (
            not url
            or url in self._mini_photos
            or url in self._mini_failed
            or url in self._mini_requested
        ):
            return
        self._mini_requested.add(url)
        self._mini_fetch_queue.put(url)
        if not self._mini_fetching:
            self._mini_fetching = True
            worker = threading.Thread(target=self._mini_cover_worker, daemon=True)
            worker.start()

    def _mini_cover_worker(self) -> None:
        while True:
            try:
                url = self._mini_fetch_queue.get_nowait()
            except queue.Empty:
                break
            path_str = None
            try:
                path = self.cover_cache.fetch_to_cache(url)
                if path is not None:
                    path_str = str(path)
            except Exception:
                path_str = None
            self._mini_result_queue.put((url, path_str))
        self._mini_result_queue.put(("__done__", None))

    def _drain_mini_cover_results(self) -> None:
        while True:
            try:
                url, path_str = self._mini_result_queue.get_nowait()
            except queue.Empty:
                break
            if url == "__done__":
                self._mini_fetching = False
                if not self._mini_fetch_queue.empty():
                    self._mini_fetching = True
                    worker = threading.Thread(
                        target=self._mini_cover_worker, daemon=True
                    )
                    worker.start()
                continue
            self._mini_requested.discard(url)
            if path_str is None:
                self._mini_failed.add(url)
                continue
            photo = self._mini_photo_from_path(path_str)
            if photo is None:
                self._mini_failed.add(url)
                continue
            self._mini_photos[url] = photo
            for item_id in self._ranking_photo_items.get(url, []):
                try:
                    self.ranking_canvas.itemconfigure(item_id, image=photo)
                except tk.TclError:
                    pass

    def _render_ranking(self) -> None:
        canvas = self.ranking_canvas
        canvas_width = self._ranking_width()
        try:
            old_view = float(canvas.yview()[0])
        except tk.TclError:
            old_view = 0.0

        rows = self.session.repo.get_ranked_tracks(self.session.playlist_id)
        self._ranking_tracks = rows
        self._ranking_copy_rows = []
        self._ranking_selection_start = None
        self._ranking_selection_end = None
        canvas.delete("all")
        self._ranking_photo_items = {}

        presorted = (
            self.session.repo.get_playlist_rating_mode(self.session.playlist_id)
            == "presorted"
        )
        self._render_ranking_headers(presorted)

        if not rows:
            canvas.create_text(
                canvas_width // 2,
                26,
                text=tr("ranking.empty", self.language),
                font=self._ranking_font,
                fill=MUTED,
                tags=("ranking_empty",),
            )
            self._ranking_content_height = RANKING_ROW_HEIGHT * 2
            self._update_ranking_scrollregion()
            canvas.yview_moveto(0.0)
            return

        search_key = getattr(self, "_search_match_key", None)
        if search_key is not None and not any(
            track.track_key == search_key for track in rows
        ):
            self._search_match_key = None
            search_key = None

        current_keys = set()
        if self.session.left is not None:
            current_keys.add(self.session.left.track_key)
        if self.session.right is not None:
            current_keys.add(self.session.right.track_key)
        initial_rating = self.session.elo_config.initial_rating
        start_positions = (
            self.session.repo.get_ranking_start_positions(self.session.playlist_id)
            if presorted
            else {}
        )
        cover_x = (
            RANKING_PRESORTED_COVER_X if presorted else RANKING_DEFAULT_COVER_X
        )
        text_x = RANKING_PRESORTED_TEXT_X if presorted else RANKING_TEXT_X
        text_max_width = ranking_text_max_width(canvas_width, presorted)

        for index, track in enumerate(rows):
            position = index + 1
            y = index * RANKING_ROW_HEIGHT
            center_y = y + RANKING_ROW_HEIGHT // 2
            if track.track_key in current_keys:
                canvas.create_rectangle(
                    0,
                    y,
                    canvas_width,
                    y + RANKING_ROW_HEIGHT,
                    fill=RANKING_ROW_BG,
                    outline="",
                    tags=("ranking_current", f"key:{track.track_key}"),
                )
            if search_key is not None and track.track_key == search_key:
                canvas.create_rectangle(
                    0,
                    y,
                    canvas_width,
                    y + RANKING_ROW_HEIGHT,
                    fill=RANKING_SEARCH_ROW_BG,
                    outline="",
                    tags=("ranking_search_hit", f"key:{track.track_key}"),
                )

            # Position number is shown in both modes; position change only in presorted.
            canvas.create_text(
                RANKING_POSITION_RIGHT_X,
                center_y,
                anchor="e",
                text=format_ranking_position(position),
                font=self._ranking_font,
                fill=TEXT,
                tags=("ranking_position", f"key:{track.track_key}"),
            )
            if presorted:
                # F15 (previously): position change arrow.
                # arrow, arrow_color = ranking_position_arrow(
                #     position, start_positions.get(track.track_key)
                # )
                # canvas.create_text(
                #     RANKING_ARROW_CENTER_X,
                #     center_y,
                #     anchor="center",
                #     text=arrow,
                #     font=self._ranking_arrow_font,
                #     fill=arrow_color,
                #     tags=("ranking_arrow", f"key:{track.track_key}"),
                # )
                change_text, change_color = ranking_position_change(
                    position, start_positions.get(track.track_key)
                )
                canvas.create_text(
                    RANKING_CHANGE_CENTER_X,
                    center_y,
                    anchor="center",
                    text=change_text,
                    font=self._ranking_change_font,
                    fill=change_color,
                    tags=("ranking_change", f"key:{track.track_key}"),
                )

            label = format_ranking_label(track, self.language)
            fitted_label = fit_title_lines(
                label,
                text_max_width,
                self._ranking_font.measure,
                max_lines=1,
                ellipsis="…",
            )
            url = None if track.is_local else track.image_url
            if url:
                photo = self._mini_photos.get(url)
                if photo is None:
                    photo = self._mini_placeholder_photo()
                    self._queue_mini_cover(url)
            else:
                photo = self._mini_placeholder_photo()
            image_id = canvas.create_image(
                cover_x,
                center_y,
                anchor="w",
                image=photo,
                tags=("ranking_cover", f"key:{track.track_key}"),
            )
            if url:
                self._ranking_photo_items.setdefault(url, []).append(image_id)

            canvas.create_text(
                text_x,
                center_y,
                anchor="w",
                text=fitted_label,
                font=self._ranking_font,
                fill=TEXT,
                tags=("ranking_label", f"key:{track.track_key}"),
            )
            if track.marked_for_removal:
                canvas.create_line(
                    text_x,
                    center_y,
                    text_x + self._ranking_font.measure(fitted_label),
                    center_y,
                    fill=TEXT,
                    width=1,
                    tags=("ranking_strikethrough", f"key:{track.track_key}"),
                )
            color = ranking_elo_color(
                track,
                initial_rating,
                self._ranking_highlights.get(track.track_key),
            )
            elo_text, games_text = format_ranking_elo_parts(track)
            (
                elo_left_x,
                elo_right_x,
                games_left_x,
                games_right_x,
            ) = ranking_elo_games_positions(
                elo_text,
                games_text,
                self._ranking_elo_font.measure,
                canvas_width=canvas_width,
            )
            label_right_x = text_x + self._ranking_font.measure(fitted_label)
            self._ranking_copy_rows.append(
                {
                    "text": f"{fitted_label}\t{elo_text} {games_text}",
                    "label": fitted_label,
                    "elo": elo_text,
                    "games": games_text,
                    "label_x": text_x,
                    "label_right_x": label_right_x,
                    "elo_left_x": elo_left_x,
                    "elo_right_x": elo_right_x,
                    "games_left_x": games_left_x,
                    "games_right_x": games_right_x,
                }
            )
            canvas.create_text(
                games_left_x,
                center_y,
                anchor="w",
                text=games_text,
                font=self._ranking_elo_font,
                fill=TEXT,
                tags=("ranking_games", f"key:{track.track_key}"),
            )
            canvas.create_text(
                elo_right_x,
                center_y,
                anchor="e",
                text=elo_text,
                font=self._ranking_elo_font,
                fill=color,
                tags=("ranking_elo", f"key:{track.track_key}"),
            )

        self._ranking_content_height = len(rows) * RANKING_ROW_HEIGHT
        self._update_ranking_scrollregion()
        view_height = max(1, int(canvas.winfo_height()))
        region_height = max(self._ranking_content_height, view_height)
        if region_height > view_height:
            max_top = (region_height - view_height) / region_height
            canvas.yview_moveto(max(0.0, min(old_view, max_top)))
        else:
            canvas.yview_moveto(0.0)

    def _ranking_text_offset(self, text: str, x: float, start_x: float) -> int:
        local_x = max(0.0, x - start_x)
        for index in range(1, len(text) + 1):
            midpoint = self._ranking_font.measure(text[:index])
            if local_x < midpoint:
                return index - 1
        return len(text)

    def _ranking_selection_point(self, event):
        if not self._ranking_copy_rows:
            return None
        canvas = self.ranking_canvas
        y = canvas.canvasy(event.y)
        row_index = int(y // RANKING_ROW_HEIGHT)
        if row_index < 0 or row_index >= len(self._ranking_copy_rows):
            return None
        x = canvas.canvasx(event.x)
        row = self._ranking_copy_rows[row_index]
        label = row["label"]
        elo = row["elo"]
        games = row["games"]
        if x <= row["label_right_x"]:
            offset = self._ranking_text_offset(label, x, row["label_x"])
        elif x < row["elo_left_x"]:
            offset = len(label) + 1
        elif x <= row["elo_right_x"]:
            offset = len(label) + 1 + self._ranking_text_offset(
                elo, x, row["elo_left_x"]
            )
        elif x < row["games_left_x"]:
            offset = len(label) + len(elo) + 2
        elif x <= row["games_right_x"]:
            offset = (
                len(label)
                + len(elo)
                + 2
                + self._ranking_text_offset(games, x, row["games_left_x"])
            )
        else:
            offset = len(row["text"])
        return row_index, max(0, min(len(row["text"]), offset))

    def _start_ranking_selection(self, event):
        point = self._ranking_selection_point(event)
        self._ranking_selection_start = point
        self._ranking_selection_end = point
        self.ranking_canvas.focus_set()
        self._draw_ranking_selection()
        return "break"

    def _update_ranking_selection(self, event):
        point = self._ranking_selection_point(event)
        if point is not None and self._ranking_selection_start is not None:
            self._ranking_selection_end = point
            self._draw_ranking_selection()
        return "break"

    def _draw_ranking_selection(self) -> None:
        canvas = self.ranking_canvas
        canvas_width = self._ranking_width()
        canvas.delete("ranking_selection")
        start = self._ranking_selection_start
        end = self._ranking_selection_end
        if start is None or end is None or start == end:
            return
        low, high = sorted((start[0], end[0]))
        for row_index in range(low, high + 1):
            y = row_index * RANKING_ROW_HEIGHT
            # U15/U16: selection starts at the label in the current layout
            # (in presorted it is shifted by the position change column).
            if row_index < len(self._ranking_copy_rows):
                text_x = self._ranking_copy_rows[row_index]["label_x"]
            else:
                text_x = RANKING_TEXT_X
            rectangle = canvas.create_rectangle(
                text_x - 3,
                y + 1,
                canvas_width - 2,
                y + RANKING_ROW_HEIGHT - 1,
                fill="#365d44",
                stipple="gray50",
                outline="",
                tags=("ranking_selection",),
            )
            try:
                canvas.tag_lower(rectangle, "ranking_label")
            except tk.TclError:
                pass

    def _copy_ranking_selection(self, _event=None):
        text = selected_ranking_text(
            self._ranking_copy_rows,
            self._ranking_selection_start,
            self._ranking_selection_end,
        )
        if text:
            self.ranking_canvas.clipboard_clear()
            self.ranking_canvas.clipboard_append(text)
        return "break"

    def _render_ranking_headers(self, presorted: bool) -> None:
        canvas = self.ranking_header_canvas
        canvas.delete("all")
        canvas_width = self._ranking_width()
        text_x = RANKING_PRESORTED_TEXT_X if presorted else RANKING_TEXT_X
        center_y = RANKING_HEADER_HEIGHT // 2
        canvas.create_text(
            RANKING_POSITION_RIGHT_X,
            center_y,
            anchor="e",
            text=tr("ranking.position", self.language),
            font=self._small_font,
            fill=MUTED,
            tags=("ranking_header", "ranking_position_header"),
        )
        canvas.create_text(
            text_x,
            center_y,
            anchor="w",
            text=tr("ranking.track", self.language),
            font=self._small_font,
            fill=MUTED,
            tags=("ranking_header", "ranking_track_header"),
        )
        canvas.create_text(
            canvas_width - RANKING_PADDING_X + 5,
            center_y,
            anchor="e",
            text=tr("ranking.elo_games", self.language),
            font=self._small_font,
            fill=MUTED,
            tags=("ranking_header", "ranking_elo_header"),
        )

    def _bind_events(self) -> None:
        if getattr(self, "_manage_window", True):
            self.root.protocol("WM_DELETE_WINDOW", self._on_close)
        for shortcut in SORT_SHORTCUTS:
            self.root.bind(
                shortcut.sequence,
                lambda _event, shortcut=shortcut: self._run_shortcut(
                    self._dispatch_shortcut, shortcut
                ),
            )
        self.root.bind("<Button-1>", self._on_root_click, add="+")
        self.root.bind("<Escape>", self._on_root_escape, add="+")

    def _dispatch_shortcut(self, shortcut) -> None:
        if shortcut.action == "vote":
            self._vote(shortcut.argument)
        elif shortcut.action == "pause":
            self._pause()
        elif shortcut.action == "play":
            side, position_ms = shortcut.argument
            self._play(side, position_ms)
        elif shortcut.action == "play_quarter":
            (side,) = shortcut.argument
            self._play_quarter(side)
        elif shortcut.action == "undo":
            self._undo()

    def _search_entry_has_focus(self) -> bool:
        entry = getattr(self, "search_entry", None)
        root = getattr(self, "root", None)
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

    def _run_shortcut(self, action, *args) -> str:
        # F23: typing and moving in the search field must not vote,
        # pause or start playback.
        if self._search_entry_has_focus():
            return "break"
        action(*args)
        return "break"

    # -- covers -------------------------------------------------------------

    def _on_card_resize(self, _event=None) -> None:
        if self._shutdown:
            return
        self._schedule_cover_resize()

    def _schedule_cover_resize(self) -> None:
        if self._shutdown:
            return
        # Trailing debounce: while the window is dragged the timer is reset,
        # and covers are recalculated only after resizing stops.
        self._cancel_after_job("_cover_resize_job")
        try:
            self._cover_resize_job = self.root.after(
                CARD_COVER_RESIZE_DELAY_MS, self._on_cover_resize_timer
            )
        except tk.TclError:
            self._cover_resize_job = None

    def _on_cover_resize_timer(self) -> None:
        self._cover_resize_job = None
        if self._shutdown:
            return
        if primary_mouse_button_down():
            self._schedule_cover_resize()
            return
        self._apply_responsive_cover_size()

    def _responsive_cover_size(self) -> int:
        card = self.cards.get("left") if getattr(self, "cards", None) else None
        if not card:
            return self.img_size
        inner = card.get("inner")
        fixed_keys = (
            "header_row",
            "title",
            "artist",
            "meta",
            "elo",
            "button",
            "play_row",
        )
        fixed_widgets = [card.get(key) for key in fixed_keys]
        if inner is None or any(widget is None for widget in fixed_widgets):
            return self.img_size
        inner_width = int(inner.winfo_width())
        inner_height = int(inner.winfo_height())
        if inner_width <= 1 or inner_height <= 1:
            return self.img_size
        chrome_height = sum(int(widget.winfo_reqheight()) for widget in fixed_widgets)
        chrome_height += (
            CARD_ELO_BOTTOM_PAD
            + CARD_PLAY_ROW_TOP_PAD
            + 2 * CARD_VOTE_BUTTON_PAD_Y
        )
        return fit_cover_size(
            inner_width,
            inner_height,
            chrome_height,
            self._base_img_size,
            MIN_CARD_COVER_SIZE,
        )

    def _apply_responsive_cover_size(self) -> None:
        self._cover_resize_job = None
        if self._shutdown:
            return
        new_size = self._responsive_cover_size()
        if new_size == self.img_size:
            return
        self.img_size = new_size
        self._placeholder_photos.clear()
        displayed = getattr(self, "_displayed_track", {})
        for side in ("left", "right"):
            if side in self.cards:
                self._load_cover(side, displayed.get(side))

    def _get_placeholder_font(self):
        font_size = max(
            10, min(20, int(round(20 * self.img_size / 300.0)))
        )
        if (
            self._placeholder_font is None
            or self._placeholder_font_size != font_size
        ):
            font = None
            for filename in ("segoeuib.ttf", "arialbd.ttf", "arial.ttf"):
                try:
                    font = ImageFont.truetype(filename, font_size)
                    break
                except OSError:
                    continue
            if font is None:
                font = ImageFont.load_default()
            self._placeholder_font = font
            self._placeholder_font_size = font_size
        return self._placeholder_font

    def _placeholder_photo(self, text: str) -> ImageTk.PhotoImage:
        key = (text, self.img_size)
        photo = self._placeholder_photos.get(key)
        if photo is not None:
            return photo

        image = Image.new("RGB", (self.img_size, self.img_size), (36, 36, 40))
        draw = ImageDraw.Draw(image)
        font = self._get_placeholder_font()
        try:
            bbox = draw.textbbox((0, 0), text, font=font)
        except Exception:
            bbox = (0, 0, 0, 0)
        text_w = bbox[2] - bbox[0]
        text_h = bbox[3] - bbox[1]
        x = (self.img_size - text_w) / 2 - bbox[0]
        y = (self.img_size - text_h) / 2 - bbox[1]
        draw.text((x, y), text, font=font, fill=(150, 150, 155))

        photo = ImageTk.PhotoImage(image)
        self._placeholder_photos[key] = photo
        return photo

    def _set_image(self, side: str, photo: ImageTk.PhotoImage) -> None:
        self.cards[side]["cover"].configure(image=photo)
        self._card_images[side] = photo

    def _photo_from_path(self, path) -> Optional[ImageTk.PhotoImage]:
        try:
            with Image.open(path) as image:
                rgb = image.convert("RGB")
                fitted = ImageOps.fit(
                    rgb,
                    (self.img_size, self.img_size),
                    method=Image.Resampling.LANCZOS,
                )
                return ImageTk.PhotoImage(fitted)
        except Exception:
            # Delete a corrupted cache file so it can be downloaded again.
            try:
                Path(path).unlink()
            except OSError:
                pass
            return None

    def _load_cover(self, side: str, track) -> None:
        self._cover_generation[side] += 1
        generation = self._cover_generation[side]
        self._displayed_track[side] = track

        if track is None:
            self._displayed_key[side] = None
            self._set_image(side, self._placeholder_photo("—"))
            return

        self._displayed_key[side] = track.track_key
        if track.is_local:
            self._set_image(
                side,
                self._placeholder_photo(tr("cover.local", self.language)),
            )
            return
        url = track.image_url
        if not url:
            self._set_image(
                side,
                self._placeholder_photo(tr("cover.missing", self.language)),
            )
            return

        cached = self.cover_cache.get_cached(url)
        if cached is not None:
            photo = self._photo_from_path(cached)
            if photo is not None:
                self._set_image(side, photo)
                return

        self._set_image(
            side,
            self._placeholder_photo(tr("cover.loading", self.language)),
        )
        worker = threading.Thread(
            target=self._cover_worker,
            args=(side, generation, track.track_key, url),
            daemon=True,
        )
        worker.start()

    def _cover_worker(self, side: str, generation: int, track_key: str, url: str) -> None:
        path_str = None
        try:
            path = self.cover_cache.fetch_to_cache(url)
            if path is not None:
                path_str = str(path)
        except Exception:
            path_str = None
        self._cover_queue.put((side, generation, track_key, path_str))

    def _poll_queues(self) -> None:
        if self._shutdown:
            return
        try:
            if not self.root.winfo_exists():
                return
        except tk.TclError:
            return

        while True:
            try:
                side, generation, track_key, path_str = self._cover_queue.get_nowait()
            except queue.Empty:
                break
            if generation != self._cover_generation.get(side):
                continue
            if track_key != self._displayed_key.get(side):
                continue
            if path_str is None:
                self._set_image(
                    side,
                    self._placeholder_photo(tr("cover.missing", self.language)),
                )
                continue
            photo = self._photo_from_path(path_str)
            if photo is None:
                self._set_image(
                    side,
                    self._placeholder_photo(tr("cover.missing", self.language)),
                )
            else:
                self._set_image(side, photo)

        self._drain_mini_cover_results()
        self._drain_playback_results()
        self._drain_publish_results()

        try:
            self._poll_job = self.root.after(100, self._poll_queues)
        except tk.TclError:
            self._poll_job = None

    # -- playback ----------------------------------------------------------

    def _fit_one_line(self, text: str, max_px: int) -> str:
        """Shorten text to one line with width <= max_px (ending with `…`)."""
        return fit_title_lines(
            text,
            max_px,
            self._small_font.measure,
            max_lines=1,
            ellipsis="…",
        )

    def _set_playback_status(
        self,
        text: str,
        color: str = MUTED,
        spec=None,
        auto_warning: bool = False,
    ) -> None:
        # Status is always one line, so the header (and the rest of the layout) does not jump.
        fitted = self._fit_one_line(text, PLAYBACK_STATUS_MAX_PX)
        self.playback_status_var.set(fitted)
        if spec is not None:
            self._playback_status_spec = (spec, color)
        self._availability_warning_active = bool(auto_warning)
        self.playback_status_label.set_text(fitted, copy_text=text)
        self.playback_status_label.configure(fg=color)

    def _refresh_playback_status_language(self) -> None:
        if not self._playback_status_spec:
            return
        auto_warning = getattr(self, "_availability_warning_active", False)
        spec, color = self._playback_status_spec
        if spec[0] == "playing":
            text = self._format_playback_playing(spec[1], spec[2])
        elif spec[0] == "translation":
            text = tr(spec[1], self.language, **spec[2])
        else:
            text = f"⚠ {playback_error_text(spec[1], spec[2], self.language)}"
        self._set_playback_status(text, color, auto_warning=auto_warning)

    def _format_playback_playing(self, name: str, position: str) -> str:
        template = tr(
            "playback.playing",
            self.language,
            name="{name}",
            position="{position}",
        )
        prefix, suffix = template.split("{name}", 1)
        suffix = suffix.replace("{position}", position)
        name_budget = (
            PLAYBACK_STATUS_MAX_PX
            - self._small_font.measure(prefix)
            - self._small_font.measure(suffix)
            - 8
        )
        short_name = self._fit_one_line(name, name_budget) if name_budget > 0 else name
        return f"{prefix}{short_name}{suffix}"

    def _is_track_unavailable(self, track) -> bool:
        """True when a `spotify:track:` track is already known to have `is_playable=False`."""
        if track is None:
            return False
        uri = str(getattr(track, "uri", None) or "")
        if not uri.startswith("spotify:track:"):
            return False
        availability = getattr(self, "track_availability", None) or {}
        for key in (
            getattr(track, "track_key", None),
            getattr(track, "track_id", None),
            uri,
        ):
            if key is not None and key in availability:
                return availability[key] is False
        return False

    def _has_available_playback(self, track) -> bool:
        """True when the track has a source Spotify can play."""
        if track is None:
            return False
        if bool(getattr(track, "is_local", False)):
            return False
        if not getattr(track, "uri", None):
            return False
        return not self._is_track_unavailable(track)

    def _show_unavailable_warning(self, auto_warning: bool = False) -> None:
        self._set_playback_status(
            f"⚠ {playback_error_text('unavailable', '', self.language)}",
            WARN,
            ("error", "unavailable", ""),
            auto_warning=auto_warning,
        )

    def _refresh_availability_status(self) -> None:
        tracks = (self.session.left, self.session.right)
        unavailable = any(self._is_track_unavailable(track) for track in tracks)
        if unavailable:
            status = getattr(self, "_playback_status_spec", None)
            playing = bool(status and status[0][0] == "playing")
            busy = getattr(self, "_playback_pending", 0) > 0
            if not busy and (
                not playing or getattr(self, "_availability_warning_active", False)
            ):
                self._show_unavailable_warning(auto_warning=True)
            return
        if getattr(self, "_availability_warning_active", False):
            self._set_playback_status("", MUTED)
            self._playback_status_spec = None

    @staticmethod
    def _quarter_position_ms(track) -> int:
        duration_ms = getattr(track, "duration_ms", 0)
        if duration_ms is None or duration_ms <= 0:
            return 0
        return (int(duration_ms) * PLAY_QUARTER_START_PERCENT) // 100

    def _play_quarter(self, side: str) -> None:
        track = self.session.left if side == "left" else self.session.right
        if track is None:
            return
        self._play(side, self._quarter_position_ms(track))

    def _play(self, side: str, position_ms: int) -> None:
        if self._publishing:
            return
        if self.playback is None:
            self._set_playback_status(
                tr("playback.unavailable", self.language),
                WARN,
                ("translation", "playback.unavailable", {}),
            )
            return
        if self._playback_pending > 0:
            return
        track = self.session.left if side == "left" else self.session.right
        if track is None:
            return
        if self._is_track_unavailable(track):
            self._show_unavailable_warning(auto_warning=True)
            return
        if position_ms >= 60000 and 0 < track.duration_ms < 75000:
            return
        if track.is_local or not track.uri:
            self._set_playback_status(
                tr("playback.local", self.language),
                WARN,
                ("translation", "playback.local", {}),
            )
            return

        self._playback_pending += 1
        # Optimistically: if playback succeeds, auto-pause after voting will work.
        self._playback_active = True
        self._set_playback_status(
            tr("playback.connecting", self.language),
            MUTED,
            ("translation", "playback.connecting", {}),
        )
        worker = threading.Thread(
            target=self._play_worker,
            args=(track.name, track.uri, int(position_ms)),
            daemon=True,
        )
        worker.start()

    def _load_auto_pause_preference(self) -> bool:
        value = self.session.repo.get_setting("auto_pause_after_vote", "1")
        return value != "0"

    def _save_auto_pause_preference(self) -> None:
        value = "1" if self.auto_pause_var.get() else "0"
        self.session.repo.set_setting("auto_pause_after_vote", value)

    def _load_auto_open_preference(self) -> bool:
        return self.session.repo.get_auto_open_playlist_id() == self.session.playlist_id

    def _save_auto_open_preference(self) -> None:
        playlist_id = self.session.playlist_id
        if self.auto_open_var.get():
            self.session.repo.set_auto_open_playlist_id(playlist_id)
        elif self.session.repo.get_auto_open_playlist_id() == playlist_id:
            self.session.repo.set_auto_open_playlist_id(None)

    def _request_back(self) -> None:
        if self._publishing:
            self._set_publish_status(
                tr("sort.busy_back", self.language),
                WARN,
            )
            return
        if self._on_back_callback is not None:
            self._on_back_callback()

    def shutdown(self) -> None:
        """Stop this instance's UI loop and destroy its widgets (F11)."""
        self._shutdown = True
        if self._cover_resize_job is not None:
            try:
                self.root.after_cancel(self._cover_resize_job)
            except tk.TclError:
                pass
            self._cover_resize_job = None
        if getattr(self, "_ranking_resize_job", None) is not None:
            try:
                self.root.after_cancel(self._ranking_resize_job)
            except tk.TclError:
                pass
            self._ranking_resize_job = None
        if self._poll_job is not None:
            try:
                self.root.after_cancel(self._poll_job)
            except tk.TclError:
                pass
            self._poll_job = None
        tooltips = getattr(self, "_tooltips", None)
        if tooltips is not None:
            tooltips.destroy()
        sequences = [shortcut.sequence for shortcut in SORT_SHORTCUTS]
        sequences.extend(("<Button-1>", "<Escape>"))
        for sequence in sequences:
            try:
                self.root.unbind(sequence)
            except tk.TclError:
                pass
        try:
            self.container.destroy()
        except tk.TclError:
            pass

    def _play_worker(self, name: str, uri: str, position_ms: int) -> None:
        try:
            self.playback.play(uri, position_ms=position_ms)
            self._playback_queue.put(("playing", name, position_ms))
        except PlaybackError as exc:
            self._playback_queue.put(("play_error", exc.code, exc.message))
        except Exception as exc:
            self._playback_queue.put(("play_error", "unknown", str(exc)))

    def _pause(self) -> None:
        if self._publishing:
            return
        if self.playback is None or self._playback_pending > 0:
            return
        self._request_pause(silent=False)

    def _request_pause(self, silent: bool) -> None:
        if self.playback is None:
            return
        self._playback_pending += 1
        self._playback_active = False
        if not silent:
            self._set_playback_status(
                tr("playback.stopping", self.language),
                MUTED,
                ("translation", "playback.stopping", {}),
            )
        worker = threading.Thread(
            target=self._pause_worker, args=(silent,), daemon=True
        )
        worker.start()

    def _pause_worker(self, silent: bool) -> None:
        try:
            self.playback.pause()
            self._playback_queue.put(("auto_paused" if silent else "paused",))
        except PlaybackError as exc:
            self._playback_queue.put(
                (
                    "auto_pause_error" if silent else "pause_error",
                    exc.code,
                    exc.message,
                )
            )
        except Exception as exc:
            self._playback_queue.put(
                (
                    "auto_pause_error" if silent else "pause_error",
                    "unknown",
                    str(exc),
                )
            )

    def _drain_playback_results(self) -> None:
        while True:
            try:
                event = self._playback_queue.get_nowait()
            except queue.Empty:
                break
            self._playback_pending = max(0, self._playback_pending - 1)
            kind = event[0]
            if kind == "playing":
                _, name, position_ms = event
                self._playback_active = True
                total_seconds = max(0, int(position_ms)) // 1000
                position = f"{total_seconds // 60}:{total_seconds % 60:02d}"
                text = self._format_playback_playing(name, position)
                self._set_playback_status(
                    text, ACCENT, ("playing", name, position)
                )
            elif kind == "play_error":
                self._playback_active = False
                self._set_playback_status(
                    f"⚠ {playback_error_text(event[1], event[2], self.language)}",
                    WARN,
                    ("error", event[1], event[2]),
                )
            elif kind == "paused":
                self._playback_active = False
                self._set_playback_status(
                    tr("playback.paused", self.language),
                    MUTED,
                    ("translation", "playback.paused", {}),
                )
            elif kind == "auto_paused":
                self._playback_active = False
                self._set_playback_status(
                    tr("playback.auto_paused", self.language),
                    MUTED,
                    ("translation", "playback.auto_paused", {}),
                )
            elif kind == "pause_error":
                self._set_playback_status(
                    f"⚠ {playback_error_text(event[1], event[2], self.language)}",
                    WARN,
                    ("error", event[1], event[2]),
                )
            elif kind == "auto_pause_error":
                # Auto-pause must not block or pollute the voting flow.
                pass

    # -- publication -------------------------------------------------------

    def _fallback_notice_source(self) -> Optional[str]:
        for source, variable in (
            ("publish", self.publish_status_var),
            ("reset", self.reset_status_var),
            ("import", self.import_status_var),
            ("undo", self.undo_status_var),
        ):
            if variable.get():
                return source
        return None

    def _set_publish_status(self, text: str, color: str = MUTED) -> None:
        self.publish_status_var.set(text)
        self.publish_status_label.configure(fg=color)
        if text:
            self._notice_source = "publish"
        elif self._notice_source == "publish":
            self._notice_source = self._fallback_notice_source()
        self._refresh_notice()

    def _set_reset_status(self, text: str, color: str = MUTED) -> None:
        self.reset_status_var.set(text)
        self.reset_status_label.configure(fg=color)
        if text:
            self._notice_source = "reset"
        elif self._notice_source == "reset":
            self._notice_source = self._fallback_notice_source()
        self._refresh_notice()

    def _set_import_status(self, text: str, color: str = MUTED) -> None:
        self.import_status_var.set(text)
        self.import_status_label.configure(fg=color)
        if text:
            self._notice_source = "import"
        elif self._notice_source == "import":
            self._notice_source = self._fallback_notice_source()
        self._refresh_notice()

    def _set_undo_status(self, text: str, color: str = MUTED) -> None:
        if not hasattr(self, "undo_status_var"):
            return
        self.undo_status_var.set(text)
        self.undo_status_label.configure(fg=color)
        if text:
            self._notice_source = "undo"
        elif self._notice_source == "undo":
            self._notice_source = self._fallback_notice_source()
        self._refresh_notice()

    def _refresh_notice(self) -> None:
        """Show a publish, reset, import or undo notice in the shared area."""
        source = self._notice_source
        if source not in ("publish", "reset", "import", "undo"):
            source = "publish"
        self._notice_frames[source].lift()

    # -- rating reset (F5.5) -----------------------------------------------

    def _reset_ratings(self) -> None:
        if self._publishing:
            return
        presorted = (
            self.session.repo.get_playlist_rating_mode(self.session.playlist_id)
            == "presorted"
        )
        reset_rule = (
            tr("dialog.reset_presorted", self.language)
            if presorted
            else tr(
                "dialog.reset_default",
                self.language,
                rating=format_elo(self.session.elo_config.initial_rating),
            )
        )
        confirmed = ask_ok_cancel(
            self.root,
            tr("dialog.reset_ratings_title", self.language),
            tr("dialog.reset_ratings_question", self.language)
            + reset_rule
            + tr("dialog.reset_history", self.language)
            + tr("dialog.reset_backup", self.language)
            + tr("dialog.reset_playlist", self.language)
            + tr("dialog.continue", self.language),
            self.language,
        )
        if not confirmed:
            return
        try:
            result = self.session.restart(backup_dir=self.backup_dir)
        except Exception as exc:
            self._set_reset_status(
                tr("status.reset_error", self.language, detail=exc), WARN
            )
            return

        if self.auto_pause_var.get() and self._playback_active:
            self._request_pause(silent=True)
        self._publish_waiting_for_vote = False
        self._ranking_highlights = {}
        self.last_vote_var.set("")
        self._render_pair(self.session.left, self.session.right)
        self._render_ranking()
        self._update_controls()
        self._set_publish_status("", MUTED)
        self._set_reset_status(
            format_reset_success(
                result.track_count,
                self.session.elo_config.initial_rating,
                result.backup_path,
                rating_mode=result.rating_mode,
                language=self.language,
            ),
            ACCENT,
        )

    def _import_comparisons(self) -> None:
        if self._publishing:
            return
        confirmed = ask_ok_cancel(
            self.root,
            tr("dialog.import_title", self.language),
            tr("dialog.import_question", self.language),
            self.language,
        )
        if not confirmed:
            return
        try:
            result = self.session.import_comparisons(backup_dir=self.backup_dir)
        except Exception as exc:
            self._set_import_status(
                tr("status.import_error", self.language, detail=exc), WARN
            )
            return

        counts = {
            "imported": int(getattr(result, "imported", 0)),
            "already": int(getattr(result, "already_imported", 0)),
            "unmatched": int(getattr(result, "skipped_unmatched", 0)),
            "same": int(getattr(result, "skipped_self", 0)),
        }
        if counts["imported"] > 0:
            if self.auto_pause_var.get() and self._playback_active:
                self._request_pause(silent=True)
            self._publish_waiting_for_vote = False
            self._ranking_highlights = {}
            self.last_vote_var.set("")
            self._render_pair(self.session.left, self.session.right)
            self._render_ranking()
            self._update_controls()
            self._set_publish_status("", MUTED)
            self._set_reset_status("", MUTED)
            backup_path = getattr(result, "backup_path", None)
            self._set_import_status(
                tr(
                    "status.import_success",
                    self.language,
                    sources=int(getattr(result, "imported_sources", 0)),
                    backup=str(backup_path) if backup_path else "—",
                    **counts,
                ),
                ACCENT,
            )
        else:
            self._set_import_status(
                tr("status.import_none", self.language, **counts), MUTED
            )

    def _reset_removal_marks(self) -> None:
        if self._publishing:
            return
        confirmed = ask_ok_cancel(
            self.root,
            tr("dialog.reset_marks_title", self.language),
            tr("dialog.reset_marks_question", self.language),
            self.language,
        )
        if not confirmed:
            return
        try:
            cleared_count = self.session.repo.reset_removal_marks(
                self.session.playlist_id
            )
        except Exception as exc:
            self._set_reset_status(
                tr("status.reset_marks_error", self.language, detail=exc), WARN
            )
            return

        self.session.refresh_current_pair()
        self._render_pair(self.session.left, self.session.right)
        self._render_ranking()
        self._set_reset_status(
            tr(
                "status.reset_marks_success",
                self.language,
                count=cleared_count,
            ),
            ACCENT,
        )

    def _update_publish_button(self) -> None:
        if self.publisher is None:
            self.publish_button.configure(state="disabled", style="PublishIdle.TButton")
            self._refresh_tooltips_hover()
            return
        if self._publishing:
            self._refresh_tooltips_hover()
            return
        style = (
            "Publish.TButton"
            if self.session.progress.ready
            else "PublishIdle.TButton"
        )
        state = "disabled" if self._publish_waiting_for_vote else "normal"
        self.publish_button.configure(
            state=state,
            style=style,
            text=tr("sort.publish", self.language),
        )
        self._refresh_tooltips_hover()

    def _set_controls_locked(self, locked: bool) -> None:
        self._publishing = locked
        for side in ("left", "right"):
            track = self.session.left if side == "left" else self.session.right
            card = self.cards[side]
            card["remove_checkbox"].configure(
                state="normal" if (not locked and track is not None) else "disabled"
            )
            card["button"].configure(
                state="normal" if (not locked and track is not None) else "disabled"
            )
            playable = (
                not locked
                and self.playback is not None
                and track is not None
                and not track.is_local
                and bool(track.uri)
                and not self._is_track_unavailable(track)
            )
            card["play0"].configure(state="normal" if playable else "disabled")
            card["play_quarter"].configure(
                state="normal" if playable else "disabled"
            )
            can_seek_1m = (
                playable
                and track is not None
                and (track.duration_ms <= 0 or track.duration_ms >= 75000)
            )
            card["play1"].configure(state="normal" if can_seek_1m else "disabled")
        self.pause_button.configure(state="disabled" if locked else "normal")
        self.language_toggle.set_enabled(not locked)
        if hasattr(self, "tooltips_toggle"):
            self.tooltips_toggle.set_enabled(not locked)
        self.reset_button.configure(state="disabled" if locked else "normal")
        self.reset_removal_button.configure(
            state="disabled" if locked else "normal"
        )
        if hasattr(self, "import_button"):
            self.import_button.configure(state="disabled" if locked else "normal")
        has_pair = self.session.left is not None and self.session.right is not None
        self.draw_button.configure(
            state="normal" if (not locked and has_pair) else "disabled"
        )
        self._update_undo_button()
        if locked:
            self.publish_button.configure(state="disabled")
            self._refresh_tooltips_hover()
        else:
            self._update_publish_button()

    def _update_undo_button(self) -> None:
        if not hasattr(self, "undo_button"):
            return
        blocked = bool(getattr(self, "_undo_blocked_until_vote", False))
        locked = bool(getattr(self, "_publishing", False))
        self.undo_button.configure(
            state="disabled" if (blocked or locked) else "normal"
        )
        self._refresh_tooltips_hover()

    def _publish(self) -> None:
        if (
            self.publisher is None
            or self._publishing
            or self._publish_waiting_for_vote
        ):
            return
        if self.session.progress.active_count == 0:
            self._set_publish_status(
                tr("status.publish_empty", self.language), WARN
            )
            return

        self._publish_local_marked_count = sum(
            1
            for track in self.session.repo.get_active_tracks(self.session.playlist_id)
            if track.marked_for_removal
            and is_local_file_track(track.is_local, track.uri, track.artists)
        )

        if self._playback_active:
            self._request_pause(silent=True)
        self._set_controls_locked(True)
        self._set_publish_status(tr("status.publish_start", self.language), MUTED)
        self.publish_button.configure(text=tr("status.publish_button", self.language))
        worker = threading.Thread(target=self._publish_worker, daemon=True)
        worker.start()

    def _publish_worker(self) -> None:
        def on_progress(done: int, total: int) -> None:
            self._publish_queue.put(("progress", done, total))

        try:
            result = self.publisher.publish(progress_callback=on_progress)
            self._publish_queue.put(("done", result))
        except PublishError as exc:
            self._publish_queue.put(("error", exc.code, exc.message))
        except Exception as exc:
            self._publish_queue.put(("error", "unknown", str(exc)))

    def _drain_publish_results(self) -> None:
        while True:
            try:
                event = self._publish_queue.get_nowait()
            except queue.Empty:
                break
            kind = event[0]
            if kind == "progress":
                _, done, total = event
                if total > 0:
                    self._set_publish_status(
                        tr(
                            "status.publish_progress",
                            self.language,
                            done=done,
                            total=total,
                        ),
                        MUTED,
                    )
                    self.publish_button.configure(
                        text=tr(
                            "status.publish_button_progress",
                            self.language,
                            done=done,
                            total=total,
                        )
                    )
                else:
                    self._set_publish_status(
                        tr("status.publish_verify", self.language), MUTED
                    )
                    self.publish_button.configure(
                        text=tr("status.publish_button", self.language)
                    )
            elif kind == "done":
                self._finish_publish(result=event[1], error_message=None)
            elif kind == "error":
                self._finish_publish(
                    result=None,
                    error_message=event[2],
                    error_code=event[1],
                )

    def _finish_publish(
        self,
        result: Optional[PublishResult],
        error_message: Optional[str],
        error_code: str = "error",
    ) -> None:
        if error_message is None:
            # After a successful publication the button stays locked until the next vote.
            self._publish_waiting_for_vote = True
        self._set_controls_locked(False)
        self.session.reload()
        self._render_pair(self.session.left, self.session.right)
        self._render_ranking()
        self._update_controls()

        if error_message is not None:
            detail = (
                tr("publish.error.empty", self.language)
                if error_code == "empty"
                else tr("publish.error.unknown", self.language, detail=error_message)
            )
            self._set_publish_status(
                tr("status.publish_error", self.language, detail=detail), WARN
            )
            local_marked_count = getattr(self, "_publish_local_marked_count", 0)
            if local_marked_count:
                self._show_unremovable_warning(local_marked_count)
            self._publish_local_marked_count = 0
            return
        if result is None:
            return
        if result.verified:
            summary = tr(
                "status.publish_success",
                self.language,
                items=result.total_items,
                moves=result.operations,
            )
            if result.removed_count:
                summary += tr(
                    "status.publish_removed",
                    self.language,
                    count=result.removed_count,
                )
            notes = []
            changes = format_sync_changes(result.sync, self.language)
            if changes:
                notes.append(
                    tr(
                        "status.publish_detected_before",
                        self.language,
                        changes=changes,
                        rating=format_elo(self.session.elo_config.initial_rating),
                    )
                )
            during = format_sync_changes(result.readback_sync, self.language)
            if during:
                notes.append(
                    tr(
                        "status.publish_detected_during",
                        self.language,
                        changes=during,
                    )
                )
            text = f"✓ {summary}"
            if notes:
                text += ". " + " • ".join(notes) + "."
            self._set_publish_status(text, ACCENT)
        else:
            if result.first_mismatch_index is not None:
                index = result.first_mismatch_index
                expected = (
                    f"„{result.expected_title}”" if result.expected_title else "—"
                )
                actual = f"„{result.actual_title}”" if result.actual_title else "—"
                where = tr(
                    "status.publish_mismatch_position",
                    self.language,
                    index=index + 1,
                    expected=expected,
                    actual=actual,
                )
            else:
                where = tr("status.publish_mismatch_count", self.language)
            summary = tr("status.publish_mismatch", self.language, where=where)
            during = format_sync_changes(result.readback_sync, self.language)
            extra = (
                tr("status.publish_extra_changes", self.language, changes=during)
                if during
                else ""
            )
            self._set_publish_status(f"⚠ {summary}{extra}", WARN)
        unremovable_count = max(
            result.unremovable_count,
            getattr(self, "_publish_local_marked_count", 0),
        )
        self._publish_local_marked_count = 0
        if unremovable_count:
            self._show_unremovable_warning(unremovable_count)

    def _show_unremovable_warning(self, count: int) -> None:
        showwarning(
            self.root,
            tr("dialog.unremovable_title", self.language),
            tr("dialog.unremovable", self.language, count=count),
            self.language,
        )

    # -- rendering and votes -----------------------------------------------

    def _fit_title(self, title: str) -> str:
        return fit_title_lines(
            title,
            TITLE_WRAP_PX,
            self._title_font.measure,
            max_lines=TITLE_MAX_LINES,
            ellipsis=TITLE_ELLIPSIS,
        )

    def _render_pair(self, left, right) -> None:
        self._render_card("left", left)
        self._render_card("right", right)
        self._refresh_availability_status()

    def _render_card(self, side: str, track) -> None:
        card = self.cards[side]
        arrow = "◀" if side == "left" else "▶"

        if track is None:
            card["title"].set_text("—")
            card["artist"].set_text("")
            card["meta"].configure(text="", fg=MUTED)
            card["elo"].configure(text="")
            card["remove_var"].set(False)
            card["remove_checkbox"].configure(state="disabled")
            card["button"].configure(
                text=f"{arrow}  {tr('sort.vote', self.language)}",
                state="disabled",
            )
            card["play0"].configure(state="disabled")
            card["play_quarter"].configure(state="disabled")
            card["play1"].configure(state="disabled")
            self._load_cover(side, None)
            self._refresh_tooltips_hover()
            return

        card["remove_var"].set(bool(track.marked_for_removal))
        card["remove_checkbox"].configure(state="normal")
        title = sanitize_title(track.name)
        card["title"].set_text(self._fit_title(title), copy_text=title)
        artist = first_artist(track.artists, self.language)
        card["artist"].set_text(artist, copy_text=artist)
        unavailable = self._is_track_unavailable(track)
        if unavailable:
            meta = playback_error_text("unavailable", "", self.language)
            meta_color = WARN
        else:
            meta = format_duration(track.duration_ms)
            if track.is_local:
                local_label = tr("cover.local", self.language)
                meta = local_label + (f" • {meta}" if track.duration_ms else "")
            meta_color = MUTED
        card["meta"].configure(text=meta, fg=meta_color)
        elo_text, games_text = format_ranking_elo_parts(track)
        card["elo"].configure(
            text=tr(
                "sort.card_elo",
                self.language,
                rating=elo_text,
                games=games_text,
            )
        )
        card["button"].configure(
            text=f"{arrow}  {tr('sort.vote', self.language)}",
            state="normal",
        )
        card["remove_checkbox"].configure(text=tr("sort.removal", self.language))
        card["play0"].configure(text=tr("sort.play_start", self.language))
        card["play_quarter"].configure(text=tr("sort.play_quarter", self.language))
        card["play1"].configure(text=tr("sort.play_minute", self.language))
        playable = (
            self.playback is not None
            and self._has_available_playback(track)
        )
        card["play0"].configure(state="normal" if playable else "disabled")
        card["play_quarter"].configure(
            state="normal" if playable else "disabled"
        )
        can_seek_1m = track.duration_ms <= 0 or track.duration_ms >= 75000
        card["play1"].configure(
            state="normal" if (playable and can_seek_1m) else "disabled"
        )
        self._load_cover(side, track)
        self._refresh_tooltips_hover()

    def _on_matchmaking_clicked(self, _event=None) -> None:
        self._matchmaking_click_interaction = True

    def _on_matchmaking_focus_in(self, _event=None) -> None:
        if not getattr(self, "_matchmaking_click_interaction", False):
            return
        root = getattr(self, "root", None)
        if root is not None and hasattr(root, "after_idle"):
            try:
                root.after_idle(self._return_focus_from_matchmaking_if_closed)
                return
            except tk.TclError:
                pass
        self._return_focus_from_matchmaking_if_closed()

    def _return_focus_from_matchmaking_if_closed(self) -> None:
        if not getattr(self, "_matchmaking_click_interaction", False):
            return
        selector = getattr(self, "matchmaking_selector", None)
        root = getattr(self, "root", None)
        if selector is None or root is None:
            return
        try:
            if selector.instate(["pressed"]):
                return
        except (AttributeError, tk.TclError):
            pass
        try:
            focused = str(root.tk.call("focus"))
        except (AttributeError, tk.TclError):
            return
        selector_path = getattr(selector, "_w", None)
        if selector_path is None or focused != str(selector_path):
            return
        self._return_focus_from_matchmaking()

    def _return_focus_from_matchmaking(self) -> None:
        """Close the dropdown popup, clear selection and move focus to the ranking."""
        self._matchmaking_click_interaction = False
        selector = getattr(self, "matchmaking_selector", None)

        def clear_selector_selection() -> None:
            if selector is None:
                return
            try:
                selector.selection_clear()
            except (AttributeError, tk.TclError):
                try:
                    selector.tk.call(selector._w, "selection", "clear")
                except (AttributeError, tk.TclError):
                    pass

        if selector is not None:
            try:
                selector.tk.call("ttk::combobox::Unpost", selector._w)
            except (AttributeError, tk.TclError):
                pass
        # Text selection in a readonly Combobox remains after choosing (gray background).
        clear_selector_selection()
        target = getattr(self, "ranking_canvas", None)
        if target is None:
            target = getattr(self, "container", None)
        if target is None:
            target = getattr(self, "root", None)
        if target is None:
            return

        def focus_target() -> None:
            try:
                target.focus_set()
            except (AttributeError, tk.TclError):
                pass
            clear_selector_selection()

        root = getattr(self, "root", None)
        if root is not None and hasattr(root, "after_idle"):
            try:
                # TCombobox restores focus to itself after <<ComboboxSelected>>,
                # so we move focus only after it handles the event.
                root.after_idle(focus_target)
                return
            except tk.TclError:
                pass
        focus_target()

    def _on_matchmaking_selected(self, _event=None) -> None:
        if self._publishing:
            self.matchmaking_var.set(
                matchmaking_label(self.session.matchmaking_method, self.language)
            )
            self._return_focus_from_matchmaking()
            return
        method_key = self._matchmaking_label_to_key.get(self.matchmaking_var.get())
        if method_key is None:
            self._return_focus_from_matchmaking()
            return
        if not self.session.set_matchmaking_method(method_key):
            self._return_focus_from_matchmaking()
            return
        self._matchmaking_key = method_key
        self._render_pair(self.session.left, self.session.right)
        self._render_ranking()
        self._return_focus_from_matchmaking()

    def _undo_failure_text(self, status: str) -> str:
        if status == UNDO_NO_COMPARISON:
            return tr("undo.no_comparison", self.language)
        if status == UNDO_TOO_OLD:
            return tr(
                "undo.too_old",
                self.language,
                minutes=UNDO_WINDOW_MINUTES,
            )
        if status == UNDO_IMPORTED:
            return tr("undo.imported", self.language)
        if status == UNDO_UNAVAILABLE:
            return tr("undo.unavailable", self.language)
        if status == UNDO_STATE_CHANGED:
            return tr("undo.changed", self.language)
        return tr("undo.unknown", self.language)

    def _undo(self) -> None:
        if getattr(self, "_publishing", False):
            return
        if getattr(self, "_undo_blocked_until_vote", False):
            return
        try:
            result = self.session.undo_last_vote()
        except Exception:
            self._undo_blocked_until_vote = True
            self._set_undo_status(tr("undo.unknown", self.language), WARN)
            self._update_undo_button()
            return
        if result.status != UNDO_OK:
            self._undo_blocked_until_vote = True
            self._set_undo_status(
                self._undo_failure_text(result.status), WARN
            )
            self._update_undo_button()
            return
        self._undo_blocked_until_vote = False
        self._publish_waiting_for_vote = False
        self._ranking_highlights = {}
        self.last_vote_var.set("")
        self._last_vote_ts = 0.0
        self._set_undo_status(tr("sort.undo_success", self.language), ACCENT)
        self._render_pair(self.session.left, self.session.right)
        self._render_ranking()
        self._update_controls()
        self._update_undo_button()

    def _vote(self, side: str) -> None:
        if self._publishing:
            return
        if self.session.left is None or self.session.right is None:
            return
        left_track, right_track = self.session.left, self.session.right
        now = time.monotonic()
        if now - self._last_vote_ts < 0.15:
            return
        self._last_vote_ts = now

        try:
            result = self.session.record_vote(
                side,
                removal_marks={
                    self.session.left.track_key: bool(
                        self.cards["left"]["remove_var"].get()
                    ),
                    self.session.right.track_key: bool(
                        self.cards["right"]["remove_var"].get()
                    ),
                },
            )
        except Exception as exc:
            showwarning(
                self.root,
                tr("dialog.vote_save_title", self.language),
                tr("dialog.vote_save_error", self.language, detail=exc),
                self.language,
            )
            return

        if self.auto_pause_var.get() and self._playback_active:
            self._request_pause(silent=True)
        self._publish_waiting_for_vote = False
        self._undo_blocked_until_vote = False
        undo_status_var = getattr(self, "undo_status_var", None)
        if undo_status_var is not None and undo_status_var.get():
            self._set_undo_status("", MUTED)
        if self.reset_status_var.get():
            # The reset notice disappears after the next successful comparison.
            self._set_reset_status("", MUTED)
        if result.is_draw:
            self._ranking_highlights = {
                left_track.track_key: WARN,
                right_track.track_key: WARN,
            }
            self.last_vote_var.set(
                tr(
                    "status.last_draw",
                    self.language,
                    left=left_track.name,
                    right=right_track.name,
                )
            )
        else:
            self._ranking_highlights = {
                result.winner_key: ACCENT,
                result.loser_key: LOSS,
            }
            self.last_vote_var.set(
                tr(
                    "status.last_vote",
                    self.language,
                    winner=result.winner_name,
                    winner_before=format_elo(result.winner_rating_before),
                    winner_after=format_elo(result.winner_rating_after),
                    loser=result.loser_name,
                    loser_before=format_elo(result.loser_rating_before),
                    loser_after=format_elo(result.loser_rating_after),
                )
            )
        self._render_pair(result.left, result.right)
        self._render_ranking()
        self._update_controls()
        self._update_undo_button()

    def _update_controls(self) -> None:
        progress = self.session.progress
        min_games = self.session.elo_config.min_games
        percent = max(0.0, min(100.0, float(progress.percent)))

        self.progress_var.set(percent)
        self.percent_var.set(format_progress_percent(percent))
        self.progress_text_var.set(
            tr(
                "progress.summary",
                self.language,
                min_games=min_games,
                ready=progress.ready_count,
                active=progress.active_count,
                floor=progress.games_floor,
            )
        )

        if progress.active_count < 2:
            self.ready_text_var.set(
                tr("progress.too_few", self.language)
            )
            self.ready_label.configure(fg=WARN)
        elif progress.ready:
            self.ready_text_var.set(
                tr("progress.ready", self.language)
            )
            self.ready_label.configure(fg=ACCENT)
        else:
            self.ready_text_var.set(
                tr("progress.collecting", self.language)
            )
            self.ready_label.configure(fg=TEXT)

        active_tracks = getattr(self.session, "active_tracks", ())
        inactive_count = sum(
            1
            for track in active_tracks
            if not self._has_available_playback(track)
        )
        self.stats_text_var.set(
            tr(
                "progress.stats",
                self.language,
                votes=progress.votes,
                active=progress.active_count,
                local=progress.local_count,
                inactive=inactive_count,
            )
        )
        has_pair = self.session.left is not None and self.session.right is not None
        self.draw_button.configure(
            state="normal" if (not self._publishing and has_pair) else "disabled"
        )
        self.header_stats_var.set(
            tr(
                "progress.header",
                self.language,
                playlist_id=self.session.playlist_id,
                active=progress.active_count,
                votes=progress.votes,
            )
        )
        self._update_publish_button()
        self._refresh_tooltips_hover()

    def _on_close(self) -> None:
        if self._publishing:
            self._set_publish_status(
                tr("sort.busy_close", self.language),
                WARN,
            )
            return
        self.root.destroy()