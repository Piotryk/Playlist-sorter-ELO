"""Compact EN/PL selector shared by the main application views."""

import tkinter as tk
from tkinter import ttk

from ui.translations import SUPPORTED_LANGUAGES, normalize_language


class LanguageToggle(tk.Frame):
    """Compact EN/PL selector with an enabled/disabled state."""
    def __init__(self, parent, language: str, on_change):
        """Create the language toggle and bind it to the selected language."""
        super().__init__(parent, bg=parent.cget("bg"))
        self.language = normalize_language(language)
        self.on_change = on_change
        self.buttons = {}
        style = ttk.Style(self.winfo_toplevel())
        style.configure("Language.TButton", font=("Segoe UI", 8, "bold"), padding=(5, 2))
        style.configure(
            "LanguageActive.TButton",
            font=("Segoe UI", 8, "bold"),
            padding=(5, 2),
            foreground="#1DB954",
        )
        for code in SUPPORTED_LANGUAGES:
            button = ttk.Button(
                self,
                text=code.upper(),
                width=3,
                style="Language.TButton",
                command=lambda selected=code: self._select(selected),
            )
            button.pack(side="left", padx=(0, 2))
            self.buttons[code] = button
        self._refresh()

    def _select(self, language: str) -> None:
        language = normalize_language(language)
        if language != self.language:
            self.on_change(language)

    def set_language(self, language: str) -> None:
        """Update the highlighted language."""
        self.language = normalize_language(language)
        self._refresh()

    def set_enabled(self, enabled: bool) -> None:
        """Enable or disable the toggle."""
        state = "normal" if enabled else "disabled"
        for button in self.buttons.values():
            button.configure(state=state)

    def _refresh(self) -> None:
        for code, button in self.buttons.items():
            button.configure(
                style=(
                    "LanguageActive.TButton"
                    if code == self.language
                    else "Language.TButton"
                )
            )