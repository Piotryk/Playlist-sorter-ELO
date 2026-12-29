import tests  # noqa: F401
import unittest

from repository import Repository
from ui.translations import (
    DEFAULT_LANGUAGE,
    SUPPORTED_LANGUAGES,
    fetch_error_text,
    get_saved_language,
    matchmaking_label,
    normalize_language,
    playback_error_text,
    publish_error_text,
    translation_keys,
    tr,
    validate_catalogs,
)


class TranslationCatalogTests(unittest.TestCase):
    def test_catalog_has_both_languages_for_every_entry(self):
        validate_catalogs()
        self.assertIn("en", SUPPORTED_LANGUAGES)
        self.assertIn("pl", SUPPORTED_LANGUAGES)
        self.assertGreater(len(translation_keys()), 100)

    def test_english_is_default_and_unknown_language_falls_back_to_english(self):
        self.assertEqual(DEFAULT_LANGUAGE, "en")
        self.assertEqual(normalize_language("fr"), "en")
        self.assertEqual(tr("chooser.heading", "fr"), "Your playlists")

    def test_templates_keep_dynamic_values(self):
        self.assertEqual(
            tr("loading.track_progress", "en", loaded=3, total=9),
            "Loaded 3 of 9 tracks",
        )
        self.assertIn("3 z 9", tr("loading.track_progress", "pl", loaded=3, total=9))
        self.assertIn(
            "Shift+←", tr("sort.tip_play_start", "en", shortcut="Shift+←")
        )
        self.assertIn(
            "Ctrl+→", tr("sort.tip_play_minute", "pl", shortcut="Ctrl+→")
        )
        self.assertEqual(tr("sort.play_quarter", "en"), "▶  From ¼")
        self.assertEqual(tr("sort.play_quarter", "pl"), "▶  Od ¼")
        self.assertIn(
            "Alt+→",
            tr("sort.tip_play_quarter", "pl", percent=27, shortcut="Alt+→"),
        )
        self.assertIn(
            "27%",
            tr("sort.tip_play_quarter", "en", percent=27, shortcut="Alt+←"),
        )

    def test_button_labels_do_not_embed_shortcuts(self):
        keys = (
            "sort.vote",
            "sort.draw",
            "sort.pause",
            "sort.play_start",
            "sort.play_quarter",
            "sort.play_minute",
        )
        for language in SUPPORTED_LANGUAGES:
            for key in keys:
                with self.subTest(language=language, key=key):
                    text = tr(key, language)
                    for token in ("←", "→", "↓", "↑", "Shift", "Ctrl", "Alt"):
                        self.assertNotIn(token, text)

    def test_search_tooltip_lists_only_enter_and_shift_enter(self):
        for language in SUPPORTED_LANGUAGES:
            with self.subTest(language=language):
                text = tr(
                    "search.tooltip",
                    language,
                    next="Enter",
                    previous="Shift+Enter",
                )
                self.assertIn("Enter", text)
                self.assertIn("Shift+Enter", text)
                for omitted in ("Esc", "Ctrl", "Backspace", "Delete"):
                    self.assertNotIn(omitted, text)

    def test_app_titles_use_new_name_without_spotify(self):
        for language in SUPPORTED_LANGUAGES:
            with self.subTest(language=language):
                for key in ("app.chooser_title", "app.sort_title"):
                    self.assertEqual(tr(key, language), "Playlist ELO sorter")
                startup = tr("status.startup_title", language)
                self.assertIn("Playlist ELO sorter", startup)
                self.assertNotIn("Spotify Sorter", startup)

    def test_help_texts_exist_in_both_languages(self):
        keys = (
            "chooser.presorted_help",
            "chooser.group_duplicates_help",
            "chooser.remove_missing_help",
            "sort.auto_open_help",
            "sort.auto_pause_help",
            "sort.matchmaking_help",
            "sort.removal_help",
        )
        for language in SUPPORTED_LANGUAGES:
            for key in keys:
                with self.subTest(language=language, key=key):
                    self.assertTrue(tr(key, language).strip())

    def test_language_setting_defaults_validates_and_persists(self):
        repo = Repository(":memory:")
        self.addCleanup(repo.close)

        self.assertEqual(get_saved_language(repo), "en")
        repo.set_setting("ui_language", "pl")
        self.assertEqual(get_saved_language(repo), "pl")
        repo.set_setting("ui_language", "unsupported")
        self.assertEqual(get_saved_language(repo), "en")

    def test_matchmaking_labels_follow_selected_language(self):
        self.assertEqual(matchmaking_label("mini_tournament", "en"), "Mini-tournament (default)")
        self.assertEqual(matchmaking_label("mini_tournament", "pl"), "Mini-turniej (domyślny)")

    def test_api_errors_are_localized_and_retain_diagnostic_details(self):
        self.assertIn("HTTP 503", fetch_error_text(503, "", "en"))
        self.assertIn("HTTP 503", fetch_error_text(503, "", "pl"))
        self.assertIn("Autoryzacja", fetch_error_text(401, "", "pl"))
        self.assertIn("authorization", fetch_error_text(401, "", "en").lower())
        self.assertIn("PL", playback_error_text("unavailable", "kraj: PL", "en"))
        self.assertIn(
            "PL",
            playback_error_text("unavailable", "market=PL;reason=market", "en"),
        )
        self.assertIn("Szczegóły techniczne", playback_error_text("unknown", "API detail", "pl"))
        self.assertIn("Technical details", playback_error_text("unknown", "API detail", "en"))

    def test_publish_errors_are_localized_in_both_languages(self):
        codes = (
            "empty",
            "auth",
            "scope",
            "forbidden",
            "not_found",
            "snapshot",
            "rate_limit",
        )
        for language in SUPPORTED_LANGUAGES:
            for code in codes:
                with self.subTest(language=language, code=code):
                    text = publish_error_text(code, "", language)
                    self.assertTrue(text.strip())
                    self.assertNotIn("publish.error.", text)
        self.assertIn("SCOPE_MASTER", publish_error_text("scope", "", "en"))
        self.assertIn("SCOPE_MASTER", publish_error_text("scope", "", "pl"))
        self.assertIn("playlist-modify-public", publish_error_text("scope", "", "en"))
        self.assertIn("API error", publish_error_text("unknown", "API error", "en"))
        self.assertIn("API error", publish_error_text("unknown", "API error", "pl"))
        self.assertIn("unknown error", publish_error_text("unknown", "", "en"))
        self.assertIn("nieznany błąd", publish_error_text("unknown", "", "pl"))

    def test_english_publish_errors_do_not_contain_polish_phrases(self):
        polish_fragments = (
            "Brak uprawnień",
            "odmówiło",
            "Nie znaleziono",
            "spróbuj ponownie",
            "nieznany błąd",
            "jest pusta",
        )
        for code in (
            "empty",
            "auth",
            "scope",
            "forbidden",
            "not_found",
            "snapshot",
            "rate_limit",
            "unknown",
        ):
            with self.subTest(code=code):
                text = publish_error_text(code, "", "en")
                for fragment in polish_fragments:
                    self.assertNotIn(fragment, text)


if __name__ == "__main__":
    unittest.main()