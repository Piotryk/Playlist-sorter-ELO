"""Spotify playback control: device selection, memory and coded errors."""

import threading
from dataclasses import dataclass
from typing import List

# PlaybackError error codes:
# - "local"           local file (playback is never available)
# - "device"          no active/known device -> fetch the list and try another
# - "premium_required" account without Premium
# - "unavailable"     track unavailable in the user market (is_playable=False)
# - "restricted"      track/device restricted by Spotify
# - "auth"            authorization expired
# - "rate_limit"      Spotify rate limit
# - "forbidden" / "unknown"


@dataclass(frozen=True)
class Device:
    """A Spotify playback device returned by the Web API."""
    id: str
    name: str
    type: str = ""
    is_active: bool = False
    is_restricted: bool = False


class PlaybackError(Exception):
    """Playback failure carrying a machine-readable code and diagnostic detail."""
    def __init__(self, detail: str = "", code: str = "error"):
        """Create the error with diagnostic detail and its code."""
        super().__init__(detail or code)
        self.detail = str(detail or "")
        self.code = code


class PlaybackController:
    """High-level playback control in the playlist context.

    - start: first tries the remembered device (`last_device_id`), and on a device
      error fetches the list and picks in order: active, remembered, first
      available (skipping restricted ones); the chosen device is saved.
    - pause: as above, with fallback to the device list.
    """

    def __init__(self, service, repository, playlist_id: str):
        """Store the Spotify service, repository and playback lock."""
        self.service = service
        self.repository = repository
        self.playlist_id = playlist_id
        self._lock = threading.Lock()

    def _ordered_devices(self) -> List[Device]:
        devices = [
            device
            for device in self.service.get_devices()
            if device.id and not device.is_restricted
        ]
        saved = self.repository.get_last_device_id()
        ordered: List[Device] = []
        seen = set()

        def add_matching(predicate) -> None:
            for device in devices:
                if device.id in seen or not predicate(device):
                    continue
                seen.add(device.id)
                ordered.append(device)

        add_matching(lambda d: d.is_active)
        if saved:
            add_matching(lambda d: d.id == saved)
        add_matching(lambda d: True)
        return ordered

    def play(self, track_uri: str, is_local: bool = False, position_ms: int = 0) -> str:
        """Start a track in the playlist context, trying devices in order until one works."""
        if is_local or not track_uri:
            raise PlaybackError("local_file" if is_local else "missing_uri", "local")
        position_ms = max(0, int(position_ms))
        with self._lock:
            saved = self.repository.get_last_device_id()
            last_error = None
            if saved:
                try:
                    self.service.play_track(
                        self.playlist_id, track_uri, saved, position_ms
                    )
                    return saved
                except PlaybackError as exc:
                    if exc.code != "device":
                        raise
                    last_error = exc

            for device in self._ordered_devices():
                try:
                    self.service.play_track(
                        self.playlist_id, track_uri, device.id, position_ms
                    )
                    self.repository.set_last_device_id(device.id)
                    return device.id
                except PlaybackError as exc:
                    if exc.code != "device":
                        raise
                    last_error = exc

            if last_error is not None:
                raise PlaybackError("all_devices_failed", "device") from last_error
            raise PlaybackError("no_device", "device")

    def pause(self) -> None:
        """Pause playback on the last used or first available device."""
        with self._lock:
            saved = self.repository.get_last_device_id()
            last_error = None
            if saved:
                try:
                    self.service.pause_playback(saved)
                    return
                except PlaybackError as exc:
                    if exc.code != "device":
                        raise
                    last_error = exc

            for device in self._ordered_devices():
                try:
                    self.service.pause_playback(device.id)
                    self.repository.set_last_device_id(device.id)
                    return
                except PlaybackError as exc:
                    if exc.code != "device":
                        raise
                    last_error = exc

            if last_error is not None:
                raise PlaybackError("all_devices_failed", "device") from last_error
            raise PlaybackError("no_device", "device")
