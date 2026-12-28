"""Warstwa dostepu do SQLite: schemat, synchronizacja playlisty, glosy, ustawienia."""

import functools
import json
import sqlite3
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, Iterable, List, Mapping, Optional, Sequence, Tuple

from defaults import INITIAL_RATING
from elo import EloConfig, EloUpdate, update_ratings
from models import (
    ComparisonImportResult,
    PlaylistData,
    PlaylistItem,
    Rating,
    SyncResult,
)
from seeding import position_ratings

_PAIR_SEP = "\t"
_SQL_CHUNK = 400
_START_ORDER_PREFIX = "presorted_start_order:"

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS playlists (
    playlist_id TEXT PRIMARY KEY,
    name TEXT NOT NULL DEFAULT '',
    snapshot_id TEXT,
    last_synced_at TEXT,
    rating_mode TEXT NOT NULL DEFAULT 'default'
);

CREATE TABLE IF NOT EXISTS ratings (
    playlist_id TEXT NOT NULL,
    track_key TEXT NOT NULL,
    track_id TEXT,
    uri TEXT,
    name TEXT NOT NULL DEFAULT '',
    artists TEXT NOT NULL DEFAULT '',
    image_url TEXT,
    duration_ms INTEGER NOT NULL DEFAULT 0,
    is_local INTEGER NOT NULL DEFAULT 0,
    rating REAL NOT NULL,
    games INTEGER NOT NULL DEFAULT 0,
    wins INTEGER NOT NULL DEFAULT 0,
    losses INTEGER NOT NULL DEFAULT 0,
    active INTEGER NOT NULL DEFAULT 1,
    marked_for_removal INTEGER NOT NULL DEFAULT 0,
    first_seen_at TEXT NOT NULL,
    last_seen_at TEXT NOT NULL,
    PRIMARY KEY (playlist_id, track_key)
);

CREATE INDEX IF NOT EXISTS idx_ratings_active
    ON ratings (playlist_id, active);

CREATE TABLE IF NOT EXISTS playlist_items (
    playlist_id TEXT NOT NULL,
    item_key TEXT NOT NULL,
    position INTEGER NOT NULL,
    track_key TEXT NOT NULL,
    track_id TEXT,
    uri TEXT,
    name TEXT NOT NULL DEFAULT '',
    artists TEXT NOT NULL DEFAULT '',
    image_url TEXT,
    duration_ms INTEGER NOT NULL DEFAULT 0,
    is_local INTEGER NOT NULL DEFAULT 0,
    is_duplicate INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (playlist_id, item_key)
);

CREATE INDEX IF NOT EXISTS idx_items_position
    ON playlist_items (playlist_id, position);

CREATE INDEX IF NOT EXISTS idx_items_track
    ON playlist_items (playlist_id, track_key, is_duplicate);

