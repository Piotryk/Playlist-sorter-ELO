"""Publish the sorted order to a Spotify playlist.

- `build_target_order`: target order (primaries by ELO, duplicates at the end).
- `plan_reorders` / `simulate_reorder`: plan individual moves with a local
  list simulation (`insert_before` semantics are relative to the list before the move).
- `Publisher`: fresh playlist read -> sync -> plan -> reorder -> read-back -> sync -> `PublishResult`.
"""

from dataclasses import dataclass
from typing import Callable, Dict, List, Mapping, Optional, Sequence, Tuple

from defaults import INITIAL_RATING
from models import PlaylistItem, Rating, SyncResult


class PublishError(Exception):
    """Publication error carrying a machine-readable code and diagnostic detail."""

    def __init__(self, detail: str = "", code: str = "error"):
        """Store the error code and diagnostic detail."""
        super().__init__(detail or code)
        self.detail = str(detail or "")
        self.code = code


@dataclass(frozen=True)
class PublishResult:
    """Outcome of a successful publication including the final playlist snapshot."""
    operations: int
    total_items: int
    verified: bool
    sync: SyncResult
    readback_sync: SyncResult
    first_mismatch_index: Optional[int]
    expected_title: Optional[str]
    actual_title: Optional[str]
    removed_count: int = 0
    unremovable_count: int = 0


def build_target_order(
    items: Sequence[PlaylistItem],
    ratings_by_key: Mapping[str, Rating],
) -> List[PlaylistItem]:
    """Target order: primaries by (-rating, -wins, position), then duplicates."""
    ordered = sorted(items, key=lambda item: item.position)
    primaries: List[PlaylistItem] = []
    duplicates: List[PlaylistItem] = []
    for item in ordered:
        if item.is_duplicate:
            duplicates.append(item)
        else:
            primaries.append(item)

    def sort_key(item: PlaylistItem) -> Tuple[float, int, int]:
        rating = ratings_by_key.get(item.track_key)
        value = float(rating.rating) if rating is not None else INITIAL_RATING
        wins = int(rating.wins) if rating is not None else 0
        return (-value, -wins, int(item.position))

    primaries.sort(key=sort_key)
    return primaries + duplicates


def simulate_reorder(
    keys: Sequence[str],
    range_start: int,
    insert_before: int,
    range_length: int = 1,
) -> List[str]:
    """Simulate a single Spotify move on the list of keys.

    `insert_before` is a position in the list before the operation (0..N); if it
    lands after `range_start`, after removing the block the effective target
    shifts by `range_length`.
    """
    items = list(keys)
    n = len(items)
    if n == 0:
        return items
    if not (0 <= range_start < n):
        raise ValueError(f"range_start poza zakresem: {range_start}")
    if range_length < 1 or range_start + range_length > n:
        raise ValueError(
            f"range_length poza zakresem: {range_length} (start={range_start}, n={n})"
        )
    if not (0 <= insert_before <= n):
        raise ValueError(f"insert_before poza zakresem: {insert_before}")

    moved = items[range_start:range_start + range_length]
    remaining = items[:range_start] + items[range_start + range_length:]
    if insert_before > range_start:
        dest = insert_before - range_length
    else:
        dest = insert_before
    dest = max(0, min(len(remaining), dest))
    return remaining[:dest] + moved + remaining[dest:]


def plan_reorders(
    current_keys: Sequence[str],
    target_keys: Sequence[str],
) -> List[Tuple[int, int]]:
    """Return a list of `(range_start, insert_before)` pairs for `range_length=1`.

    Each pair moves the element at `range_start` before `insert_before`
    (using the layout before the move). A live simulation guarantees the target is reached.
    """
    current = list(current_keys)
    target = list(target_keys)
    if len(current) != len(target):
        raise ValueError(
            f"Rozna liczba pozycji: biezaca={len(current)}, docelowa={len(target)}"
        )
    if len(set(current)) != len(current):
        raise ValueError("Zduplikowane klucze w biezacej kolejnosci")
    if len(set(target)) != len(target) or sorted(current) != sorted(target):
        raise ValueError("Kolejnosc docelowa nie jest permutacja biezacej")

    operations: List[Tuple[int, int]] = []
    # One-off publish operation (N <= ~300): O(N^2) on a Python list is cheap.
    for target_index, key in enumerate(target):
        current_index = current.index(key)
        if current_index == target_index:
            continue
        if current_index > target_index:
            insert_before = target_index
        else:
            insert_before = target_index + 1
        operations.append((current_index, insert_before))
        current = simulate_reorder(current, current_index, insert_before, 1)

    if current != target:
        raise AssertionError("Plan przesuniec nie odtwarza kolejnosci docelowej")
    return operations


