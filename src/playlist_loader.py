"""Load a playlist from Spotify into SQLite with the F9/F11 starting rule.

Pure flow (no Tk): fetch data from the API, synchronize the local database
and - only when the playlist has no comparisons - apply starting ratings.
"""

from typing import Callable, Dict, Optional, Sequence, Tuple

from defaults import INITIAL_RATING
from models import PlaylistData, PlaylistItem
from repository import Repository
from spotify_service import SpotifyService


def build_track_availability(items: Sequence[PlaylistItem]) -> Dict[str, bool]:
    """Map `track_key` to track availability from the `is_playable` signal.

    No signal means no entry (fail-open). For duplicates, unavailability
    information takes precedence. The mapping is transient (no DB changes).
    """
    availability: Dict[str, bool] = {}
    for item in items:
        if item.is_playable is None:
            continue
        playable = bool(item.is_playable)
        if item.track_key in availability:
            availability[item.track_key] = (
                availability[item.track_key] and playable
            )
        else:
            availability[item.track_key] = playable
    return availability


def load_playlist(
    repo: Repository,
    service: SpotifyService,
    playlist_id: str,
    presorted: bool,
    initial_rating: float = INITIAL_RATING,
    on_progress: Optional[Callable[[int, Optional[int]], None]] = None,
    group_duplicates_by_name: bool = True,
    remove_missing: bool = False,
) -> Tuple[PlaylistData, bool]:
    """Fetch the playlist, synchronize it and apply the seed only when there are 0 comparisons.

    Return `(playlist_data, seed_applied)`. When the playlist already has any
    comparison, the checked checkbox is ignored: ratings from the database stay
    untouched and the starting mode does not change.
    """
    had_history = repo.get_comparison_count(playlist_id) > 0
    data = service.fetch_playlist(
        playlist_id,
        on_progress=on_progress,
        match_duplicates_by_name=bool(group_duplicates_by_name),
    )
    repo.sync_playlist(
        playlist_id=playlist_id,
        name=data.name,
        items=data.items,
        snapshot_id=data.snapshot_id,
        initial_rating=initial_rating,
        remove_missing=bool(remove_missing),
    )
    seeded = False
    if not had_history and repo.get_comparison_count(playlist_id) == 0:
        repo.initialize_playlist_ratings(
            playlist_id,
            presorted=bool(presorted),
            initial_rating=initial_rating,
        )
        seeded = bool(presorted)
    return data, seeded
