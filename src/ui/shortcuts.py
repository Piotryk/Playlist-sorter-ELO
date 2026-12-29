"""Single source of keyboard shortcuts used for bindings and tooltips (F20)."""

from dataclasses import dataclass
from typing import Any, Dict, Tuple

from defaults import PLAY_FROM_MINUTE_MS, PLAY_FROM_START_MS


@dataclass(frozen=True)
class Shortcut:
    """Registry entry describing one keyboard shortcut and its action."""
    name: str
    sequence: str
    display: str
    action: str
    argument: Any = None


# Sorter playback offsets (PLAY_FROM_START_MS, PLAY_FROM_MINUTE_MS) come from defaults.

SEARCH_NEXT_DISPLAY = "Enter"
SEARCH_PREVIOUS_DISPLAY = "Shift+Enter"
SEARCH_NEXT_SEQUENCE = "<Return>"
SEARCH_PREVIOUS_SEQUENCE = "<Shift-Return>"


SORT_SHORTCUTS: Tuple[Shortcut, ...] = (
    Shortcut("vote_left", "<Left>", "←", "vote", "left"),
    Shortcut("vote_right", "<Right>", "→", "vote", "right"),
    Shortcut("draw", "<Down>", "↓", "vote", "draw"),
    Shortcut("pause", "<Up>", "↑", "pause"),
    Shortcut("undo", "<Control-z>", "Ctrl+Z", "undo"),
    Shortcut(
        "play_start_left",
        "<Shift-Left>",
        "Shift+←",
        "play",
        ("left", PLAY_FROM_START_MS),
    ),
    Shortcut(
        "play_start_right",
        "<Shift-Right>",
        "Shift+→",
        "play",
        ("right", PLAY_FROM_START_MS),
    ),
    Shortcut(
        "play_minute_left",
        "<Control-Left>",
        "Ctrl+←",
        "play",
        ("left", PLAY_FROM_MINUTE_MS),
    ),
    Shortcut(
        "play_minute_right",
        "<Control-Right>",
        "Ctrl+→",
        "play",
        ("right", PLAY_FROM_MINUTE_MS),
    ),
    Shortcut(
        "play_quarter_left",
        "<Alt-Left>",
        "Alt+←",
        "play_quarter",
        ("left",),
    ),
    Shortcut(
        "play_quarter_right",
        "<Alt-Right>",
        "Alt+→",
        "play_quarter",
        ("right",),
    ),
)

SHORTCUTS: Dict[str, Shortcut] = {
    shortcut.name: shortcut for shortcut in SORT_SHORTCUTS
}


def shortcut_display(name: str) -> str:
    """Return the human-readable shortcut label shown in tooltips."""
    return SHORTCUTS[name].display
