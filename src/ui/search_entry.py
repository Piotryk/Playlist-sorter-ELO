"""Shared search field behavior for the playlist chooser and ranking views.

The mixin owns the Tk entry widget, placeholder handling, no-results border,
word-deletion shortcuts, focus handling and cyclic match navigation. Each view
provides the matching function and hooks for highlighting/scrolling results.
"""

import tkinter as tk
from typing import List, Optional

from ui.shortcuts import (
    SEARCH_NEXT_DISPLAY,
    SEARCH_NEXT_SEQUENCE,
    SEARCH_PREVIOUS_DISPLAY,
    SEARCH_PREVIOUS_SEQUENCE,
)
from ui.text_layout import (
    normalize_search_text,
    search_word_left_boundary,
    search_word_right_boundary,
)
from ui.theme import ACCENT, CARD_BORDER, FONT_SMALL, LOSS, MUTED, TEXT
from ui.translations import tr


class SearchEntryMixin:
    """Reusable search field component mixed into Tk views."""

    SEARCH_PLACEHOLDER_KEY = ""
    SEARCH_MATCH_ATTR = "_search_match"

    # -- view hooks ---------------------------------------------------------

    def _search_find_matches(self, query: str) -> List[str]:
        """Return ordered match identifiers for the normalized query."""
        raise NotImplementedError

    def _search_on_highlight_changed(self) -> None:
        """Called when the highlighted match is cleared or changed."""
        raise NotImplementedError

    def _search_on_match_selected(self, match: str) -> None:
        """Called after a match becomes the active search result."""
        raise NotImplementedError

    def _search_blur_targets(self) -> List:
        """Fallback widgets that may receive focus when the search field blurs."""
        return []

    def _search_focus_root(self):
        """Return the Tk root used to query keyboard focus."""
        return None

    # -- setup / state ------------------------------------------------------

    def _init_search_state(self) -> None:
        """Initialize search state attributes on the owning view."""
        self._search_placeholder_active = False
        self._search_query: Optional[str] = None
        setattr(self, self.SEARCH_MATCH_ATTR, None)
        self._search_no_results = False

    def _search_placeholder_text(self) -> str:
        return tr(self.SEARCH_PLACEHOLDER_KEY, self.language)

    def _create_search_entry(self, parent, *, master=None):
        """Build and bind the shared search field; the view packs it."""
        self._search_placeholder_active = True
        self.search_var = tk.StringVar(
            master=master if master is not None else parent,
            value=self._search_placeholder_text(),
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
        return self.search_entry

    def _refresh_search_placeholder_language(self) -> None:
        """Update the visible placeholder after a language change."""
        if hasattr(self, "search_entry") and getattr(
            self, "_search_placeholder_active", False
        ):
            self.search_var.set(self._search_placeholder_text())

    # -- placeholder / focus -----------------------------------------------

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
            self.search_var.set(self._search_placeholder_text())
            self.search_entry.configure(fg=MUTED)
        except (AttributeError, tk.TclError):
            pass

    def _set_search_no_results(self, active: bool) -> None:
        """Toggle the red search field border when Enter finds no matches."""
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

    # -- text changes and navigation ---------------------------------------

    def _on_search_text_changed(self, *_args) -> None:
        if getattr(self, "_search_placeholder_active", False):
            return
        active_query = getattr(self, "_search_query", None)
        has_highlight = getattr(self, self.SEARCH_MATCH_ATTR, None) is not None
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
        setattr(self, self.SEARCH_MATCH_ATTR, None)
        self._set_search_no_results(False)
        if has_highlight:
            self._search_on_highlight_changed()

    def _on_search_enter(self, _event=None) -> str:
        return self._navigate_search(backward=False)

    def _on_search_shift_enter(self, _event=None) -> str:
        return self._navigate_search(backward=True)

    def _navigate_search(self, *, backward: bool) -> str:
        if getattr(self, "_search_placeholder_active", False):
            return "break"
        query = normalize_search_text(self.search_var.get())
        previous_query = getattr(self, "_search_query", None)
        previous_match = getattr(self, self.SEARCH_MATCH_ATTR, None)
        if not query:
            self._search_query = None
            setattr(self, self.SEARCH_MATCH_ATTR, None)
            self._set_search_no_results(False)
            if previous_match is not None:
                self._search_on_highlight_changed()
            return "break"

        matches = self._search_find_matches(query)
        if not matches:
            self._search_query = query
            setattr(self, self.SEARCH_MATCH_ATTR, None)
            self._set_search_no_results(True)
            if previous_match is not None:
                self._search_on_highlight_changed()
            return "break"

        if previous_query == query and previous_match in matches:
            step = -1 if backward else 1
            next_position = (matches.index(previous_match) + step) % len(matches)
        else:
            next_position = len(matches) - 1 if backward else 0
        chosen = matches[next_position]
        self._search_query = query
        setattr(self, self.SEARCH_MATCH_ATTR, chosen)
        self._set_search_no_results(False)
        self._search_on_highlight_changed()
        self._search_on_match_selected(chosen)
        return "break"

    # -- focus removal and root events --------------------------------------

    def _blur_search_entry(self, target=None) -> bool:
        """Remove focus from the search field (Esc or click outside)."""
        if getattr(self, "search_entry", None) is None:
            return False
        candidates = []
        if target is not None and not self._is_search_entry_widget(target):
            candidates.append(target)
        for widget in self._search_blur_targets():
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
        """Click outside the search field removes its focus; F20 closes tooltips."""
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

    # -- word deletion ------------------------------------------------------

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
        root = self._search_focus_root()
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
