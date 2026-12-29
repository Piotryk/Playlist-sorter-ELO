"""F26: trailing debounce helpers for window resize."""

import sys

RESIZE_DEBOUNCE_MS = 120


def primary_mouse_button_down() -> bool:
    """True while the left mouse button is held (e.g. dragging window border).

    Tk has no portable "resize finished" event, so during a slow layout a
    fixed debounce timer can fire in the middle of a drag. When we detect a
    held button we simply postpone the deferred layout again until release.
    """
    if sys.platform != "win32":
        return False
    try:
        import ctypes

        return bool(ctypes.windll.user32.GetAsyncKeyState(0x01) & 0x8000)
    except Exception:
        return False
