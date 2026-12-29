import tests  # noqa: F401
import unittest
from io import BytesIO
from unittest import mock

import requests
from PIL import Image

from covers import CoverCache, MAX_COVER_BYTES, is_allowed_cover_url


def png_bytes(size=(2, 2)):
    buffer = BytesIO()
    Image.new("RGB", size, (255, 0, 0)).save(buffer, format="PNG")
    return buffer.getvalue()


class FakeResponse:
    def __init__(self, content=b"", *, chunk_size=3, headers=None, status_error=None):
        self.content = content
        self.chunk_size = chunk_size
        self.headers = headers or {}
        self.status_error = status_error
        self.closed = False

    def raise_for_status(self):
        if self.status_error is not None:
            raise self.status_error

    def iter_content(self, chunk_size=1):
        step = max(1, min(chunk_size, self.chunk_size))
        for start in range(0, len(self.content), step):
            yield self.content[start:start + step]

    def close(self):
        self.closed = True


class CoverCacheTest(unittest.TestCase):
    def setUp(self):
        import tempfile

        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.cache = CoverCache(self.tmp.name)

    def test_missing_returns_none(self):
        self.assertIsNone(self.cache.get_cached("https://i.scdn.co/image/missing.png"))

    def test_download_is_cached_and_not_repeated(self):
        url = "https://i.scdn.co/image/abc.png"
        image = png_bytes()
        response = FakeResponse(image)
        with mock.patch("covers.requests.get", return_value=response) as get:
            path = self.cache.fetch_to_cache(url)
            self.assertIsNotNone(path)
            self.assertEqual(path.read_bytes(), image)
            self.assertEqual(get.call_count, 1)
            self.assertTrue(get.call_args.kwargs.get("stream"))
            self.assertTrue(response.closed)

            path_again = self.cache.fetch_to_cache(url)
            self.assertEqual(path, path_again)
            self.assertEqual(get.call_count, 1)

        self.assertEqual(self.cache.get_cached(url), path)

    def test_different_urls_get_different_files(self):
        first = png_bytes()
        second = png_bytes()
        with mock.patch(
            "covers.requests.get",
            side_effect=[FakeResponse(first), FakeResponse(second)],
        ):
            p1 = self.cache.fetch_to_cache("https://i.scdn.co/image/one.png")
            p2 = self.cache.fetch_to_cache("https://i.scdn.co/image/two.png")
        self.assertNotEqual(p1, p2)
        self.assertEqual(p1.read_bytes(), first)
        self.assertEqual(p2.read_bytes(), second)

    def test_empty_response_does_not_create_cache_file(self):
        url = "https://i.scdn.co/image/empty.png"
        with mock.patch("covers.requests.get", return_value=FakeResponse(b"")):
            path = self.cache.fetch_to_cache(url)
        self.assertIsNone(path)
        self.assertIsNone(self.cache.get_cached(url))

    def test_rejects_non_https_and_foreign_hosts_without_request(self):
        urls = (
            "http://i.scdn.co/image/plain-http.png",
            "https://example.com/image.png",
            "https://i.scdn.co.evil.example/image.png",
            "https://evilscdn.co/image.png",
            "ftp://i.scdn.co/image.png",
            "",
        )
        for url in urls:
            with self.subTest(url=url):
                self.assertFalse(is_allowed_cover_url(url))
                with mock.patch("covers.requests.get") as get:
                    self.assertIsNone(self.cache.fetch_to_cache(url))
                get.assert_not_called()

    def test_accepts_spotify_cdn_hosts(self):
        for url in (
            "https://i.scdn.co/image/abc.png",
            "https://mosaic.scdn.co/640/abc",
            "https://image-cdn-ak.spotifycdn.com/image/abc",
        ):
            with self.subTest(url=url):
                self.assertTrue(is_allowed_cover_url(url))

    def test_spotifycdn_subdomain_download_is_cached(self):
        image = png_bytes()
        url = "https://image-cdn-ak.spotifycdn.com/image/abc"
        with mock.patch(
            "covers.requests.get", return_value=FakeResponse(image)
        ) as get:
            path = self.cache.fetch_to_cache(url)
        self.assertIsNotNone(path)
        self.assertEqual(path.read_bytes(), image)
        get.assert_called_once()

    def test_rejects_oversized_response_stream(self):
        image = png_bytes()
        response = FakeResponse(image, chunk_size=4)
        with mock.patch("covers.MAX_COVER_BYTES", 10), mock.patch(
            "covers.requests.get", return_value=response
        ):
            path = self.cache.fetch_to_cache("https://i.scdn.co/image/big.png")
        self.assertIsNone(path)
        self.assertTrue(response.closed)

    def test_rejects_response_with_large_content_length_header(self):
        image = png_bytes()
        response = FakeResponse(
            image, headers={"Content-Length": str(MAX_COVER_BYTES + 1)}
        )
        with mock.patch("covers.requests.get", return_value=response):
            path = self.cache.fetch_to_cache("https://i.scdn.co/image/huge.png")
        self.assertIsNone(path)
        self.assertTrue(response.closed)

    def test_rejects_oversized_image_dimensions(self):
        image = png_bytes(size=(4, 4))
        with mock.patch("covers.MAX_COVER_PIXELS", 1), mock.patch(
            "covers.requests.get", return_value=FakeResponse(image)
        ):
            path = self.cache.fetch_to_cache("https://i.scdn.co/image/pixels.png")
        self.assertIsNone(path)

    def test_rejects_invalid_image_bytes(self):
        with mock.patch(
            "covers.requests.get", return_value=FakeResponse(b"not an image")
        ):
            path = self.cache.fetch_to_cache("https://i.scdn.co/image/broken.png")
        self.assertIsNone(path)

    def test_network_and_http_errors_return_none(self):
        url = "https://i.scdn.co/image/error.png"
        with mock.patch(
            "covers.requests.get", side_effect=requests.RequestException("offline")
        ):
            self.assertIsNone(self.cache.fetch_to_cache(url))

        response = FakeResponse(
            png_bytes(), status_error=requests.HTTPError("forbidden")
        )
        with mock.patch("covers.requests.get", return_value=response):
            self.assertIsNone(self.cache.fetch_to_cache(url))
        self.assertTrue(response.closed)


if __name__ == "__main__":
    unittest.main()
