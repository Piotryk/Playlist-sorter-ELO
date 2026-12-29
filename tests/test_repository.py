import tests  # noqa: F401
import unittest

from models import PlaylistItem


def make_item(
    position,
    track_key,
    track_id=None,
    name=None,
    uri=None,
    artists="Artysta",
    image_url=None,
    duration_ms=180000,
    is_local=False,
    is_duplicate=False,
    occurrence=1,
    alias_track_keys=(),
    primary_artist="",
):
    return PlaylistItem(
        item_key=f"{track_key}#{occurrence}",
        position=position,
        track_key=track_key,
        track_id=track_id,
        uri=uri if uri is not None else f"spotify:track:{track_id}" if track_id else None,
        name=name or f"Song {track_key}",
        artists=artists,
        image_url=image_url,
        duration_ms=duration_ms,
        is_local=is_local,
        is_duplicate=is_duplicate,
        alias_track_keys=alias_track_keys,
        primary_artist=primary_artist,
    )


class RepositoryTest(unittest.TestCase):
    def setUp(self):
        from repository import Repository

        self.repo = Repository(":memory:")
        self.addCleanup(self.repo.close)
        self.playlist = "PL1"

    def sync(self, items, name="Testy", snapshot="SNAP1", **kwargs):
        return self.repo.sync_playlist(
            self.playlist,
            name=name,
            items=items,
            snapshot_id=snapshot,
            **kwargs,
        )

    def test_sync_new_playlist_creates_ratings_and_items(self):
        items = [
            make_item(1, "T2", track_id="T2"),
            make_item(0, "T1", track_id="T1", name="Pierwszy"),
        ]
        result = self.sync(items, name="Testy eloooooo")
        self.assertEqual(set(result.new_keys), {"T1", "T2"})
        self.assertEqual(result.active_count, 2)
        self.assertEqual(result.duplicate_count, 0)
        self.assertEqual(result.total_items, 2)

        active = {t.track_key: t for t in self.repo.get_active_tracks(self.playlist)}
        self.assertEqual(set(active), {"T1", "T2"})
        self.assertEqual(active["T1"].name, "Pierwszy")
        self.assertEqual(active["T1"].rating, 1500.0)
        self.assertEqual(active["T1"].games, 0)
        self.assertTrue(active["T1"].active)

        stored_items = self.repo.get_playlist_items(self.playlist)
        self.assertEqual([it.position for it in stored_items], [0, 1])
        self.assertEqual([it.track_key for it in stored_items], ["T1", "T2"])

        meta = self.repo.get_playlist(self.playlist)
        self.assertEqual(meta["name"], "Testy eloooooo")
        self.assertEqual(meta["snapshot_id"], "SNAP1")
        self.assertIsNotNone(meta["last_synced_at"])

    def test_resync_preserves_ratings_and_detects_new_and_removed(self):
        from elo import EloConfig, update_ratings

        cfg = EloConfig()
        self.sync([make_item(0, "A", "A"), make_item(1, "B", "B")])

        for _ in range(2):
            left = self.repo.get_track_rating(self.playlist, "A")
            right = self.repo.get_track_rating(self.playlist, "B")
            update = update_ratings(left.rating, left.games, right.rating, right.games, True, cfg)
            self.repo.record_vote(self.playlist, "A", "B", "A", left.rating, right.rating, update)

        result = self.sync([make_item(0, "B", "B"), make_item(1, "C", "C")])
        self.assertEqual(result.new_keys, ("C",))
        self.assertEqual(result.removed_keys, ("A",))
        self.assertEqual(result.reactivated_keys, ())
        self.assertEqual(result.active_count, 2)

        active = {t.track_key: t for t in self.repo.get_active_tracks(self.playlist)}
        self.assertEqual(set(active), {"B", "C"})
        self.assertAlmostEqual(active["B"].rating, update.rating_b)
        self.assertLess(active["B"].rating, 1480.0)
        self.assertEqual(active["B"].games, 2)
        self.assertEqual(active["B"].losses, 2)
        self.assertEqual(active["C"].rating, 1500.0)
        self.assertEqual(active["C"].games, 0)

        inactive_a = self.repo.get_track_rating(self.playlist, "A")
        self.assertFalse(inactive_a.active)
        self.assertAlmostEqual(inactive_a.rating, update.rating_a)
        self.assertGreater(inactive_a.rating, 1520.0)
        self.assertEqual(inactive_a.games, 2)

        # Powrot A na playliste przywraca zapamietany rating.
        result2 = self.sync([make_item(0, "A", "A"), make_item(1, "B", "B")])
        self.assertEqual(result2.reactivated_keys, ("A",))
        self.assertEqual(result2.removed_keys, ("C",))
        active2 = {t.track_key: t for t in self.repo.get_active_tracks(self.playlist)}
        self.assertAlmostEqual(active2["A"].rating, update.rating_a)
        self.assertEqual(active2["A"].games, 2)
        self.assertEqual(active2["A"].wins, 2)

    def test_relinked_alias_merges_split_history_and_comparisons(self):
        import json

        from elo import EloConfig, update_ratings

        cfg = EloConfig()
        self.sync(
            [
                make_item(0, "ORIG", "ORIG", name="Shared Song"),
                make_item(1, "OPP", "OPP", name="Opponent"),
            ]
        )

        def vote(left_key, right_key, left_wins):
            left = self.repo.get_track_rating(self.playlist, left_key)
            right = self.repo.get_track_rating(self.playlist, right_key)
            winner = (
                None
                if left_wins is None
                else (left_key if left_wins else right_key)
            )
            update = update_ratings(
                left.rating, left.games, right.rating, right.games, left_wins, cfg
            )
            self.repo.record_vote(
                self.playlist,
                left_key,
                right_key,
                winner,
                left.rating,
                right.rating,
                update,
            )

        vote("ORIG", "OPP", True)
        vote("ORIG", "OPP", None)

        # Simulated sync after relinking: the same track under a replaced ID.
        self.sync(
            [
                make_item(0, "RELINK", "RELINK", name="Shared Song"),
                make_item(1, "OPP", "OPP", name="Opponent"),
            ]
        )
        opp_before = self.repo.get_track_rating(self.playlist, "OPP")
        vote("RELINK", "OPP", False)

        orig_before = self.repo.get_track_rating(self.playlist, "ORIG")
        expected = update_ratings(
            orig_before.rating,
            orig_before.games,
            opp_before.rating,
            0,
            False,
            cfg,
        )
        self.repo.set_setting(
            f"presorted_start_order:{self.playlist}",
            json.dumps(["RELINK", "OPP", "ORIG"]),
        )

        self.sync(
            [
                make_item(
                    0,
                    "ORIG",
                    "ORIG",
                    name="Shared Song",
                    alias_track_keys=("RELINK",),
                ),
                make_item(1, "OPP", "OPP", name="Opponent"),
            ]
        )

        merged = self.repo.get_track_rating(self.playlist, "ORIG")
        self.assertTrue(merged.active)
        self.assertEqual(merged.games, 3)
        self.assertEqual(
            (merged.wins, merged.losses),
            (orig_before.wins, orig_before.losses + 1),
        )
        self.assertAlmostEqual(merged.rating, expected.rating_a)
        self.assertIsNone(self.repo.get_track_rating(self.playlist, "RELINK"))
        self.assertIn("ORIG", {t.track_key for t in self.repo.get_active_tracks(self.playlist)})
        self.assertNotIn(
            "RELINK",
            {t.track_key for t in self.repo.get_active_tracks(self.playlist)},
        )
        self.assertEqual(
            json.loads(
                self.repo.get_setting(f"presorted_start_order:{self.playlist}")
            ),
            ["ORIG", "OPP"],
        )
        self.assertEqual(self.repo.get_comparison_count(self.playlist), 3)
        rows = self.repo.conn.execute(
            """
            SELECT track_a_key, track_b_key, winner_key, pair_key
            FROM comparisons WHERE playlist_id = ?
            """,
            (self.playlist,),
        ).fetchall()
        for row in rows:
            self.assertNotIn(
                "RELINK",
                (
                    row["track_a_key"],
                    row["track_b_key"],
                    row["winner_key"],
                    row["pair_key"],
                ),
            )
        self.assertEqual(
            self.repo.get_pair_counts(self.playlist, [("ORIG", "OPP")]),
            {("OPP", "ORIG"): 3},
        )

    def test_alias_rename_without_existing_canonical_keeps_history(self):
        from elo import EloConfig, update_ratings

        cfg = EloConfig()
        self.sync(
            [
                make_item(0, "RELINK", "RELINK", name="Shared Song"),
                make_item(1, "OPP", "OPP", name="Opponent"),
            ]
        )
        left = self.repo.get_track_rating(self.playlist, "RELINK")
        right = self.repo.get_track_rating(self.playlist, "OPP")
        update = update_ratings(
            left.rating, left.games, right.rating, right.games, True, cfg
        )
        self.repo.record_vote(
            self.playlist,
            "RELINK",
            "OPP",
            "RELINK",
            left.rating,
            right.rating,
            update,
        )
        before = self.repo.get_track_rating(self.playlist, "RELINK")

        self.sync(
            [
                make_item(
                    0,
                    "ORIG",
                    "ORIG",
                    name="Shared Song",
                    alias_track_keys=("RELINK",),
                ),
                make_item(1, "OPP", "OPP", name="Opponent"),
            ]
        )

        after = self.repo.get_track_rating(self.playlist, "ORIG")
        self.assertTrue(after.active)
        self.assertEqual(
            (after.rating, after.games, after.wins, after.losses),
            (before.rating, before.games, before.wins, before.losses),
        )
        self.assertIsNone(self.repo.get_track_rating(self.playlist, "RELINK"))
        row = self.repo.conn.execute(
            "SELECT track_a_key, track_b_key, winner_key FROM comparisons"
        ).fetchone()
        self.assertEqual(
            (row["track_a_key"], row["track_b_key"], row["winner_key"]),
            ("ORIG", "OPP", "ORIG"),
        )

    def test_alias_migration_is_isolated_per_playlist(self):
        from elo import EloConfig, update_ratings

        cfg = EloConfig()
        self.sync(
            [
                make_item(0, "RELINK", "RELINK", name="Shared Song"),
                make_item(1, "OPP", "OPP", name="Opponent"),
            ]
        )
        self.repo.sync_playlist(
            "PL2",
            "Inna",
            [
                make_item(0, "RELINK", "RELINK", name="Shared Song"),
                make_item(1, "OTHER", "OTHER", name="Other"),
            ],
        )
        left = self.repo.get_track_rating(self.playlist, "RELINK")
        right = self.repo.get_track_rating(self.playlist, "OPP")
        self.repo.record_vote(
            self.playlist,
            "RELINK",
            "OPP",
            "RELINK",
            left.rating,
            right.rating,
            update_ratings(
                left.rating, left.games, right.rating, right.games, True, cfg
            ),
        )
        left2 = self.repo.get_track_rating("PL2", "RELINK")
        right2 = self.repo.get_track_rating("PL2", "OTHER")
        self.repo.record_vote(
            "PL2",
            "RELINK",
            "OTHER",
            "OTHER",
            left2.rating,
            right2.rating,
            update_ratings(
                left2.rating, left2.games, right2.rating, right2.games, False, cfg
            ),
        )
        pl2_before = self.repo.get_track_rating("PL2", "RELINK")

        self.sync(
            [
                make_item(
                    0,
                    "ORIG",
                    "ORIG",
                    name="Shared Song",
                    alias_track_keys=("RELINK",),
                ),
                make_item(1, "OPP", "OPP", name="Opponent"),
            ]
        )

        self.assertIsNotNone(self.repo.get_track_rating(self.playlist, "ORIG"))
        self.assertIsNone(self.repo.get_track_rating(self.playlist, "RELINK"))
        pl2_after = self.repo.get_track_rating("PL2", "RELINK")
        self.assertIsNotNone(pl2_after)
        self.assertEqual(
            (
                pl2_after.rating,
                pl2_after.games,
                pl2_after.wins,
                pl2_after.losses,
            ),
            (
                pl2_before.rating,
                pl2_before.games,
                pl2_before.wins,
                pl2_before.losses,
            ),
        )
        self.assertIsNone(self.repo.get_track_rating("PL2", "ORIG"))
        rows = self.repo.conn.execute(
            """
            SELECT track_a_key, track_b_key, winner_key, pair_key
            FROM comparisons WHERE playlist_id = 'PL2'
            """
        ).fetchall()
        self.assertEqual(len(rows), 1)
        self.assertEqual(
            (
                rows[0]["track_a_key"],
                rows[0]["track_b_key"],
                rows[0]["winner_key"],
                rows[0]["pair_key"],
            ),
            ("RELINK", "OTHER", "OTHER", "OTHER\tRELINK"),
        )

    def test_alias_that_is_current_primary_is_not_merged(self):
        self.sync(
            [
                make_item(0, "ORIG", "ORIG", name="Shared Song"),
                make_item(1, "RELINK", "RELINK", name="Shared Song"),
            ]
        )
        self.sync(
            [
                make_item(
                    0,
                    "ORIG",
                    "ORIG",
                    name="Shared Song",
                    alias_track_keys=("RELINK",),
                ),
                make_item(1, "RELINK", "RELINK", name="Shared Song"),
            ]
        )

        active = {
            track.track_key
            for track in self.repo.get_active_tracks(self.playlist)
        }
        self.assertEqual(active, {"ORIG", "RELINK"})
        self.assertEqual(
            [item.track_key for item in self.repo.get_playlist_items(self.playlist)],
            ["ORIG", "RELINK"],
        )

    def test_duplicates_by_track_key_share_one_rating(self):
        items = [
            make_item(0, "T1", "T1", occurrence=1),
            make_item(1, "T1", "T1", occurrence=2, is_duplicate=True),
            make_item(2, "T2", "T2"),
        ]
        result = self.sync(items)
        self.assertEqual(result.active_count, 2)
        self.assertEqual(result.duplicate_count, 1)
        self.assertEqual(result.total_items, 3)

        active = self.repo.get_active_tracks(self.playlist)
        self.assertEqual(len(active), 2)
        self.assertEqual({t.track_key for t in active}, {"T1", "T2"})

        stored = self.repo.get_playlist_items(self.playlist)
        self.assertEqual([it.is_duplicate for it in stored], [False, True, False])
        self.assertEqual([it.item_key for it in stored], ["T1#1", "T1#2", "T2#1"])

    def test_remove_missing_deletes_ratings_comparisons_and_start_order(self):
        import json

        from elo import EloConfig, update_ratings

        cfg = EloConfig()

        def vote(playlist_id, left_key, right_key):
            left = self.repo.get_track_rating(playlist_id, left_key)
            right = self.repo.get_track_rating(playlist_id, right_key)
            update = update_ratings(
                left.rating, left.games, right.rating, right.games, True, cfg
            )
            self.repo.record_vote(
                playlist_id,
                left_key,
                right_key,
                left_key,
                left.rating,
                right.rating,
                update,
            )

        self.sync(
            [
                make_item(0, "A", "A"),
                make_item(1, "B", "B"),
                make_item(2, "C", "C"),
            ]
        )
        self.repo.sync_playlist(
            "PL2",
            "Inna",
            [make_item(0, "A", "A"), make_item(1, "D", "D")],
        )
        vote(self.playlist, "A", "B")
        vote(self.playlist, "B", "C")
        vote("PL2", "A", "D")
        self.repo.set_setting(
            f"presorted_start_order:{self.playlist}",
            json.dumps(["A", "B", "C", "STALE"]),
        )

        result = self.sync(
            [
                make_item(0, "B", "B"),
                make_item(1, "C", "C"),
                make_item(2, "NEW", "NEW"),
            ],
            remove_missing=True,
        )

        self.assertEqual(result.removed_keys, ("A",))
        self.assertEqual(result.new_keys, ("NEW",))
        self.assertIsNone(self.repo.get_track_rating(self.playlist, "A"))
        self.assertEqual(self.repo.get_comparison_count(self.playlist), 1)
        rows = self.repo.conn.execute(
            "SELECT track_a_key, track_b_key FROM comparisons "
            "WHERE playlist_id = ?",
            (self.playlist,),
        ).fetchall()
        self.assertEqual([tuple(row) for row in rows], [("B", "C")])
        self.assertEqual(
            json.loads(
                self.repo.get_setting(f"presorted_start_order:{self.playlist}")
            ),
            ["B", "C"],
        )
        self.assertEqual(
            [item.track_key for item in self.repo.get_playlist_items(self.playlist)],
            ["B", "C", "NEW"],
        )
        # The other playlist stays untouched.
        self.assertIsNotNone(self.repo.get_track_rating("PL2", "A"))
        self.assertEqual(self.repo.get_comparison_count("PL2"), 1)

    def test_remove_missing_also_deletes_previously_inactive_rows(self):
        from elo import EloConfig, update_ratings

        self.sync([make_item(0, "A", "A"), make_item(1, "B", "B")])
        left = self.repo.get_track_rating(self.playlist, "A")
        right = self.repo.get_track_rating(self.playlist, "B")
        update = update_ratings(
            left.rating, left.games, right.rating, right.games, True, EloConfig()
        )
        self.repo.record_vote(
            self.playlist, "A", "B", "A", left.rating, right.rating, update
        )
        self.sync([make_item(0, "B", "B")])
        self.assertFalse(self.repo.get_track_rating(self.playlist, "A").active)

        result = self.sync([make_item(0, "B", "B")], remove_missing=True)

        self.assertEqual(result.removed_keys, ())
        self.assertIsNone(self.repo.get_track_rating(self.playlist, "A"))
        self.assertEqual(self.repo.get_comparison_count(self.playlist), 0)

    def test_default_sync_keeps_missing_track_history_and_comparisons(self):
        from elo import EloConfig, update_ratings

        self.sync([make_item(0, "A", "A"), make_item(1, "B", "B")])
        left = self.repo.get_track_rating(self.playlist, "A")
        right = self.repo.get_track_rating(self.playlist, "B")
        update = update_ratings(
            left.rating, left.games, right.rating, right.games, True, EloConfig()
        )
        self.repo.record_vote(
            self.playlist, "A", "B", "A", left.rating, right.rating, update
        )

        self.sync([make_item(0, "B", "B")])

        removed = self.repo.get_track_rating(self.playlist, "A")
        self.assertIsNotNone(removed)
        self.assertFalse(removed.active)
        self.assertEqual(removed.games, 1)
        self.assertEqual(self.repo.get_comparison_count(self.playlist), 1)

    def test_record_vote_updates_both_ratings_and_comparison_row(self):
        from elo import EloConfig, update_ratings

        cfg = EloConfig()
        self.sync([
            make_item(0, "A", "A"),
            make_item(1, "B", "B"),
            make_item(2, "C", "C"),
        ])
        update = update_ratings(1500, 0, 1500, 0, True, cfg)
        comparison_id = self.repo.record_vote(
            self.playlist, "A", "B", "A", 1500, 1500, update, now="2026-01-01T00:00:00+00:00"
        )
        self.assertGreater(comparison_id, 0)

        a = self.repo.get_track_rating(self.playlist, "A")
        b = self.repo.get_track_rating(self.playlist, "B")
        c = self.repo.get_track_rating(self.playlist, "C")
        self.assertAlmostEqual(a.rating, 1520.0)
        self.assertEqual((a.games, a.wins, a.losses), (1, 1, 0))
        self.assertAlmostEqual(b.rating, 1480.0)
        self.assertEqual((b.games, b.wins, b.losses), (1, 0, 1))
        self.assertEqual((c.games, c.wins, c.losses), (0, 0, 0))

        row = self.repo.conn.execute("SELECT * FROM comparisons").fetchone()
        self.assertEqual(row["track_a_key"], "A")
        self.assertEqual(row["track_b_key"], "B")
        self.assertEqual(row["winner_key"], "A")
        self.assertEqual(row["rating_a_before"], 1500.0)
        self.assertEqual(row["rating_b_before"], 1500.0)
        self.assertAlmostEqual(row["rating_a_after"], 1520.0)
        self.assertAlmostEqual(row["rating_b_after"], 1480.0)
        self.assertEqual(row["k_a"], 40.0)
        self.assertEqual(row["k_b"], 40.0)
        self.assertEqual(row["expected_a"], 0.5)
        self.assertEqual(row["created_at"], "2026-01-01T00:00:00+00:00")
        self.assertEqual(self.repo.get_comparison_count(self.playlist), 1)

    def test_record_draw_updates_ratings_games_and_comparison_row(self):
        from elo import EloConfig, update_ratings

        self.sync([make_item(0, "A", "A"), make_item(1, "B", "B")])
        self.repo.conn.execute(
            "UPDATE ratings SET rating = 1600 WHERE playlist_id = ? AND track_key = 'A'",
            (self.playlist,),
        )
        self.repo.conn.execute(
            "UPDATE ratings SET rating = 1400 WHERE playlist_id = ? AND track_key = 'B'",
            (self.playlist,),
        )
        update = update_ratings(1600, 0, 1400, 0, None, EloConfig())

        comparison_id = self.repo.record_vote(
            self.playlist, "A", "B", None, 1600, 1400, update
        )

        a = self.repo.get_track_rating(self.playlist, "A")
        b = self.repo.get_track_rating(self.playlist, "B")
        self.assertLess(a.rating, 1600.0)
        self.assertGreater(b.rating, 1400.0)
        self.assertEqual((a.games, a.wins, a.losses), (1, 0, 0))
        self.assertEqual((b.games, b.wins, b.losses), (1, 0, 0))
        row = self.repo.conn.execute(
            "SELECT winner_key, rating_a_after, rating_b_after FROM comparisons WHERE id = ?",
            (comparison_id,),
        ).fetchone()
        self.assertIsNone(row["winner_key"])
        self.assertAlmostEqual(row["rating_a_after"], a.rating)
        self.assertAlmostEqual(row["rating_b_after"], b.rating)

    def test_vote_persists_removal_marks_for_both_compared_tracks(self):
        from elo import EloConfig, update_ratings

        self.sync([make_item(0, "A", "A"), make_item(1, "B", "B")])
        update = update_ratings(1500, 0, 1500, 0, None, EloConfig())

        self.repo.record_vote(
            self.playlist,
            "A",
            "B",
            None,
            1500,
            1500,
            update,
            removal_marks={"A": True, "B": False},
        )

        self.assertTrue(self.repo.get_track_rating(self.playlist, "A").marked_for_removal)
        self.assertFalse(self.repo.get_track_rating(self.playlist, "B").marked_for_removal)

        self.sync([make_item(0, "B", "B"), make_item(1, "A", "A")])
        self.assertTrue(self.repo.get_track_rating(self.playlist, "A").marked_for_removal)

    def test_reset_ratings_preserves_removal_marks(self):
        self.sync([make_item(0, "A", "A"), make_item(1, "B", "B")])
        with self.repo.conn:
            self.repo.conn.execute(
                "UPDATE ratings SET marked_for_removal = 1 "
                "WHERE playlist_id = ? AND track_key = 'A'",
                (self.playlist,),
            )

        self.repo.reset_ratings(self.playlist)

        self.assertTrue(self.repo.get_track_rating(self.playlist, "A").marked_for_removal)

    def test_reset_removal_marks_only_target_playlist_and_preserves_ratings(self):
        from elo import EloConfig, update_ratings

        self.sync([make_item(0, "A", "A"), make_item(1, "B", "B")])
        self.repo.sync_playlist("PL2", "Inna", [make_item(0, "C", "C")])
        update = update_ratings(1500, 0, 1500, 0, True, EloConfig())
        self.repo.record_vote(
            self.playlist, "A", "B", "A", 1500, 1500, update
        )
        with self.repo.conn:
            self.repo.conn.execute(
                "UPDATE ratings SET marked_for_removal = 1, rating = 1600, games = 3 "
                "WHERE playlist_id = ? AND track_key = 'A'",
                (self.playlist,),
            )
            self.repo.conn.execute(
                "UPDATE ratings SET marked_for_removal = 1 "
                "WHERE playlist_id = 'PL2' AND track_key = 'C'"
            )

        cleared_count = self.repo.reset_removal_marks(self.playlist)

        self.assertEqual(cleared_count, 1)
        a = self.repo.get_track_rating(self.playlist, "A")
        self.assertFalse(a.marked_for_removal)
        self.assertEqual((a.rating, a.games), (1600, 3))
        self.assertFalse(self.repo.get_track_rating(self.playlist, "B").marked_for_removal)
        self.assertTrue(self.repo.get_track_rating("PL2", "C").marked_for_removal)
        self.assertEqual(self.repo.get_comparison_count(self.playlist), 1)

    def test_existing_database_migrates_removal_mark_column(self):
        import sqlite3
        import tempfile
        from pathlib import Path

        from repository import Repository, SCHEMA_SQL

        legacy_schema = SCHEMA_SQL.replace(
            "    marked_for_removal INTEGER NOT NULL DEFAULT 0,\n", ""
        )
        temporary_root = Path(__file__).resolve().parents[1]
        with tempfile.TemporaryDirectory(dir=temporary_root) as directory:
            database_path = Path(directory) / "legacy.db"
            connection = sqlite3.connect(database_path)
            try:
                connection.executescript(legacy_schema)
                connection.execute(
                    "INSERT INTO playlists (playlist_id, name) VALUES (?, ?)",
                    (self.playlist, "Legacy"),
                )
                connection.execute(
                    "INSERT INTO ratings "
                    "(playlist_id, track_key, rating, first_seen_at, last_seen_at) "
                    "VALUES (?, ?, ?, ?, ?)",
                    (self.playlist, "A", 1510.0, "first", "last"),
                )
                connection.commit()
            finally:
                connection.close()

            migrated = Repository(database_path)
            try:
                rating = migrated.get_track_rating(self.playlist, "A")
                self.assertEqual(rating.rating, 1510.0)
                self.assertFalse(rating.marked_for_removal)
            finally:
                migrated.close()

    def test_primary_artist_is_synced_to_ratings_items_and_reset(self):
        item = make_item(
            0,
            "A",
            "A",
            artists="Tyler, The Creator",
            primary_artist="Tyler, The Creator",
            name="See You Again",
        )
        self.sync([item])

        rating = self.repo.get_track_rating(self.playlist, "A")
        self.assertEqual(rating.artists, "Tyler, The Creator")
        self.assertEqual(rating.primary_artist, "Tyler, The Creator")
        stored = self.repo.get_playlist_items(self.playlist)[0]
        self.assertEqual(stored.primary_artist, "Tyler, The Creator")

        resynced = make_item(
            0,
            "A",
            "A",
            artists="Earth, Wind & Fire, The Emotions",
            primary_artist="Earth, Wind & Fire",
            name="Boogie Wonderland",
        )
        self.sync([resynced])
        rating = self.repo.get_track_rating(self.playlist, "A")
        self.assertEqual(rating.primary_artist, "Earth, Wind & Fire")
        stored = self.repo.get_playlist_items(self.playlist)[0]
        self.assertEqual(stored.primary_artist, "Earth, Wind & Fire")

        self.repo.reset_ratings(self.playlist, 1500.0)
        rating = self.repo.get_track_rating(self.playlist, "A")
        self.assertEqual(rating.primary_artist, "Earth, Wind & Fire")

    def test_existing_database_migrates_primary_artist_columns(self):
        import sqlite3
        import tempfile
        from pathlib import Path

        from repository import Repository, SCHEMA_SQL

        legacy_schema = SCHEMA_SQL.replace(
            "    primary_artist TEXT NOT NULL DEFAULT '',\n", ""
        )
        self.assertNotIn("primary_artist", legacy_schema)
        temporary_root = Path(__file__).resolve().parents[1]
        with tempfile.TemporaryDirectory(dir=temporary_root) as directory:
            database_path = Path(directory) / "legacy_primary.db"
            connection = sqlite3.connect(database_path)
            try:
                connection.executescript(legacy_schema)
                connection.execute(
                    "INSERT INTO playlists (playlist_id, name) VALUES (?, ?)",
                    (self.playlist, "Legacy"),
                )
                connection.execute(
                    "INSERT INTO ratings "
                    "(playlist_id, track_key, rating, first_seen_at, last_seen_at) "
                    "VALUES (?, ?, ?, ?, ?)",
                    (self.playlist, "A", 1510.0, "first", "last"),
                )
                connection.execute(
                    "INSERT INTO playlist_items "
                    "(playlist_id, item_key, position, track_key, name, artists) "
                    "VALUES (?, ?, ?, ?, ?, ?)",
                    (self.playlist, "A#1", 0, "A", "Song", "Artysta"),
                )
                connection.commit()
            finally:
                connection.close()

            migrated = Repository(database_path)
            try:
                rating = migrated.get_track_rating(self.playlist, "A")
                self.assertEqual(rating.rating, 1510.0)
                self.assertEqual(rating.primary_artist, "")
                stored = migrated.get_playlist_items(self.playlist)[0]
                self.assertEqual(stored.primary_artist, "")
                rating_columns = {
                    row["name"]
                    for row in migrated.conn.execute(
                        "PRAGMA table_info(ratings)"
                    )
                }
                item_columns = {
                    row["name"]
                    for row in migrated.conn.execute(
                        "PRAGMA table_info(playlist_items)"
                    )
                }
                self.assertIn("primary_artist", rating_columns)
                self.assertIn("primary_artist", item_columns)
            finally:
                migrated.close()

    def test_record_vote_validates_inputs(self):
        from elo import EloConfig, update_ratings

        cfg = EloConfig()
        self.sync([make_item(0, "A", "A"), make_item(1, "B", "B")])
        update = update_ratings(1500, 0, 1500, 0, True, cfg)
        with self.assertRaises(ValueError):
            self.repo.record_vote(self.playlist, "A", "A", "A", 1500, 1500, update)
        with self.assertRaises(ValueError):
            self.repo.record_vote(self.playlist, "A", "B", "C", 1500, 1500, update)
        with self.assertRaises(KeyError):
            self.repo.record_vote(self.playlist, "A", "MISSING", "A", 1500, 1500, update)
        # A failed transaction changes no ratings.
        a = self.repo.get_track_rating(self.playlist, "A")
        b = self.repo.get_track_rating(self.playlist, "B")
        self.assertEqual(a.rating, 1500.0)
        self.assertEqual(b.rating, 1500.0)
        self.assertEqual(self.repo.get_comparison_count(self.playlist), 0)

    def test_pair_counts_are_normalized_and_chunked(self):
        from elo import EloConfig, update_ratings

        cfg = EloConfig()
        self.sync([make_item(0, "A", "A"), make_item(1, "B", "B")])
        update = update_ratings(1500, 0, 1500, 0, False, cfg)
        self.repo.record_vote(self.playlist, "A", "B", "B", 1500, 1500, update)

        pairs = [("B", "A"), ("A", "C")]
        self.assertEqual(self.repo.get_pair_counts(self.playlist, pairs), {("A", "B"): 1})

        many_pairs = [("A", "B")] + [(f"X{i}", f"Y{i}") for i in range(450)]
        counts = self.repo.get_pair_counts(self.playlist, many_pairs)
        self.assertEqual(counts, {("A", "B"): 1})

    def test_positional_initial_ratings_odd_and_even(self):
        self.sync([make_item(i, key, key) for i, key in enumerate(["A", "B", "C", "D", "E"])])
        count = self.repo.initialize_playlist_ratings(self.playlist, presorted=True)
        self.assertEqual(count, 5)
        ratings = {
            t.track_key: t.rating for t in self.repo.get_active_tracks(self.playlist)
        }
        self.assertEqual(
            ratings,
            {"A": 1502.0, "B": 1501.0, "C": 1500.0, "D": 1499.0, "E": 1498.0},
        )
        self.assertEqual(self.repo.get_playlist_rating_mode(self.playlist), "presorted")

    def test_positional_initial_ratings_even_with_duplicates_and_local(self):
        local = make_item(
            5,
            "local:spotify:local:A:B:C:90",
            track_id=None,
            uri="spotify:local:A:B:C:90",
            name="Local",
            is_local=True,
        )
        self.sync(
            [
                make_item(0, "A", "A"),
                make_item(1, "A", "A", occurrence=2, is_duplicate=True),
                make_item(2, "B", "B"),
                make_item(3, "C", "C"),
                local,
            ]
        )
        count = self.repo.initialize_playlist_ratings(
            self.playlist, presorted=True, initial_rating=1500.0
        )
        self.assertEqual(count, 4)
        ratings = {
            t.track_key: t.rating for t in self.repo.get_active_tracks(self.playlist)
        }
        self.assertEqual(
            ratings,
            {"A": 1502.0, "B": 1501.0, "C": 1500.0, local.track_key: 1499.0},
        )

    def test_initialize_default_sets_flat_rating_and_mode(self):
        self.sync([make_item(0, "A", "A"), make_item(1, "B", "B"), make_item(2, "C", "C")])
        self.repo.initialize_playlist_ratings(self.playlist, presorted=True)
        count = self.repo.initialize_playlist_ratings(
            self.playlist, presorted=False, initial_rating=1400.0
        )
        self.assertEqual(count, 3)
        ratings = {
            t.track_key: t.rating for t in self.repo.get_active_tracks(self.playlist)
        }
        self.assertEqual(ratings, {"A": 1400.0, "B": 1400.0, "C": 1400.0})
        self.assertEqual(self.repo.get_playlist_rating_mode(self.playlist), "default")

    def test_initialize_refuses_when_playlist_has_history(self):
        from elo import EloConfig, update_ratings

        self.sync([make_item(0, "A", "A"), make_item(1, "B", "B")])
        cfg = EloConfig()
        left = self.repo.get_track_rating(self.playlist, "A")
        right = self.repo.get_track_rating(self.playlist, "B")
        update = update_ratings(left.rating, left.games, right.rating, right.games, True, cfg)
        self.repo.record_vote(self.playlist, "A", "B", "A", left.rating, right.rating, update)
        before = {
            t.track_key: (t.rating, t.games, t.wins, t.losses)
            for t in self.repo.get_active_tracks(self.playlist)
        }
        with self.assertRaises(ValueError):
            self.repo.initialize_playlist_ratings(self.playlist, presorted=True)
        after = {
            t.track_key: (t.rating, t.games, t.wins, t.losses)
            for t in self.repo.get_active_tracks(self.playlist)
        }
        self.assertEqual(after, before)
        self.assertEqual(self.repo.get_playlist_rating_mode(self.playlist), "default")

    def test_resync_preserves_seeded_ratings_and_mode_new_track_gets_base(self):
        self.sync([make_item(i, key, key) for i, key in enumerate(["A", "B", "C", "D"])])
        self.repo.initialize_playlist_ratings(self.playlist, presorted=True)
        self.sync([make_item(i, key, key) for i, key in enumerate(["C", "A", "D", "B", "NEW"])])
        ratings = {
            t.track_key: t.rating for t in self.repo.get_active_tracks(self.playlist)
        }
        self.assertEqual(
            ratings,
            {
                "A": 1502.0,
                "B": 1501.0,
                "C": 1500.0,
                "D": 1499.0,
                "NEW": 1500.0,
            },
        )
        self.assertEqual(self.repo.get_playlist_rating_mode(self.playlist), "presorted")

    def test_reset_reapplies_presorted_seed_to_current_order(self):
        self.sync([make_item(i, key, key) for i, key in enumerate(["A", "B", "C", "D"])])
        self.repo.initialize_playlist_ratings(self.playlist, presorted=True)
        self.sync([make_item(i, key, key) for i, key in enumerate(["C", "A", "D"])])
        count = self.repo.reset_ratings(self.playlist, initial_rating=1500.0)
        self.assertEqual(count, 3)
        ratings = {
            t.track_key: t.rating for t in self.repo.get_active_tracks(self.playlist)
        }
        # Kolejnosc wg pozycji: C, A, D -> N=3 -> +1, 0, -1.
        self.assertEqual(ratings, {"C": 1501.0, "A": 1500.0, "D": 1499.0})
        self.assertEqual(self.repo.get_playlist_rating_mode(self.playlist), "presorted")

    def test_settings_and_last_device_id(self):
        self.assertIsNone(self.repo.get_last_device_id())
        self.assertEqual(self.repo.get_setting("missing", "fallback"), "fallback")
        self.repo.set_last_device_id("device-123")
        self.assertEqual(self.repo.get_last_device_id(), "device-123")
        self.repo.set_last_device_id("device-456")
        self.assertEqual(self.repo.get_last_device_id(), "device-456")

    def test_last_and_auto_open_playlist_settings(self):
        self.assertIsNone(self.repo.get_last_playlist_id())
        self.assertIsNone(self.repo.get_auto_open_playlist_id())
        self.repo.set_last_playlist_id("PL1")
        self.repo.set_auto_open_playlist_id("PL1")
        self.assertEqual(self.repo.get_last_playlist_id(), "PL1")
        self.assertEqual(self.repo.get_auto_open_playlist_id(), "PL1")
        self.repo.set_auto_open_playlist_id("PL2")
        self.assertEqual(self.repo.get_auto_open_playlist_id(), "PL2")
        self.repo.set_auto_open_playlist_id(None)
        self.assertIsNone(self.repo.get_auto_open_playlist_id())
        self.assertEqual(self.repo.get_last_playlist_id(), "PL1")

    def test_local_track_is_stored(self):
        local = make_item(
            0,
            "local:spotify:local:Artist:Album:Title:180",
            track_id=None,
            uri="spotify:local:Artist:Album:Title:180",
            name="Local Title",
            artists="Local Artist",
            image_url=None,
            is_local=True,
        )
        self.sync([local])
        active = self.repo.get_active_tracks(self.playlist)
        self.assertEqual(len(active), 1)
        self.assertTrue(active[0].is_local)
        self.assertIsNone(active[0].image_url)
        self.assertEqual(active[0].uri, local.uri)

    def test_settings_accessible_from_another_thread(self):
        import threading

        errors = []

        def worker():
            try:
                self.repo.set_last_device_id("thread-device")
                self.assertEqual(self.repo.get_last_device_id(), "thread-device")
            except Exception as exc:  # pragma: no cover - komunikat w asercji
                errors.append(exc)

        thread = threading.Thread(target=worker)
        thread.start()
        thread.join(5)
        self.assertEqual(errors, [])
        self.assertEqual(self.repo.get_last_device_id(), "thread-device")


if __name__ == "__main__":
    unittest.main()
