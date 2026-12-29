"""On-disk cache for album covers (downloaded with requests)."""

import hashlib
import os
import tempfile
from io import BytesIO
from pathlib import Path
from typing import Optional
from urllib.parse import urlparse

import requests
from PIL import Image

# Only Spotify image CDN hosts are accepted for cover downloads.
ALLOWED_COVER_HOST_SUFFIXES = (".scdn.co", ".spotifycdn.com")
MAX_COVER_BYTES = 5 * 1024 * 1024
MAX_COVER_PIXELS = 25_000_000
DOWNLOAD_CHUNK_SIZE = 64 * 1024


def is_allowed_cover_url(url) -> bool:
    """True when `url` is an https URL on a known Spotify image CDN host."""
    try:
        parsed = urlparse(str(url or "").strip())
        host = (parsed.hostname or "").lower().rstrip(".")
    except ValueError:
        return False
    if parsed.scheme.lower() != "https" or not host:
        return False
    return any(host.endswith(suffix) for suffix in ALLOWED_COVER_HOST_SUFFIXES)


def _is_valid_cover_image(data: bytes) -> bool:
    """Return False for undecodable or oversized images."""
    try:
        with Image.open(BytesIO(data)) as image:
            width, height = image.size
    except Exception:
        return False
    return 0 < width * height <= MAX_COVER_PIXELS


def _read_limited(response, limit: int) -> Optional[bytes]:
    """Read response content up to `limit` bytes, or None when exceeded."""
    headers = getattr(response, "headers", None)
    if isinstance(headers, dict):
        raw_length = headers.get("Content-Length")
        try:
            if raw_length is not None and int(raw_length) > limit:
                return None
        except (TypeError, ValueError):
            pass
    iter_content = getattr(response, "iter_content", None)
    if not callable(iter_content):
        content = getattr(response, "content", b"") or b""
        return bytes(content) if len(content) <= limit else None
    data = bytearray()
    for chunk in iter_content(chunk_size=DOWNLOAD_CHUNK_SIZE):
        if not chunk:
            continue
        if len(data) + len(chunk) > limit:
            return None
        data.extend(chunk)
    return bytes(data)


class CoverCache:
    """Small on-disk cache for cover images keyed by a URL hash."""
    def __init__(self, cache_dir, timeout: float = 8.0):
        """Store the cache directory and HTTP timeout in seconds."""
        self.cache_dir = Path(cache_dir)
        self.timeout = float(timeout)

    def path_for(self, url: str) -> Path:
        """Return the cache file path for a cover URL."""
        digest = hashlib.sha1(url.encode("utf-8")).hexdigest()
        return self.cache_dir / f"{digest}.img"

    def get_cached(self, url: str) -> Optional[Path]:
        """Return an existing non-empty cache file for the URL, or None."""
        path = self.path_for(url)
        try:
            if path.is_file() and path.stat().st_size > 0:
                return path
        except OSError:
            pass
        return None

    def fetch_to_cache(self, url: str) -> Optional[Path]:
        """Return the cache file path; download only when no valid file exists."""
        if not is_allowed_cover_url(url):
            return None
        cached = self.get_cached(url)
        if cached is not None:
            return cached

        self.cache_dir.mkdir(parents=True, exist_ok=True)
        try:
            response = requests.get(
                url,
                timeout=self.timeout,
                headers={"User-Agent": "SpotifySortELO/1.0"},
                stream=True,
            )
        except requests.RequestException:
            return None
        try:
            response.raise_for_status()
            data = _read_limited(response, MAX_COVER_BYTES)
        except requests.RequestException:
            return None
        finally:
            close = getattr(response, "close", None)
            if callable(close):
                close()
        if not data or not _is_valid_cover_image(data):
            return None

        target = self.path_for(url)
        fd, tmp_name = tempfile.mkstemp(prefix="cover_", suffix=".tmp", dir=str(self.cache_dir))
        try:
            with os.fdopen(fd, "wb") as handle:
                handle.write(data)
            os.replace(tmp_name, target)
        finally:
            if os.path.exists(tmp_name):
                try:
                    os.remove(tmp_name)
                except OSError:
                    pass
        return target
