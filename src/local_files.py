"""Recognition of local files in Spotify data.

Classic local files have `is_local=True` and a `spotify:local:...` URI.
Modern Spotify local files are episodes of the private show "Local Files"
(`type="episode"`, `uri="spotify:episode:..."`) and do not have `is_local=True`.
Regular podcast episodes are not treated as local files.
"""

from typing import Any, Optional

LOCAL_FILES_SHOW_NAME = "Local Files"


def _normalize_text(value: Any) -> str:
    return " ".join(str(value or "").split()).casefold()


def is_local_files_episode(uri: Optional[str], artists: Any) -> bool:
    """Return True when the item is a modern local file (an episode of the "Local Files" show)."""
    uri_text = str(uri or "").strip().lower()
    if not uri_text.startswith("spotify:episode:"):
        return False
    return _normalize_text(artists) == _normalize_text(LOCAL_FILES_SHOW_NAME)


def is_local_file_track(is_local: Any, uri: Optional[str], artists: Any = "") -> bool:
    """Return True when the logical track is a local file (classic or Local Files)."""
    if bool(is_local):
        return True
    uri_text = str(uri or "").strip().lower()
    if uri_text.startswith("spotify:local:"):
        return True
    return is_local_files_episode(uri_text, artists)
