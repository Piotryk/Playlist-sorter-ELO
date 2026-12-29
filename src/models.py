"""Shared data models (no dependency on Spotify, GUI or the database)."""

from dataclasses import dataclass
from pathlib import Path
from typing import Optional, Tuple


@dataclass(frozen=True)
class PlaylistItem:
    """A single occurrence of a track on a playlist (position in the list)."""

    item_key: str
    position: int
    track_key: str
    track_id: Optional[str]
    uri: Optional[str]
    name: str
    artists: str
    image_url: Optional[str]
    duration_ms: int
    is_local: bool
    is_duplicate: bool
    # Availability signal from playlist_items(market=country); not stored in the DB.
    is_playable: Optional[bool] = None
    restriction_reason: Optional[str] = None
    # Alternative track keys (e.g. an ID of a version replaced by
    # Spotify relinking); transient, used to merge history.
    alias_track_keys: Tuple[str, ...] = ()
    # Explicit first artist from the Spotify API (not split on commas).
    primary_artist: str = ""


@dataclass(frozen=True)
class PlaylistSummary:
    """An entry in the user's playlist list (F11)."""

    playlist_id: str
    name: str
    track_count: Optional[int]
    owner: str
    image_url: Optional[str]


@dataclass(frozen=True)
class PlaylistData:
    """Playlist metadata together with its ordered items."""
    playlist_id: str
    name: str
    snapshot_id: Optional[str]
    items: Tuple[PlaylistItem, ...]


@dataclass(frozen=True)
class Rating:
    """State of a logical song (primary) together with metadata and ELO."""

    track_key: str
    track_id: Optional[str]
    uri: Optional[str]
    name: str
    artists: str
    image_url: Optional[str]
    duration_ms: int
    is_local: bool
    rating: float
    games: int
    wins: int
    losses: int
    active: bool = True
    marked_for_removal: bool = False
    # Explicit first artist; an empty value falls back to the legacy split.
    primary_artist: str = ""


@dataclass(frozen=True)
class SyncResult:
    """Summary of changes produced by synchronizing a playlist with the database."""
    new_keys: Tuple[str, ...]
    reactivated_keys: Tuple[str, ...]
    removed_keys: Tuple[str, ...]
    active_count: int
    duplicate_count: int
    total_items: int


@dataclass(frozen=True)
class ComparisonImportResult:
    """Result of importing comparisons from other playlists into one playlist."""

    imported: int = 0
    already_imported: int = 0
    skipped_unmatched: int = 0
    skipped_self: int = 0
    source_playlists: int = 0
    imported_sources: int = 0
    backup_path: Optional[Path] = None


# Legacy localized placeholders, kept only so old database rows are still recognized.
LEGACY_UNKNOWN_ARTIST = "Nieznany artysta"
LEGACY_PLACEHOLDER_TITLES = ("(bez tytułu)", "(niedostępny utwór)")
# Track key prefix of placeholder items that have no Spotify metadata.
UNAVAILABLE_TRACK_KEY_PREFIX = "unavailable:"

UNDO_OK = "ok"
UNDO_NO_COMPARISON = "no_comparison"
UNDO_TOO_OLD = "too_old"
UNDO_IMPORTED = "imported"
UNDO_UNAVAILABLE = "unavailable"
UNDO_STATE_CHANGED = "state_changed"


@dataclass(frozen=True)
class UndoComparisonResult:
    """Outcome of undoing the latest comparison for a playlist."""

    status: str
    comparison_id: Optional[int] = None
    track_a_key: Optional[str] = None
    track_b_key: Optional[str] = None
