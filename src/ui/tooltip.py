"""Shared hover tooltips, pinned help bubbles and tooltip toggle (F20)."""

import tkinter as tk
from typing import Callable, Dict, Optional

from ui.translations import tr

TOOLTIPS_SETTING_KEY = "tooltips_enabled"
HOVER_DELAY_MS = 350

BUBBLE_BG = "#282828"
BUBBLE_BORDER = "#3a3a3a"
BUBBLE_TEXT = "#f5f5f5"
BUBBLE_FONT = ("Segoe UI", 9)
BUBBLE_WRAP_LENGTH = 340

HELP_BG = "#121212"
HELP_BORDER = "#3a3a3a"
HELP_NORMAL_FG = "#a7a7a7"
HELP_ACTIVE_FG = "#1DB954"

TOOLTIP_TOGGLE_BG = "#121212"
TOOLTIP_TOGGLE_FG = "#a7a7a7"
TOOLTIP_TOGGLE_ACTIVE_FG = "#f5f5f5"
TOOLTIP_TOGGLE_SELECT_COLOR = "#2b2b2b"


def get_saved_tooltips_enabled(repository) -> bool:
    """Return the saved tooltip preference (enabled by default)."""
    value = repository.get_setting(TOOLTIPS_SETTING_KEY, "1")
    if isinstance(value, bool):
        return value
    return str(value).strip().lower() not in ("0", "false", "off", "no")


def save_tooltips_enabled(repository, enabled: bool) -> None:
    """Persist the tooltip preference as '1' or '0'."""
    repository.set_setting(TOOLTIPS_SETTING_KEY, "1" if enabled else "0")


def widget_is_active(widget) -> bool:
    """True unless the Tk/ttk widget is currently disabled."""
    instate = getattr(widget, "instate", None)
    if callable(instate):
        try:
            return not bool(instate(["disabled"]))
        except Exception:
            pass
    try:
        state = widget.cget("state")
    except Exception:
        return True
    if isinstance(state, (tuple, list, set, frozenset)):
        return "disabled" not in state
    return str(state) != "disabled"


class _HoverEntry:
    def __init__(self, provider, can_show=None, is_active=None):
        self.provider = provider
        self.can_show = can_show
        self.is_active = is_active


class TooltipBubble:
    """One reusable borderless Toplevel showing tooltip or help text."""

    def __init__(self, root, wrap_length: int = BUBBLE_WRAP_LENGTH):
        """Store the root window and wrap length; the Toplevel is created lazily."""
        self.root = root
        self.wrap_length = int(wrap_length)
        self._window = None
        self._label = None
        self._anchor = None
        self.on_click: Optional[Callable[[], None]] = None

    def _ensure_window(self):
        if self._window is None:
            window = tk.Toplevel(self.root)
            window.withdraw()
            window.overrideredirect(True)
            try:
                window.attributes("-topmost", True)
            except tk.TclError:
                pass
            frame = tk.Frame(
                window,
                bg=BUBBLE_BG,
                highlightbackground=BUBBLE_BORDER,
                highlightthickness=1,
                padx=10,
                pady=6,
            )
            frame.pack(fill="both", expand=True)
            label = tk.Label(
                frame,
                text="",
                font=BUBBLE_FONT,
                fg=BUBBLE_TEXT,
                bg=BUBBLE_BG,
                justify="left",
                anchor="w",
                wraplength=self.wrap_length,
            )
            label.pack()
            label.bind("<Button-1>", self._on_window_click)
            window.bind("<Button-1>", self._on_window_click)
            self._window = window
            self._label = label
        return self._window, self._label

    def _on_window_click(self, _event=None):
        if self.on_click is not None:
            self.on_click()
        return "break"

    def show(self, text: str, anchor=None) -> None:
        """Show the bubble with text anchored to a widget."""
        window, label = self._ensure_window()
        self._anchor = anchor
        label.configure(text=text)
        window.deiconify()
        try:
            window.lift()
        except tk.TclError:
            pass
        try:
            window.update_idletasks()
        except tk.TclError:
            pass
        self._position()
        try:
            window.update_idletasks()
        except tk.TclError:
            pass

    def update_text(self, text: str) -> None:
        """Update the visible bubble text and reposition it if needed."""
        if self._window is None or self._label is None:
            return
        try:
            self._label.configure(text=text)
            self._window.update_idletasks()
            self._position()
        except tk.TclError:
            pass

    def hide(self) -> None:
        """Withdraw the bubble without destroying it."""
        if self._window is not None:
            try:
                self._window.withdraw()
            except tk.TclError:
                pass

    def destroy(self) -> None:
        """Destroy the bubble window and release its references."""
        if self._window is not None:
            try:
                self._window.destroy()
            except tk.TclError:
                pass
        self._window = None
        self._label = None
        self._anchor = None

    def _position(self) -> None:
        anchor = self._anchor
        window = self._window
        if anchor is None or window is None:
            return
        try:
            screen_w = int(anchor.winfo_screenwidth())
            screen_h = int(anchor.winfo_screenheight())
            ax = int(anchor.winfo_rootx())
            ay = int(anchor.winfo_rooty())
            aw = max(1, int(anchor.winfo_width()))
            ah = max(1, int(anchor.winfo_height()))
            bw = max(1, int(window.winfo_reqwidth()))
            bh = max(1, int(window.winfo_reqheight()))
        except (AttributeError, TypeError, ValueError, tk.TclError):
            return
        gap = 6
        x = ax + (aw - bw) // 2
        y = ay + ah + gap
        if y + bh > screen_h - 4:
            y = ay - bh - gap
        x = max(4, min(x, screen_w - bw - 4))
        y = max(4, min(y, screen_h - bh - 4))
        try:
            window.geometry(f"+{x}+{y}")
        except tk.TclError:
            pass


