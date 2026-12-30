import tests  # noqa: F401
import unittest
from types import SimpleNamespace

from ui.sort_view import (
    format_ranking_copy_row,
    format_ranking_label,
    format_ranking_stats,
    format_sync_changes,
    selected_ranking_text,
)


class CopyableUiTests(unittest.TestCase):
    def test_ranking_row_copy_matches_visible_track_elo_and_record(self):
        track = SimpleNamespace(
            track_key="A",
            name="Song",
            artists="Artist, Guest",
            rating=1530.5,
            games=1,
            wins=1,
            losses=0,
        )
        stats_text = format_ranking_stats(track)

        for language in ("en", "pl"):
            with self.subTest(language=language):
                label = format_ranking_label(track, language)
                self.assertEqual(
                    format_ranking_copy_row(label, "1531", stats_text),
                    "Artist - Song\t1531 (1 - 1|0|0)",
                )
        self.assertEqual(
            format_ranking_copy_row("Artist - So…", "1531", stats_text),
            "Artist - So…\t1531 (1 - 1|0|0)",
        )

    def test_canvas_selection_copies_partial_and_multiple_rows(self):
        rows = [
            {"text": "Artist A - Song A\t1500 (1 - 1|0|0)"},
            {"text": "Artist B - Song B\t1499 (2 - 0|2|0)"},
        ]
        self.assertEqual(
            selected_ranking_text(rows, (0, 11), (0, 17)), "Song A"
        )
        self.assertEqual(
            selected_ranking_text(rows, (0, 0), (1, len(rows[1]["text"]))),
            "Artist A - Song A\t1500 (1 - 1|0|0)\n"
            "Artist B - Song B\t1499 (2 - 0|2|0)",
        )
        self.assertEqual(
            selected_ranking_text(rows, (1, len(rows[1]["text"])), (0, 0)),
            "Artist A - Song A\t1500 (1 - 1|0|0)\n"
            "Artist B - Song B\t1499 (2 - 0|2|0)",
        )

    def test_sync_change_details_are_localized(self):
        changes = SimpleNamespace(
            new_keys=("a",), removed_keys=("b", "c"), reactivated_keys=()
        )
        self.assertEqual(
            format_sync_changes(changes, "en"), "new tracks: 1, removed: 2"
        )
        self.assertEqual(
            format_sync_changes(changes, "pl"), "nowe utwory: 1, usunięte: 2"
        )


if __name__ == "__main__":
    unittest.main()