CREATE TABLE IF NOT EXISTS comparisons (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    playlist_id TEXT NOT NULL,
    track_a_key TEXT NOT NULL,
    track_b_key TEXT NOT NULL,
    pair_key TEXT NOT NULL,
    winner_key TEXT,
    rating_a_before REAL NOT NULL,
    rating_b_before REAL NOT NULL,
    rating_a_after REAL NOT NULL,
    rating_b_after REAL NOT NULL,
    k_a REAL NOT NULL,
    k_b REAL NOT NULL,
    expected_a REAL NOT NULL,
    expected_b REAL NOT NULL,
    created_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_comparisons_pair
    ON comparisons (playlist_id, pair_key);

CREATE INDEX IF NOT EXISTS idx_comparisons_created
    ON comparisons (playlist_id, created_at);

CREATE TABLE IF NOT EXISTS track_aliases (
    playlist_id TEXT NOT NULL,
    alias_key TEXT NOT NULL,
    canonical_key TEXT NOT NULL,
    PRIMARY KEY (playlist_id, alias_key)
);

CREATE INDEX IF NOT EXISTS idx_track_aliases_canonical
    ON track_aliases (playlist_id, canonical_key);

CREATE TABLE IF NOT EXISTS comparison_imports (
    target_playlist_id TEXT NOT NULL,
    source_playlist_id TEXT NOT NULL,
    source_comparison_id INTEGER NOT NULL,
    target_comparison_id INTEGER NOT NULL,
    imported_at TEXT NOT NULL,
    PRIMARY KEY (target_playlist_id, source_playlist_id, source_comparison_id)
);

CREATE INDEX IF NOT EXISTS idx_comparison_imports_target
    ON comparison_imports (target_playlist_id, target_comparison_id);

CREATE TABLE IF NOT EXISTS settings (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
"""


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def normalize_pair(a: str, b: str) -> Tuple[str, str]:
    return (a, b) if a <= b else (b, a)


def make_pair_key(a: str, b: str) -> str:
    left, right = normalize_pair(a, b)
    return f"{left}{_PAIR_SEP}{right}"


def _row_to_rating(row: sqlite3.Row) -> Rating:
    return Rating(
        track_key=row["track_key"],
        track_id=row["track_id"],
        uri=row["uri"],
        name=row["name"],
        artists=row["artists"],
        image_url=row["image_url"],
        duration_ms=int(row["duration_ms"]),
        is_local=bool(row["is_local"]),
        rating=float(row["rating"]),
        games=int(row["games"]),
        wins=int(row["wins"]),
        losses=int(row["losses"]),
        active=bool(row["active"]),
        marked_for_removal=bool(row["marked_for_removal"]),
    )


def _synchronized(method):
    """Serializuje dostep do wspolnego polaczenia SQLite miedzy watkami."""

    @functools.wraps(method)
    def wrapper(self, *args, **kwargs):
        with self._lock:
            return method(self, *args, **kwargs)

    return wrapper


class Repository:
    def __init__(self, db_path):
        self.db_path = str(db_path)
        self._lock = threading.RLock()
        if self.db_path == ":memory:":
            self.conn = sqlite3.connect(":memory:", check_same_thread=False)
        else:
            Path(self.db_path).parent.mkdir(parents=True, exist_ok=True)
            self.conn = sqlite3.connect(self.db_path, check_same_thread=False)
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA foreign_keys = ON")
        with self.conn:
            self.conn.executescript(SCHEMA_SQL)
            rating_columns = {
                row["name"] for row in self.conn.execute("PRAGMA table_info(ratings)")
            }
            if "marked_for_removal" not in rating_columns:
                self.conn.execute(
                    "ALTER TABLE ratings ADD COLUMN marked_for_removal "
                    "INTEGER NOT NULL DEFAULT 0"
                )

    # -- lifecycle ---------------------------------------------------------

    @_synchronized
    def close(self) -> None:
        self.conn.close()

    def __enter__(self) -> "Repository":
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        self.close()

    # -- naprawa tozsamosci po relinkowaniu Spotify -------------------------

    def _remap_comparison_keys(
        self, playlist_id: str, alias_key: str, canonical_key: str
    ) -> None:
        rows = self.conn.execute(
            """
            SELECT id, track_a_key, track_b_key, winner_key
            FROM comparisons
            WHERE playlist_id = ?
              AND (track_a_key = ? OR track_b_key = ? OR winner_key = ?)
            """,
            (playlist_id, alias_key, alias_key, alias_key),
        ).fetchall()
        for row in rows:
            track_a = (
                canonical_key if row["track_a_key"] == alias_key else row["track_a_key"]
            )
            track_b = (
                canonical_key if row["track_b_key"] == alias_key else row["track_b_key"]
            )
            winner = (
                canonical_key if row["winner_key"] == alias_key else row["winner_key"]
            )
            self.conn.execute(
                """
                UPDATE comparisons
                SET track_a_key = ?, track_b_key = ?, winner_key = ?, pair_key = ?
                WHERE playlist_id = ? AND id = ?
                """,
                (
                    track_a,
                    track_b,
                    winner,
                    make_pair_key(track_a, track_b),
                    playlist_id,
                    row["id"],
                ),
            )

    def _merge_rating_rows(
        self,
        playlist_id: str,
        canonical_key: str,
        canonical_row: sqlite3.Row,
        alias_key: str,
        alias_row: sqlite3.Row,
    ) -> None:
        if str(canonical_row["first_seen_at"] or "") <= str(
            alias_row["first_seen_at"] or ""
        ):
            base_row, newer_row = canonical_row, alias_row
            newer_key = alias_key
        else:
            base_row, newer_row = alias_row, canonical_row
            newer_key = canonical_key

        rating = float(base_row["rating"])
        games = int(base_row["games"])
        wins = int(base_row["wins"])
        losses = int(base_row["losses"])

        # Odtwarzamy przebieg ELO nowszej historii na stanie starszej, aby
        # scalic rozdzielone glosy bez tracenia gier i bez podwojnego liczenia.
        replay_rows = self.conn.execute(
            """
            SELECT track_a_key, track_b_key, winner_key,
                   rating_a_before, rating_b_before
            FROM comparisons
            WHERE playlist_id = ? AND (track_a_key = ? OR track_b_key = ?)
            ORDER BY created_at ASC, id ASC
            """,
            (playlist_id, newer_key, newer_key),
        ).fetchall()
        config = EloConfig()
        for comparison in replay_rows:
            if comparison["track_a_key"] == newer_key:
                opponent_rating = float(comparison["rating_b_before"])
            else:
                opponent_rating = float(comparison["rating_a_before"])
            winner_key = comparison["winner_key"]
            if winner_key is None:
                winner_is_ours = None
            else:
                winner_is_ours = winner_key == newer_key
            update = update_ratings(
                rating, games, opponent_rating, 0, winner_is_ours, config
            )
            rating = update.rating_a
            games += 1
            if winner_is_ours is True:
                wins += 1
            elif winner_is_ours is False:
                losses += 1

        first_seen_values = [
            str(row["first_seen_at"])
            for row in (canonical_row, alias_row)
            if row["first_seen_at"]
        ]
        last_seen_values = [
            str(row["last_seen_at"])
            for row in (canonical_row, alias_row)
            if row["last_seen_at"]
        ]
        first_seen_at = min(first_seen_values) if first_seen_values else utc_now_iso()
        last_seen_at = max(last_seen_values) if last_seen_values else first_seen_at
        marked = int(
            bool(base_row["marked_for_removal"])
            or bool(newer_row["marked_for_removal"])
        )
        self.conn.execute(
            """
            UPDATE ratings
            SET track_id = ?, uri = ?, name = ?, artists = ?, image_url = ?,
                duration_ms = ?, is_local = ?, rating = ?, games = ?, wins = ?,
                losses = ?, active = ?, marked_for_removal = ?,
                first_seen_at = ?, last_seen_at = ?
            WHERE playlist_id = ? AND track_key = ?
            """,
            (
                base_row["track_id"],
                base_row["uri"],
                base_row["name"],
                base_row["artists"],
                base_row["image_url"],
                int(base_row["duration_ms"]),
                int(base_row["is_local"]),
                float(rating),
                games,
                wins,
                losses,
                int(bool(base_row["active"]) or bool(newer_row["active"])),
                marked,
                first_seen_at,
                last_seen_at,
                playlist_id,
                canonical_key,
            ),
        )
        self.conn.execute(
            "DELETE FROM ratings WHERE playlist_id = ? AND track_key = ?",
            (playlist_id, alias_key),
        )

    def _merge_alias_rating_keys(
        self, playlist_id: str, alias_map: Mapping[str, str]
    ) -> None:
        if not alias_map:
            return
        for alias_key, canonical_key in alias_map.items():
            if alias_key == canonical_key:
                continue
            rows = {
                row["track_key"]: row
                for row in self.conn.execute(
                    """
                    SELECT * FROM ratings
                    WHERE playlist_id = ? AND track_key IN (?, ?)
                    """,
                    (playlist_id, alias_key, canonical_key),
                ).fetchall()
            }
            alias_row = rows.get(alias_key)
            canonical_row = rows.get(canonical_key)
            if alias_row is not None:
                if canonical_row is None:
                    self.conn.execute(
                        "UPDATE ratings SET track_key = ? "
                        "WHERE playlist_id = ? AND track_key = ?",
                        (canonical_key, playlist_id, alias_key),
                    )
                else:
                    self._merge_rating_rows(
                        playlist_id,
                        canonical_key,
                        canonical_row,
                        alias_key,
                        alias_row,
                    )
            self._remap_comparison_keys(playlist_id, alias_key, canonical_key)

    def _remap_start_order_aliases(
        self, playlist_id: str, alias_map: Mapping[str, str]
    ) -> None:
        stored_order = self._read_start_order(playlist_id)
        if stored_order is None:
            return
        remapped: List[str] = []
        seen = set()
        for key in stored_order:
            target = alias_map.get(key, key)
            if target not in seen:
                remapped.append(target)
                seen.add(target)
        self._write_start_order(playlist_id, remapped)

    # -- playlists / sync --------------------------------------------------

    @_synchronized
    def sync_playlist(
        self,
        playlist_id: str,
        name: str,
        items: Sequence[PlaylistItem],
        snapshot_id: Optional[str] = None,
        initial_rating: float = INITIAL_RATING,
        now: Optional[str] = None,
        remove_missing: bool = False,
    ) -> SyncResult:
        """Podmienia aktualny sklad playlisty, zachowujac ratingi znanych utworow.

        - Nowe logiczne utwory (primary) dostaja `initial_rating` i 0 gier.
        - Utwory, ktorych nie ma juz na playliscie: active=0 (rating zostaje),
          a gdy `remove_missing=True` sa trwale usuwane z bazy (rating,
          porownania i wpisy w migawce kolejnosci startowej).
        - Utwory, ktore wracaja po usunieciu: active=1 z zapamietanym ratingiem.
        """
        now = now or utc_now_iso()
        ordered = sorted(items, key=lambda it: it.position)

        item_keys = [it.item_key for it in ordered]
        if len(set(item_keys)) != len(item_keys):
            raise ValueError("Zduplikowany item_key w danych playlisty")

        primary: Dict[str, PlaylistItem] = {}
        for item in ordered:
            primary.setdefault(item.track_key, item)

        # Ulotne aliasy z relinkowania Spotify (np. poprzednie ID z rynku)
        # mapujemy na stabilny klucz oryginalnego utworu. Nie ruszamy klucza,
        # ktory jest aktualnie osobnym primary innej pozycji playlisty.
        alias_map: Dict[str, str] = {}
        for item in ordered:
            canonical_key = item.track_key
            for raw_alias in getattr(item, "alias_track_keys", ()) or ():
                alias_key = str(raw_alias)
                if (
                    not alias_key
                    or alias_key == canonical_key
                    or alias_key in primary
                ):
                    continue
                alias_map.setdefault(alias_key, canonical_key)

        with self.conn:
            self._merge_alias_rating_keys(playlist_id, alias_map)
            if alias_map:
                self._remap_start_order_aliases(playlist_id, alias_map)
            for alias_key, canonical_key in alias_map.items():
                self.conn.execute(
                    """
                    INSERT INTO track_aliases (
                        playlist_id, alias_key, canonical_key
                    )
                    VALUES (?, ?, ?)
                    ON CONFLICT(playlist_id, alias_key) DO UPDATE SET
                        canonical_key = excluded.canonical_key
                    """,
                    (playlist_id, alias_key, canonical_key),
                )
            primary_keys = list(primary)
            for start in range(0, len(primary_keys), _SQL_CHUNK):
                chunk = primary_keys[start:start + _SQL_CHUNK]
                placeholders = ",".join("?" for _ in chunk)
                self.conn.execute(
                    f"DELETE FROM track_aliases WHERE playlist_id = ? "
                    f"AND alias_key IN ({placeholders})",
                    [playlist_id, *chunk],
                )

            existing_rows = self.conn.execute(
                "SELECT track_key, active FROM ratings WHERE playlist_id = ?",
                (playlist_id,),
            ).fetchall()
            existing = {row["track_key"]: int(row["active"]) for row in existing_rows}
            previous_active = {key for key, active in existing.items() if active == 1}

            new_keys: List[str] = []
            reactivated_keys: List[str] = []

            for track_key, item in primary.items():
                metadata = (
                    item.track_id,
                    item.uri,
                    item.name,
                    item.artists,
                    item.image_url,
                    int(item.duration_ms),
                    int(item.is_local),
                )
                if track_key in existing:
                    self.conn.execute(
                        """
                        UPDATE ratings
                        SET track_id = ?, uri = ?, name = ?, artists = ?, image_url = ?,
                            duration_ms = ?, is_local = ?, active = 1, last_seen_at = ?
                        WHERE playlist_id = ? AND track_key = ?
                        """,
                        (*metadata, now, playlist_id, track_key),
                    )
                    if existing[track_key] == 0:
                        reactivated_keys.append(track_key)
                else:
                    self.conn.execute(
                        """
                        INSERT INTO ratings (
                            track_key, track_id, uri, name, artists, image_url,
                            duration_ms, is_local, rating, games, wins, losses,
                            active, first_seen_at, last_seen_at, playlist_id
                        )
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 0, 0, 0, 1, ?, ?, ?)
                        """,
                        (track_key, *metadata, float(initial_rating), now, now, playlist_id),
                    )
                    new_keys.append(track_key)

            removed_keys = sorted(previous_active - set(primary))
            if remove_missing:
                current_keys = set(primary)
                stale_keys = sorted(set(existing) - current_keys)
                for start in range(0, len(stale_keys), _SQL_CHUNK):
                    chunk = stale_keys[start:start + _SQL_CHUNK]
                    placeholders = ",".join("?" for _ in chunk)
                    self.conn.execute(
                        f"DELETE FROM ratings WHERE playlist_id = ? "
                        f"AND track_key IN ({placeholders})",
                        [playlist_id, *chunk],
                    )

                comparison_keys = set(stale_keys)
                for row in self.conn.execute(
                    """
                    SELECT track_a_key AS track_key FROM comparisons
                    WHERE playlist_id = ?
                    UNION
                    SELECT track_b_key AS track_key FROM comparisons
                    WHERE playlist_id = ?
                    UNION
                    SELECT winner_key AS track_key FROM comparisons
                    WHERE playlist_id = ? AND winner_key IS NOT NULL
                    """,
                    (playlist_id, playlist_id, playlist_id),
                ).fetchall():
                    comparison_keys.add(str(row["track_key"]))
                missing_from_comparisons = sorted(
                    key for key in comparison_keys if key not in current_keys
                )
                for start in range(
                    0, len(missing_from_comparisons), _SQL_CHUNK
                ):
                    chunk = missing_from_comparisons[
                        start:start + _SQL_CHUNK
                    ]
                    placeholders = ",".join("?" for _ in chunk)
                    self.conn.execute(
                        f"DELETE FROM comparisons WHERE playlist_id = ? "
                        f"AND (track_a_key IN ({placeholders}) "
                        f"OR track_b_key IN ({placeholders}) "
                        f"OR winner_key IN ({placeholders}))",
                        [playlist_id, *chunk, *chunk, *chunk],
                    )

                for start in range(0, len(stale_keys), _SQL_CHUNK):
                    chunk = stale_keys[start:start + _SQL_CHUNK]
                    placeholders = ",".join("?" for _ in chunk)
                    self.conn.execute(
                        f"DELETE FROM track_aliases WHERE playlist_id = ? "
                        f"AND (alias_key IN ({placeholders}) "
                        f"OR canonical_key IN ({placeholders}))",
                        [playlist_id, *chunk, *chunk],
                    )
                self.conn.execute(
                    """
                    DELETE FROM comparison_imports
                    WHERE target_playlist_id = ?
                      AND target_comparison_id NOT IN (
                          SELECT id FROM comparisons WHERE playlist_id = ?
                      )
                    """,
                    (playlist_id, playlist_id),
                )
                self.conn.execute(
                    """
                    DELETE FROM comparison_imports
                    WHERE source_playlist_id = ?
                      AND source_comparison_id NOT IN (
                          SELECT id FROM comparisons WHERE playlist_id = ?
                      )
                    """,
                    (playlist_id, playlist_id),
                )

                stored_order = self._read_start_order(playlist_id)
                if stored_order is not None:
                    pruned_order = [
                        key for key in stored_order if key in current_keys
                    ]
                    if pruned_order != stored_order:
                        self._write_start_order(playlist_id, pruned_order)
            else:
                for track_key in removed_keys:
                    self.conn.execute(
                        "UPDATE ratings SET active = 0 "
                        "WHERE playlist_id = ? AND track_key = ?",
                        (playlist_id, track_key),
                    )

            self.conn.execute("DELETE FROM playlist_items WHERE playlist_id = ?", (playlist_id,))
            self.conn.executemany(
                """
                INSERT INTO playlist_items (
                    playlist_id, item_key, position, track_key, track_id, uri,
                    name, artists, image_url, duration_ms, is_local, is_duplicate
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                [
                    (
                        playlist_id,
                        item.item_key,
                        int(item.position),
                        item.track_key,
                        item.track_id,
                        item.uri,
                        item.name,
                        item.artists,
                        item.image_url,
                        int(item.duration_ms),
                        int(item.is_local),
                        int(item.is_duplicate),
                    )
                    for item in ordered
                ],
            )
            self.conn.execute(
                """
                INSERT INTO playlists (playlist_id, name, snapshot_id, last_synced_at)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(playlist_id) DO UPDATE SET
                    name = excluded.name,
                    snapshot_id = excluded.snapshot_id,
                    last_synced_at = excluded.last_synced_at
                """,
                (playlist_id, name, snapshot_id, now),
            )

            # F15: kolejnosc startowa trybu presorted jest migawka z chwili
            # rozpoczecia; kolejne synci (np. po publikacji) tylko dopisuja
            # nowe utwory i nie przesuwaja juz zapisanej kolejnosci.
            mode_row = self.conn.execute(
                "SELECT rating_mode FROM playlists WHERE playlist_id = ?",
                (playlist_id,),
            ).fetchone()
            if mode_row is not None and mode_row["rating_mode"] == "presorted":
                current_keys = list(primary)
                stored_order = self._read_start_order(playlist_id)
                if stored_order is None:
                    merged_order = current_keys
                else:
                    seen = set(stored_order)
                    merged_order = list(stored_order)
                    for key in current_keys:
                        if key not in seen:
                            merged_order.append(key)
                            seen.add(key)
                self._write_start_order(playlist_id, merged_order)

        return SyncResult(
            new_keys=tuple(new_keys),
            reactivated_keys=tuple(reactivated_keys),
            removed_keys=tuple(removed_keys),
            active_count=len(primary),
            duplicate_count=sum(1 for item in ordered if item.is_duplicate),
            total_items=len(ordered),
        )

    @_synchronized
    def get_playlist(self, playlist_id: str) -> Optional[Dict[str, Optional[str]]]:
        row = self.conn.execute(
            "SELECT playlist_id, name, snapshot_id, last_synced_at, rating_mode "
            "FROM playlists WHERE playlist_id = ?",
            (playlist_id,),
        ).fetchone()
        if row is None:
            return None
        return {
            "playlist_id": row["playlist_id"],
            "name": row["name"],
            "snapshot_id": row["snapshot_id"],
            "last_synced_at": row["last_synced_at"],
            "rating_mode": row["rating_mode"] or "default",
        }

    @_synchronized
    def get_playlist_items(self, playlist_id: str) -> List[PlaylistItem]:
        rows = self.conn.execute(
            """
            SELECT item_key, position, track_key, track_id, uri, name, artists,
                   image_url, duration_ms, is_local, is_duplicate
            FROM playlist_items
            WHERE playlist_id = ?
            ORDER BY position ASC
            """,
            (playlist_id,),
        ).fetchall()
        return [
            PlaylistItem(
                item_key=row["item_key"],
                position=int(row["position"]),
                track_key=row["track_key"],
                track_id=row["track_id"],
                uri=row["uri"],
                name=row["name"],
                artists=row["artists"],
                image_url=row["image_url"],
                duration_ms=int(row["duration_ms"]),
                is_local=bool(row["is_local"]),
                is_duplicate=bool(row["is_duplicate"]),
            )
            for row in rows
        ]

    # -- ratings -----------------------------------------------------------

    @_synchronized
    def get_active_tracks(self, playlist_id: str) -> List[Rating]:
        rows = self.conn.execute(
            """
            SELECT track_key, track_id, uri, name, artists, image_url, duration_ms,
                   is_local, rating, games, wins, losses, active, marked_for_removal
            FROM ratings
            WHERE playlist_id = ? AND active = 1
            ORDER BY rating DESC, wins DESC, track_key ASC
            """,
            (playlist_id,),
        ).fetchall()
        return [_row_to_rating(row) for row in rows]

    @_synchronized
    def get_ranked_tracks(self, playlist_id: str) -> List[Rating]:
        """Aktywne primary posortowane jak publikacja: ELO, wygrane, pozycja na playliscie.

        Przy rownych ratingach i wygranych zachowana jest pierwotna kolejnosc
        z playlisty (pierwsze wystawienie danego `track_key`).
        """
        rows = self.conn.execute(
            """
            SELECT track_key, track_id, uri, name, artists, image_url, duration_ms,
                   is_local, rating, games, wins, losses, active, marked_for_removal
            FROM ratings
            WHERE playlist_id = ? AND active = 1
            """,
            (playlist_id,),
        ).fetchall()
        ratings = [_row_to_rating(row) for row in rows]
        item_rows = self.conn.execute(
            """
            SELECT track_key, MIN(position) AS first_position
            FROM playlist_items
            WHERE playlist_id = ?
            GROUP BY track_key
            """,
            (playlist_id,),
        ).fetchall()
        positions = {
            row["track_key"]: int(row["first_position"]) for row in item_rows
        }
        missing = 10**9
        ratings.sort(
            key=lambda r: (
                -float(r.rating),
                -int(r.wins),
                positions.get(r.track_key, missing),
                r.track_key,
            )
        )
        return ratings

    @_synchronized
    def get_track_rating(self, playlist_id: str, track_key: str) -> Optional[Rating]:
        row = self.conn.execute(
            """
            SELECT track_key, track_id, uri, name, artists, image_url, duration_ms,
                   is_local, rating, games, wins, losses, active, marked_for_removal
            FROM ratings
            WHERE playlist_id = ? AND track_key = ?
            """,
            (playlist_id, track_key),
        ).fetchone()
        return _row_to_rating(row) if row is not None else None

    # -- comparisons -------------------------------------------------------

    @_synchronized
    def record_vote(
        self,
        playlist_id: str,
        track_a_key: str,
        track_b_key: str,
        winner_key: Optional[str],
        rating_a_before: float,
        rating_b_before: float,
        update: EloUpdate,
        now: Optional[str] = None,
        removal_marks: Optional[Mapping[str, bool]] = None,
    ) -> int:
        """Zapisuje pojedynek i aktualizuje ratingi obu utworow w jednej transakcji."""
        if track_a_key == track_b_key:
            raise ValueError("Nie mozna porownac utworu z samym soba")
        if winner_key is not None and winner_key not in (track_a_key, track_b_key):
            raise ValueError("winner_key musi byc jednym z porownywanych utworow")
        if removal_marks is not None and set(removal_marks) != {
            track_a_key,
            track_b_key,
        }:
            raise ValueError("removal_marks musi zawierac oba porownywane utwory")
        now = now or utc_now_iso()
        a_won = int(winner_key == track_a_key) if winner_key is not None else 0
        b_won = int(winner_key == track_b_key) if winner_key is not None else 0
        a_lost = int(winner_key == track_b_key) if winner_key is not None else 0
        b_lost = int(winner_key == track_a_key) if winner_key is not None else 0
        mark_a = (
            int(bool(removal_marks[track_a_key]))
            if removal_marks is not None
            else None
        )
        mark_b = (
            int(bool(removal_marks[track_b_key]))
            if removal_marks is not None
            else None
        )

        with self.conn:
            cur = self.conn.execute(
                """
                UPDATE ratings
                SET rating = ?, games = games + 1, wins = wins + ?, losses = losses + ?,
                    marked_for_removal = COALESCE(?, marked_for_removal)
                WHERE playlist_id = ? AND track_key = ?
                """,
                (float(update.rating_a), a_won, a_lost, mark_a, playlist_id, track_a_key),
            )
            if cur.rowcount != 1:
                raise KeyError(f"Brak utworu w ratings: {track_a_key}")

            cur = self.conn.execute(
                """
                UPDATE ratings
                SET rating = ?, games = games + 1, wins = wins + ?, losses = losses + ?,
                    marked_for_removal = COALESCE(?, marked_for_removal)
                WHERE playlist_id = ? AND track_key = ?
                """,
                (float(update.rating_b), b_won, b_lost, mark_b, playlist_id, track_b_key),
            )
            if cur.rowcount != 1:
                raise KeyError(f"Brak utworu w ratings: {track_b_key}")

            cur = self.conn.execute(
                """
                INSERT INTO comparisons (
                    playlist_id, track_a_key, track_b_key, pair_key, winner_key,
                    rating_a_before, rating_b_before, rating_a_after, rating_b_after,
                    k_a, k_b, expected_a, expected_b, created_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    playlist_id,
                    track_a_key,
                    track_b_key,
                    make_pair_key(track_a_key, track_b_key),
                    winner_key,
                    float(rating_a_before),
                    float(rating_b_before),
                    float(update.rating_a),
                    float(update.rating_b),
                    float(update.k_a),
                    float(update.k_b),
                    float(update.expected_a),
                    float(update.expected_b),
                    now,
                ),
            )
            return int(cur.lastrowid)

    @_synchronized
    def get_pair_counts(
        self,
        playlist_id: str,
        pairs: Iterable[Tuple[str, str]],
    ) -> Dict[Tuple[str, str], int]:
        """Zwraca liczbe rozegranych pojedynkow dla podanych par (klucz: para normalna)."""
        normalized_by_key: Dict[str, Tuple[str, str]] = {}
        for a, b in pairs:
            if a == b:
                continue
            normalized = normalize_pair(a, b)
            normalized_by_key[make_pair_key(*normalized)] = normalized

        result: Dict[Tuple[str, str], int] = {}
        keys = list(normalized_by_key)
        for start in range(0, len(keys), _SQL_CHUNK):
            chunk = keys[start:start + _SQL_CHUNK]
            placeholders = ",".join("?" for _ in chunk)
            rows = self.conn.execute(
                f"""
                SELECT pair_key, COUNT(*) AS cnt
                FROM comparisons
                WHERE playlist_id = ? AND pair_key IN ({placeholders})
                GROUP BY pair_key
                """,
                [playlist_id, *chunk],
            ).fetchall()
            for row in rows:
                result[normalized_by_key[row["pair_key"]]] = int(row["cnt"])
        return result

    @_synchronized
    def get_comparison_count(self, playlist_id: str) -> int:
        row = self.conn.execute(
            "SELECT COUNT(*) AS cnt FROM comparisons WHERE playlist_id = ?",
            (playlist_id,),
        ).fetchone()
        return int(row["cnt"])

    @staticmethod
    def _import_metadata_key(
        name, artists, duration_ms, is_local
    ) -> Optional[Tuple[str, str, int]]:
        if bool(is_local):
            return None
        try:
            duration = int(duration_ms or 0)
        except (TypeError, ValueError):
            return None
        title = str(name or "")
        artist_text = str(artists or "")
        if (
            duration <= 0
            or not title.strip()
            or title.strip() in ("(bez tytułu)", "(niedostępny utwór)")
            or not artist_text.strip()
            or artist_text == "Nieznany artysta"
        ):
            return None
        return (title, artist_text, duration)

    @_synchronized
    def import_comparisons(
        self,
        playlist_id: str,
        group_duplicates_by_name: bool = True,
        elo_config: Optional[EloConfig] = None,
        now: Optional[str] = None,
        backup_dir=None,
        create_backup: bool = True,
    ) -> ComparisonImportResult:
        """Importuje wyniki porownan z innych playlist do wskazanej playlisty.

        Kolejnosc zrodlowa jest chronologiczna (`created_at`, `id`). Dla kazdego
        porownania, ktorego oba utwory istnieja na playliscie docelowej (po
        kluczu, tozsamosci Spotify, aliasach oraz - gdy wlaczone - grupowaniu
        duplikatow po nazwie), zapisuje nowy wiersz `comparisons` i przelicza
        ELO od aktualnych ratingow docelowych. Powtorny import tego samego
        porownania zrodlowego jest pomijany. Inne playlisty pozostaja bez zmian.
        """
        timestamp = now or utc_now_iso()
        config = elo_config or EloConfig()
        active_rows = self.conn.execute(
            """
            SELECT track_key, track_id, uri, name, artists, duration_ms,
                   is_local, rating, games, wins, losses
            FROM ratings
            WHERE playlist_id = ? AND active = 1
            """,
            (playlist_id,),
        ).fetchall()
        active_keys = {row["track_key"] for row in active_rows}

        identity: Dict[str, str] = {}
        ambiguous_identity = set()

        def add_identity(token, target_key: str) -> None:
            if not token:
                return
            value = str(token)
            if value in ambiguous_identity:
                return
            if value in identity:
                if identity[value] != target_key:
                    identity.pop(value, None)
                    ambiguous_identity.add(value)
                return
            identity[value] = target_key

        def add_uri_identity(uri, target_key: str) -> None:
            if not uri:
                return
            text = str(uri)
            add_identity(text, target_key)
            if text.startswith("spotify:track:"):
                add_identity(text[len("spotify:track:"):], target_key)

        for row in active_rows:
            if row["track_key"] not in active_keys:
                continue
            add_identity(row["track_id"], row["track_key"])
            add_uri_identity(row["uri"], row["track_key"])
        for row in self.conn.execute(
            "SELECT track_key, track_id, uri FROM playlist_items "
            "WHERE playlist_id = ?",
            (playlist_id,),
        ).fetchall():
            target_key = row["track_key"]
            if target_key not in active_keys:
                continue
            add_identity(row["track_id"], target_key)
            add_uri_identity(row["uri"], target_key)

        target_aliases: Dict[str, str] = {}
        for row in self.conn.execute(
            "SELECT alias_key, canonical_key FROM track_aliases "
            "WHERE playlist_id = ?",
            (playlist_id,),
        ).fetchall():
            alias_key = str(row["alias_key"])
            canonical_key = str(row["canonical_key"])
            if canonical_key in active_keys and alias_key not in active_keys:
                target_aliases[alias_key] = canonical_key

        target_metadata: Dict[Tuple[str, str, int], str] = {}
        ambiguous_metadata = set()
        if group_duplicates_by_name:
            for row in active_rows:
                metadata_key = self._import_metadata_key(
                    row["name"],
                    row["artists"],
                    row["duration_ms"],
                    row["is_local"],
                )
                if metadata_key is None or metadata_key in ambiguous_metadata:
                    continue
                prior = target_metadata.get(metadata_key)
                if prior is not None and prior != row["track_key"]:
                    target_metadata.pop(metadata_key, None)
                    ambiguous_metadata.add(metadata_key)
                else:
                    target_metadata[metadata_key] = row["track_key"]

        source_aliases_cache: Dict[str, Dict[str, str]] = {}
        source_metadata_cache: Dict[str, Dict[str, Tuple[str, str, int]]] = {}
        resolution_cache: Dict[Tuple[str, str], Optional[str]] = {}

        def source_aliases(source_playlist_id: str) -> Dict[str, str]:
            cached = source_aliases_cache.get(source_playlist_id)
            if cached is None:
                cached = {
                    str(row["alias_key"]): str(row["canonical_key"])
                    for row in self.conn.execute(
                        "SELECT alias_key, canonical_key FROM track_aliases "
                        "WHERE playlist_id = ?",
                        (source_playlist_id,),
                    ).fetchall()
                }
                source_aliases_cache[source_playlist_id] = cached
            return cached

        def source_metadata(
            source_playlist_id: str, key: str
        ) -> Optional[Tuple[str, str, int]]:
            cached = source_metadata_cache.get(source_playlist_id)
            if cached is None:
                cached = {}
                for row in self.conn.execute(
                    """
                    SELECT track_key, name, artists, duration_ms, is_local
                    FROM ratings WHERE playlist_id = ?
                    """,
                    (source_playlist_id,),
                ).fetchall():
                    metadata_key = self._import_metadata_key(
                        row["name"],
                        row["artists"],
                        row["duration_ms"],
                        row["is_local"],
                    )
                    if metadata_key is not None:
                        cached.setdefault(str(row["track_key"]), metadata_key)
                for row in self.conn.execute(
                    """
                    SELECT track_key, name, artists, duration_ms, is_local
                    FROM playlist_items WHERE playlist_id = ?
                    """,
                    (source_playlist_id,),
                ).fetchall():
                    metadata_key = self._import_metadata_key(
                        row["name"],
                        row["artists"],
                        row["duration_ms"],
                        row["is_local"],
                    )
                    if metadata_key is not None:
                        cached.setdefault(str(row["track_key"]), metadata_key)
                source_metadata_cache[source_playlist_id] = cached
            if key in cached:
                return cached[key]
            canonical = source_aliases(source_playlist_id).get(key)
            if canonical and canonical in cached:
                return cached[canonical]
            return None

        def resolve_source_key(source_playlist_id: str, key: str) -> Optional[str]:
            cache_key = (source_playlist_id, key)
            if cache_key in resolution_cache:
                return resolution_cache[cache_key]

            resolved: Optional[str] = None
            if key in active_keys:
                resolved = key
            elif key in identity:
                resolved = identity[key]
            elif key in target_aliases:
                resolved = target_aliases[key]
            else:
                canonical = source_aliases(source_playlist_id).get(key)
                if canonical and canonical != key:
                    if canonical in active_keys:
                        resolved = canonical
                    elif canonical in identity:
                        resolved = identity[canonical]
                    elif canonical in target_aliases:
                        resolved = target_aliases[canonical]
                if resolved is None and group_duplicates_by_name:
                    metadata_key = source_metadata(source_playlist_id, key)
                    if metadata_key is not None:
                        resolved = target_metadata.get(metadata_key)
            resolution_cache[cache_key] = resolved
            return resolved

        imported_links = {
            (str(row["source_playlist_id"]), int(row["source_comparison_id"]))
            for row in self.conn.execute(
                """
                SELECT source_playlist_id, source_comparison_id
                FROM comparison_imports WHERE target_playlist_id = ?
                """,
                (playlist_id,),
            ).fetchall()
        }
        source_rows = self.conn.execute(
            """
            SELECT id, playlist_id, track_a_key, track_b_key, winner_key,
                   created_at
            FROM comparisons
            WHERE playlist_id != ?
            ORDER BY created_at ASC, id ASC
            """,
            (playlist_id,),
        ).fetchall()

        already_imported = 0
        skipped_unmatched = 0
        skipped_self = 0
        source_playlists = set()
        plan = []
        for row in source_rows:
            source_playlist_id = str(row["playlist_id"])
            source_comparison_id = int(row["id"])
            source_playlists.add(source_playlist_id)
            if (source_playlist_id, source_comparison_id) in imported_links:
                already_imported += 1
                continue
            source_a = str(row["track_a_key"])
            source_b = str(row["track_b_key"])
            target_a = resolve_source_key(source_playlist_id, source_a)
            target_b = resolve_source_key(source_playlist_id, source_b)
            if target_a is None or target_b is None:
                skipped_unmatched += 1
                continue
            if target_a == target_b:
                skipped_self += 1
                continue
            source_winner = row["winner_key"]
            if source_winner is None:
                target_winner = None
            else:
                source_winner_key = str(source_winner)
                if source_winner_key == source_a:
                    target_winner = target_a
                elif source_winner_key == source_b:
                    target_winner = target_b
                else:
                    target_winner = resolve_source_key(
                        source_playlist_id, source_winner_key
                    )
                    if target_winner not in (target_a, target_b):
                        skipped_unmatched += 1
                        continue
            plan.append(
                (
                    source_playlist_id,
                    source_comparison_id,
                    target_a,
                    target_b,
                    target_winner,
                    str(row["created_at"] or timestamp),
                )
            )

        if not plan:
            return ComparisonImportResult(
                already_imported=already_imported,
                skipped_unmatched=skipped_unmatched,
                skipped_self=skipped_self,
                source_playlists=len(source_playlists),
            )

        backup_path = None
        if create_backup and (self.db_path != ":memory:" or backup_dir is not None):
            backup_path = self.backup_database(backup_dir)

        states = {
            row["track_key"]: [
                float(row["rating"]),
                int(row["games"]),
                int(row["wins"]),
                int(row["losses"]),
            ]
            for row in active_rows
        }
        touched = set()
        with self.conn:
            for (
                source_playlist_id,
                source_comparison_id,
                target_a,
                target_b,
                target_winner,
                created_at,
            ) in plan:
                state_a = states[target_a]
                state_b = states[target_b]
                rating_a_before = state_a[0]
                rating_b_before = state_b[0]
                winner_is_a = (
                    None if target_winner is None else target_winner == target_a
                )
                update = update_ratings(
                    rating_a_before,
                    state_a[1],
                    rating_b_before,
                    state_b[1],
                    winner_is_a,
                    config,
                )
                cur = self.conn.execute(
                    """
                    INSERT INTO comparisons (
                        playlist_id, track_a_key, track_b_key, pair_key,
                        winner_key, rating_a_before, rating_b_before,
                        rating_a_after, rating_b_after, k_a, k_b,
                        expected_a, expected_b, created_at
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        playlist_id,
                        target_a,
                        target_b,
                        make_pair_key(target_a, target_b),
                        target_winner,
                        rating_a_before,
                        rating_b_before,
                        float(update.rating_a),
                        float(update.rating_b),
                        float(update.k_a),
                        float(update.k_b),
                        float(update.expected_a),
                        float(update.expected_b),
                        created_at,
                    ),
                )
                target_comparison_id = int(cur.lastrowid)
                self.conn.execute(
                    """
                    INSERT INTO comparison_imports (
                        target_playlist_id, source_playlist_id,
                        source_comparison_id, target_comparison_id, imported_at
                    )
                    VALUES (?, ?, ?, ?, ?)
                    """,
                    (
                        playlist_id,
                        source_playlist_id,
                        source_comparison_id,
                        target_comparison_id,
                        timestamp,
                    ),
                )
                state_a[0] = float(update.rating_a)
                state_a[1] += 1
                state_b[0] = float(update.rating_b)
                state_b[1] += 1
                if target_winner is None:
                    pass
                elif target_winner == target_a:
                    state_a[2] += 1
                    state_b[3] += 1
                else:
                    state_b[2] += 1
                    state_a[3] += 1
                touched.add(target_a)
                touched.add(target_b)
            for track_key in touched:
                state = states[track_key]
                self.conn.execute(
                    """
                    UPDATE ratings
                    SET rating = ?, games = ?, wins = ?, losses = ?
                    WHERE playlist_id = ? AND track_key = ?
                    """,
                    (
                        state[0],
                        state[1],
                        state[2],
                        state[3],
                        playlist_id,
                        track_key,
                    ),
                )

        return ComparisonImportResult(
            imported=len(plan),
            already_imported=already_imported,
            skipped_unmatched=skipped_unmatched,
            skipped_self=skipped_self,
            source_playlists=len(source_playlists),
            imported_sources=len({entry[0] for entry in plan}),
            backup_path=backup_path,
        )

    # -- reset ratingow / kopie bazy ---------------------------------------

    @_synchronized
    def backup_database(self, backup_dir=None) -> Path:
        """Zapisuje spojna kopie bazy jako `spotify_sort_elo-<timestamp>.db`.

        Domyslnie katalog `backups/` obok pliku bazy (czyli `data/backups/`).
        Zwraca sciezke utworzonego pliku.
        """
        if backup_dir is None:
            if self.db_path == ":memory:":
                raise ValueError(
                    "Kopia bazy w pamięci wymaga podania katalogu docelowego."
                )
            backup_dir = Path(self.db_path).parent / "backups"
        backup_dir = Path(backup_dir)
        backup_dir.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        target = backup_dir / f"spotify_sort_elo-{stamp}.db"
        counter = 2
        while target.exists():
            target = backup_dir / f"spotify_sort_elo-{stamp}-{counter}.db"
            counter += 1
        dest = sqlite3.connect(str(target))
        try:
            self.conn.backup(dest)
        finally:
            dest.close()
        return target

    def _primary_rows_for_reset(self, playlist_id: str):
        rows = self.conn.execute(
            """
            SELECT track_key, track_id, uri, name, artists, image_url,
                   duration_ms, is_local, position
            FROM playlist_items
            WHERE playlist_id = ?
            ORDER BY position ASC, item_key ASC
            """,
            (playlist_id,),
        ).fetchall()
        primaries = {}
        for row in rows:
            primaries.setdefault(row["track_key"], row)
        return list(primaries.values())

    def _recording_mode(self, playlist_id: str) -> str:
        row = self.conn.execute(
            "SELECT rating_mode FROM playlists WHERE playlist_id = ?",
            (playlist_id,),
        ).fetchone()
        if row is not None and row["rating_mode"] == "presorted":
            return "presorted"
        return "default"

    @staticmethod
    def _start_order_setting_key(playlist_id: str) -> str:
        return f"{_START_ORDER_PREFIX}{playlist_id}"

    def _read_start_order(self, playlist_id: str) -> Optional[List[str]]:
        row = self.conn.execute(
            "SELECT value FROM settings WHERE key = ?",
            (self._start_order_setting_key(playlist_id),),
        ).fetchone()
        if row is None:
            return None
        try:
            raw = json.loads(row["value"])
        except (TypeError, ValueError):
            return None
        if not isinstance(raw, list):
            return None
        result: List[str] = []
        seen = set()
        for value in raw:
            key = str(value)
            if key and key not in seen:
                result.append(key)
                seen.add(key)
        return result

    def _write_start_order(self, playlist_id: str, keys: Sequence[str]) -> None:
        value = json.dumps(list(keys), ensure_ascii=False, separators=(",", ":"))
        self.conn.execute(
            """
            INSERT INTO settings (key, value) VALUES (?, ?)
            ON CONFLICT(key) DO UPDATE SET value = excluded.value
            """,
            (self._start_order_setting_key(playlist_id), value),
        )

    def _delete_start_order(self, playlist_id: str) -> None:
        self.conn.execute(
            "DELETE FROM settings WHERE key = ?",
            (self._start_order_setting_key(playlist_id),),
        )

    def _rebuild_ratings(
        self,
        playlist_id: str,
        rows,
        mode: str,
        initial_rating: float,
        now: str,
    ) -> None:
        ordered_keys = [row["track_key"] for row in rows]
        if mode == "presorted":
            seeds = position_ratings(ordered_keys, initial_rating)
        else:
            value = float(initial_rating)
            seeds = {key: value for key in ordered_keys}

        existing_marks = {
            row["track_key"]: int(row["marked_for_removal"])
            for row in self.conn.execute(
                "SELECT track_key, marked_for_removal FROM ratings WHERE playlist_id = ?",
                (playlist_id,),
            ).fetchall()
        }

        self.conn.execute(
            "DELETE FROM comparison_imports "
            "WHERE target_playlist_id = ? OR source_playlist_id = ?",
            (playlist_id, playlist_id),
        )
        self.conn.execute(
            "DELETE FROM comparisons WHERE playlist_id = ?", (playlist_id,)
        )
        self.conn.execute(
            "DELETE FROM ratings WHERE playlist_id = ?", (playlist_id,)
        )
        for row in rows:
            self.conn.execute(
                """
                INSERT INTO ratings (
                    track_key, track_id, uri, name, artists, image_url,
                    duration_ms, is_local, rating, games, wins, losses,
                    active, marked_for_removal, first_seen_at, last_seen_at, playlist_id
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 0, 0, 0, 1, ?, ?, ?, ?)
                """,
                (
                    row["track_key"],
                    row["track_id"],
                    row["uri"],
                    row["name"],
                    row["artists"],
                    row["image_url"],
                    int(row["duration_ms"]),
                    int(row["is_local"]),
                    float(seeds[row["track_key"]]),
                    existing_marks.get(row["track_key"], 0),
                    now,
                    now,
                    playlist_id,
                ),
            )

    @_synchronized
    def get_playlist_rating_mode(self, playlist_id: str) -> str:
        """Zwraca zapisany tryb startowy playlisty: 'default' albo 'presorted'."""
        return self._recording_mode(playlist_id)

    @_synchronized
    def get_ranking_start_positions(self, playlist_id: str) -> Dict[str, int]:
        """1-based pozycje startowe aktywnych primary (F15).

        Kolejnosc startowa jest zapisywana przy wejsciu w tryb presorted i przy
        resecie w tym trybie; pozniej jest tylko uzupelniana o nowe utwory.
        Zwracane pozycje sa numerowane wsrod aktualnie aktywnych primary, wiec
        usuniecie utworu nie przesuwa sztucznie pozostalych.
        """
        active_order = [
            row["track_key"] for row in self._primary_rows_for_reset(playlist_id)
        ]
        if not active_order:
            return {}
        stored_order = self._read_start_order(playlist_id)
        if stored_order is None:
            stored_order = active_order
            # Starsza baza bez migawki: pierwszy odczyt utrwala biezaca
            # kolejnosc, zeby publikacja nie zmienila cicho pozycji startowych.
            if self._recording_mode(playlist_id) == "presorted":
                with self.conn:
                    self._write_start_order(playlist_id, active_order)
        active_set = set(active_order)
        ordered_active: List[str] = []
        seen = set()
        for key in stored_order:
            if key in active_set and key not in seen:
                ordered_active.append(key)
                seen.add(key)
        for key in active_order:
            if key not in seen:
                ordered_active.append(key)
                seen.add(key)
        return {key: position for position, key in enumerate(ordered_active, start=1)}

    @_synchronized
    def initialize_playlist_ratings(
        self,
        playlist_id: str,
        presorted: bool,
        initial_rating: float = INITIAL_RATING,
    ) -> int:
        """Ustawia startowe ratingi swiezo wybranej playlisty (F9/F11).

        Dozwolone tylko, gdy playlista nie ma historii porownan. Zapisuje tryb
        startowy (`rating_mode`) i odtwarza ratingi primary z `playlist_items`:
        `presorted=True` -> seed z pozycji (F9), `False` -> `initial_rating`.
        """
        now = utc_now_iso()
        with self.conn:
            count_row = self.conn.execute(
                "SELECT COUNT(*) AS cnt FROM comparisons WHERE playlist_id = ?",
                (playlist_id,),
            ).fetchone()
            if int(count_row["cnt"]) > 0:
                raise ValueError(
                    "Playlista ma historie porownan - nie mozna nadpisac ratingow startowych."
                )
            rows = self._primary_rows_for_reset(playlist_id)
            mode = "presorted" if presorted else "default"
            cur = self.conn.execute(
                "UPDATE playlists SET rating_mode = ? WHERE playlist_id = ?",
                (mode, playlist_id),
            )
            if cur.rowcount != 1:
                raise KeyError(f"Brak playlisty w bazie: {playlist_id}")
            self._rebuild_ratings(
                playlist_id, rows, mode, float(initial_rating), now
            )
            keys = [row["track_key"] for row in rows]
            if mode == "presorted":
                self._write_start_order(playlist_id, keys)
            else:
                self._delete_start_order(playlist_id)
        return len(rows)

    @_synchronized
    def reset_ratings(
        self, playlist_id: str, initial_rating: float = INITIAL_RATING
    ) -> int:
        """Calkowity reset ratingow i historii porownan jednej playlisty.

        W jednej transakcji: czysci `comparisons` i `ratings` dla `playlist_id`,
        po czym odtwarza ratingi wylacznie dla aktualnie zapisanych primary
        (`playlist_items`) wg zapisanego trybu startowego: `presorted` -> seed
        z aktualnej kolejnosci (F9), `default` -> `initial_rating`.
        Nie rusza innych playlist, `playlist_items`, trybu ani innych ustawien
        (w trybie presorted odswieza tylko migawke kolejnosci startowej F15).
        Zwraca liczbe aktywnych utworow (primary) po resecie.
        """
        now = utc_now_iso()
        with self.conn:
            mode = self._recording_mode(playlist_id)
            rows = self._primary_rows_for_reset(playlist_id)
            self._rebuild_ratings(
                playlist_id, rows, mode, float(initial_rating), now
            )
            if mode == "presorted":
                self._write_start_order(
                    playlist_id, [row["track_key"] for row in rows]
                )
        return len(rows)

    @_synchronized
    def reset_removal_marks(self, playlist_id: str) -> int:
        """Czysci oznaczenia do usuniecia wylacznie dla wskazanej playlisty."""
        with self.conn:
            cur = self.conn.execute(
                """
                UPDATE ratings
                SET marked_for_removal = 0
                WHERE playlist_id = ? AND marked_for_removal = 1
                """,
                (playlist_id,),
            )
        return int(cur.rowcount)

    # -- settings ----------------------------------------------------------

    @_synchronized
    def get_setting(self, key: str, default: Optional[str] = None) -> Optional[str]:
        row = self.conn.execute("SELECT value FROM settings WHERE key = ?", (key,)).fetchone()
        return row["value"] if row is not None else default

    @_synchronized
    def set_setting(self, key: str, value: str) -> None:
        with self.conn:
            self.conn.execute(
                """
                INSERT INTO settings (key, value) VALUES (?, ?)
                ON CONFLICT(key) DO UPDATE SET value = excluded.value
                """,
                (key, str(value)),
            )

    @_synchronized
    def delete_setting(self, key: str) -> None:
        with self.conn:
            self.conn.execute("DELETE FROM settings WHERE key = ?", (key,))

    @_synchronized
    def get_last_device_id(self) -> Optional[str]:
        return self.get_setting("last_device_id")

    @_synchronized
    def set_last_device_id(self, device_id: str) -> None:
        self.set_setting("last_device_id", device_id)

    # -- wybor playlisty (F11) ---------------------------------------------

    @_synchronized
    def get_last_playlist_id(self) -> Optional[str]:
        value = self.get_setting("last_playlist_id")
        return value or None

    @_synchronized
    def set_last_playlist_id(self, playlist_id: str) -> None:
        self.set_setting("last_playlist_id", playlist_id)

    @_synchronized
    def get_auto_open_playlist_id(self) -> Optional[str]:
        value = self.get_setting("auto_open_playlist_id")
        return value or None

    @_synchronized
    def set_auto_open_playlist_id(self, playlist_id: Optional[str]) -> None:
        if playlist_id:
            self.set_setting("auto_open_playlist_id", playlist_id)
        else:
            self.delete_setting("auto_open_playlist_id")