class TooltipManager:
    """Hover tooltips on active controls and one pinned help bubble at a time."""

    def __init__(
        self,
        root=None,
        *,
        enabled: bool = True,
        hover_delay_ms: int = HOVER_DELAY_MS,
        bubble=None,
    ):
        """Initialize tooltip state, registrations and an optional bubble."""
        self.root = root
        self.enabled = bool(enabled)
        self.hover_delay_ms = max(0, int(hover_delay_ms))
        self._bubble = bubble
        self._hover_entries: Dict[object, _HoverEntry] = {}
        self._help_providers: Dict[object, tuple] = {}
        self._mode: Optional[str] = None
        self._hover_widget = None
        self._pinned_widget = None
        self._pending_widget = None
        self._hover_job = None

    # -- registration -----------------------------------------------------

    def register_hover(self, widget, provider, *, can_show=None, is_active=None):
        """Register a widget whose hover shows a provided tooltip text."""
        self._hover_entries[widget] = _HoverEntry(provider, can_show, is_active)
        self._bind_extra(widget, "<Enter>", lambda _e, w=widget: self._on_enter(w))
        self._bind_extra(widget, "<Leave>", lambda _e, w=widget: self._on_leave(w))
        self._bind_extra(
            widget, "<ButtonPress>", lambda _e, w=widget: self._on_widget_press(w)
        )
        return widget

    def attach_help(
        self,
        widget,
        provider,
        *,
        normal_fg: str = HELP_NORMAL_FG,
        active_fg: str = HELP_ACTIVE_FG,
    ):
        """Register a clickable help control that toggles a pinned bubble."""
        self._help_providers[widget] = (provider, normal_fg, active_fg)
        self._bind_extra(widget, "<Button-1>", lambda _e, w=widget: self._on_help_clicked(w))
        return widget

    @staticmethod
    def _bind_extra(widget, sequence: str, callback) -> None:
        try:
            widget.bind(sequence, callback, add="+")
        except TypeError:
            try:
                widget.bind(sequence, callback)
            except Exception:
                pass
        except Exception:
            pass

    # -- hover tooltips ---------------------------------------------------

    def _on_enter(self, widget) -> None:
        if not self.enabled or self._pinned_widget is not None:
            return
        entry = self._hover_entries.get(widget)
        if entry is None or not self._entry_can_show(widget, entry):
            return
        self._cancel_pending()
        self._pending_widget = widget
        if self.hover_delay_ms <= 0 or self.root is None or not hasattr(
            self.root, "after"
        ):
            self._show_hover(widget)
            return
        try:
            self._hover_job = self.root.after(
                self.hover_delay_ms, lambda w=widget: self._on_hover_timeout(w)
            )
        except Exception:
            self._hover_job = None
            self._show_hover(widget)

    def _on_hover_timeout(self, widget) -> None:
        self._hover_job = None
        if self._pending_widget is not widget:
            return
        self._pending_widget = None
        self._show_hover(widget)

    def _on_leave(self, widget) -> None:
        if self._pending_widget is widget:
            self._cancel_pending()
        if self._mode == "hover" and self._hover_widget is widget:
            self.hide_hover()

    def _on_widget_press(self, _widget) -> None:
        self.hide_hover()

    def _entry_can_show(self, widget, entry: _HoverEntry) -> bool:
        if entry.is_active is not None:
            active = bool(entry.is_active())
        else:
            active = widget_is_active(widget)
        if not active:
            return False
        if entry.can_show is not None:
            try:
                if not entry.can_show():
                    return False
            except Exception:
                return False
        return True

    def _show_hover(self, widget) -> None:
        if not self.enabled or self._pinned_widget is not None:
            return
        entry = self._hover_entries.get(widget)
        if entry is None or not self._entry_can_show(widget, entry):
            return
        text = self._resolve(entry.provider)
        if not text:
            return
        bubble = self._ensure_bubble()
        self._hover_widget = widget
        self._mode = "hover"
        bubble.show(text, anchor=widget)

    def hide_hover(self) -> None:
        """Hide any visible hover tooltip and cancel pending hover jobs."""
        self._cancel_pending()
        if self._mode == "hover":
            if self._bubble is not None:
                self._bubble.hide()
            self._mode = None
            self._hover_widget = None

    def refresh(self) -> None:
        """Hide hover if its widget is no longer active/allowed."""
        pending = self._pending_widget
        if pending is not None:
            entry = self._hover_entries.get(pending)
            if (
                not self.enabled
                or self._pinned_widget is not None
                or entry is None
                or not self._entry_can_show(pending, entry)
            ):
                self._cancel_pending()
        if self._mode == "hover":
            widget = self._hover_widget
            entry = self._hover_entries.get(widget)
            if (
                not self.enabled
                or widget is None
                or entry is None
                or not self._entry_can_show(widget, entry)
            ):
                self.hide_hover()

    def set_enabled(self, enabled: bool) -> None:
        """Enable or disable hover tooltips (pinned help stays available)."""
        self.enabled = bool(enabled)
        if not self.enabled:
            self._cancel_pending()
            if self._mode == "hover":
                self.hide_hover()

    # -- pinned help bubbles ---------------------------------------------

    def _on_help_clicked(self, widget) -> str:
        self.toggle_pinned(widget)
        return "break"

    def toggle_pinned(self, widget) -> None:
        """Open or close the pinned help bubble for a widget."""
        if self._pinned_widget is widget:
            self.close_pinned()
            return
        if self._pinned_widget is not None:
            self.close_pinned()
        self.hide_hover()
        registration = self._help_providers.get(widget)
        if registration is None:
            return
        provider, _normal_fg, active_fg = registration
        text = self._resolve(provider)
        if not text:
            return
        bubble = self._ensure_bubble()
        self._pinned_widget = widget
        self._mode = "pinned"
        self._set_help_color(widget, active_fg)
        bubble.show(text, anchor=widget)

    def close_pinned(self) -> None:
        """Close the pinned help bubble and restore the help color."""
        widget = self._pinned_widget
        if widget is None:
            return
        registration = self._help_providers.get(widget)
        if registration is not None:
            self._set_help_color(widget, registration[1])
        self._pinned_widget = None
        if self._mode == "pinned":
            if self._bubble is not None:
                self._bubble.hide()
            self._mode = None

    def refresh_pinned(self) -> None:
        """Refresh the text of the open pinned bubble."""
        widget = self._pinned_widget
        if widget is None:
            return
        registration = self._help_providers.get(widget)
        if registration is None:
            self.close_pinned()
            return
        text = self._resolve(registration[0])
        if not text:
            self.close_pinned()
            return
        if self._bubble is not None:
            self._bubble.update_text(text)

    def refresh_language(self) -> None:
        """Hide hover tooltips and refresh the pinned bubble after a language change."""
        self.hide_hover()
        self.refresh_pinned()

    def handle_root_click(self, event) -> None:
        """Close the pinned bubble when the click is outside it."""
        widget = self._pinned_widget
        if widget is None:
            return None
        clicked = getattr(event, "widget", None)
        if clicked is widget:
            return None
        self.close_pinned()
        return None

    def handle_escape(self) -> None:
        """Close both the pinned bubble and any visible hover tooltip."""
        self.close_pinned()
        self.hide_hover()

    @staticmethod
    def _set_help_color(widget, color: str) -> None:
        try:
            widget.configure(fg=color)
        except Exception:
            pass

    # -- internals --------------------------------------------------------

    @staticmethod
    def _resolve(provider) -> str:
        try:
            value = provider() if callable(provider) else provider
        except Exception:
            return ""
        return str(value or "").strip()

    def _ensure_bubble(self):
        if self._bubble is None:
            self._bubble = TooltipBubble(self.root)
            self._bubble.on_click = self.close_pinned
        return self._bubble

    def _cancel_pending(self) -> None:
        self._pending_widget = None
        if self._hover_job is not None:
            job = self._hover_job
            self._hover_job = None
            if self.root is not None and hasattr(self.root, "after_cancel"):
                try:
                    self.root.after_cancel(job)
                except Exception:
                    pass

    def destroy(self) -> None:
        """Cancel pending jobs and destroy the tooltip bubble."""
        self._cancel_pending()
        self._hover_widget = None
        self._pinned_widget = None
        self._mode = None
        if self._bubble is not None:
            destroy = getattr(self._bubble, "destroy", None)
            if destroy is not None:
                destroy()
            self._bubble = None