class Publisher:
    """Coordinate a full publication: fresh read -> sync -> reorder plan -> read-back."""
    def __init__(
        self,
        service,
        repository,
        playlist_id: str,
        initial_rating: float = INITIAL_RATING,
        match_duplicates_by_name: bool = True,
        remove_missing: bool = False,
    ):
        """Store dependencies and the ID of the playlist to publish."""
        self.service = service
        self.repository = repository
        self.playlist_id = playlist_id
        self.initial_rating = float(initial_rating)
        self.match_duplicates_by_name = bool(match_duplicates_by_name)
        self.remove_missing = bool(remove_missing)

    def _fetch_playlist(self):
        return self.service.fetch_playlist(
            self.playlist_id,
            match_duplicates_by_name=self.match_duplicates_by_name,
        )

    def _sync_playlist(self, data):
        return self.repository.sync_playlist(
            playlist_id=self.playlist_id,
            name=data.name,
            items=data.items,
            snapshot_id=data.snapshot_id,
            initial_rating=self.initial_rating,
            remove_missing=self.remove_missing,
        )

    def _resync_after_failure(self) -> None:
        """Best-effort refresh of local state after a partially applied publish."""
        try:
            fresh = self._fetch_playlist()
        except Exception:
            return
        try:
            self._sync_playlist(fresh)
        except Exception:
            return

    def publish(
        self, progress_callback: Optional[Callable[[int, int], None]] = None
    ) -> PublishResult:
        """Run the publication flow and return a PublishResult."""
        data = self._fetch_playlist()
        if not data.items:
            raise PublishError("empty_playlist", "empty")

        sync = self._sync_playlist(data)
        ratings: Dict[str, Rating] = {
            rating.track_key: rating
            for rating in self.repository.get_active_tracks(self.playlist_id)
        }
        marked_keys = {
            track_key
            for track_key, rating in ratings.items()
            if rating.marked_for_removal
        }
        positions_by_uri: Dict[str, List[int]] = {}
        unremovable_keys = set()
        for item in data.items:
            if item.track_key not in marked_keys:
                continue
            uri = str(item.uri or "")
            track_id = uri[len("spotify:track:"):] if uri.startswith("spotify:track:") else ""
            if item.is_local or not track_id:
                unremovable_keys.add(item.track_key)
                continue
            positions_by_uri.setdefault(uri, []).append(int(item.position))

        removal_items = [
            {"uri": uri, "positions": sorted(positions)}
            for uri, positions in sorted(positions_by_uri.items())
        ]
        removed_positions = {
            position
            for positions in positions_by_uri.values()
            for position in positions
        }
        snapshot_id = data.snapshot_id
        if removal_items:
            new_snapshot = self.service.remove_playlist_items(
                self.playlist_id,
                removal_items,
                snapshot_id=snapshot_id,
            )
            if new_snapshot:
                snapshot_id = new_snapshot

        try:
            remaining_items = [
                item for item in data.items if int(item.position) not in removed_positions
            ]
            target_items = build_target_order(remaining_items, ratings)
            current_keys = [item.item_key for item in remaining_items]
            target_keys = [item.item_key for item in target_items]
            operations = plan_reorders(current_keys, target_keys)

            total = len(operations)
            if progress_callback is not None:
                progress_callback(0, total)
            for index, (range_start, insert_before) in enumerate(operations, start=1):
                new_snapshot = self.service.reorder_playlist_items(
                    self.playlist_id,
                    range_start,
                    insert_before,
                    range_length=1,
                    snapshot_id=snapshot_id,
                )
                if new_snapshot:
                    snapshot_id = new_snapshot
                if progress_callback is not None:
                    progress_callback(index, total)

            fresh = self._fetch_playlist()
            readback_sync = self._sync_playlist(fresh)
        except Exception:
            if removal_items:
                self._resync_after_failure()
            raise

        expected_uris = [item.uri for item in target_items]
        actual_uris = [item.uri for item in fresh.items]
        limit = min(len(expected_uris), len(actual_uris))
        mismatch: Optional[int] = None
        for index in range(limit):
            if expected_uris[index] != actual_uris[index]:
                mismatch = index
                break
        if mismatch is None and len(expected_uris) != len(actual_uris):
            mismatch = limit

        verified = mismatch is None
        expected_title = (
            target_items[mismatch].name if mismatch is not None and mismatch < len(target_items) else None
        )
        actual_title = (
            fresh.items[mismatch].name if mismatch is not None and mismatch < len(fresh.items) else None
        )
        return PublishResult(
            operations=total,
            total_items=len(fresh.items),
            verified=verified,
            sync=sync,
            readback_sync=readback_sync,
            first_mismatch_index=mismatch,
            expected_title=expected_title,
            actual_title=actual_title,
            removed_count=len(removed_positions),
            unremovable_count=len(unremovable_keys),
        )