class TooltipToggle(tk.Checkbutton):
    """Checkbox enabling/disabling hover tooltips next to the language toggle."""

    def __init__(self, parent, enabled: bool, on_change, language: str, *, bg=None):
        """Create the checkbox toggling hover tooltips."""
        if bg is None:
            bg = parent.cget("bg")
        self._tooltips_enabled = bool(enabled)
        self._on_change = on_change
        self.var = tk.BooleanVar(master=parent, value=self._tooltips_enabled)
        super().__init__(
            parent,
            text=tr("tooltips.toggle", language),
            variable=self.var,
            command=self._changed,
            font=("Segoe UI", 10),
            fg=TOOLTIP_TOGGLE_FG,
            bg=bg,
            activeforeground=TOOLTIP_TOGGLE_ACTIVE_FG,
            activebackground=bg,
            selectcolor=TOOLTIP_TOGGLE_SELECT_COLOR,
            highlightthickness=0,
            bd=0,
            padx=4,
            takefocus=0,
        )

    def _changed(self) -> None:
        self._tooltips_enabled = bool(self.var.get())
        if self._on_change is not None:
            self._on_change(self._tooltips_enabled)

    def set_language(self, language: str) -> None:
        """Update the checkbox label for the language."""
        self.configure(text=tr("tooltips.toggle", language))

    def set_value(self, enabled: bool) -> None:
        """Update the checkbox value without firing the callback."""
        self._tooltips_enabled = bool(enabled)
        self.var.set(self._tooltips_enabled)

    def set_enabled(self, enabled: bool) -> None:
        """Enable or disable the checkbox."""
        self.configure(state="normal" if enabled else "disabled")


def make_help_button(
    parent,
    tooltip_manager: TooltipManager,
    provider,
    *,
    bg: str = HELP_BG,
    border: str = HELP_BORDER,
    normal_fg: str = HELP_NORMAL_FG,
    active_fg: str = HELP_ACTIVE_FG,
):
    """Create a clickable '?' label wired to the tooltip manager."""
    label = tk.Label(
        parent,
        text="?",
        font=("Segoe UI", 9, "bold"),
        fg=normal_fg,
        bg=bg,
        padx=3,
        pady=0,
        bd=0,
        highlightthickness=1,
        highlightbackground=border,
        highlightcolor=active_fg,
        cursor="hand2",
        takefocus=0,
    )
    tooltip_manager.attach_help(
        label,
        provider,
        normal_fg=normal_fg,
        active_fg=active_fg,
    )
    return label
