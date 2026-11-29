from __future__ import annotations

from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import fetch_oscal_catalog as fetcher


SYNTHETIC_BYTES = b"independent synthetic catalog bytes\n"
SYNTHETIC_SHA256 = "702b544f047373ea94a50710f0ef456bcb3ac5d2b73e42089605fbe0783c8b3a"


class Response:
    def __init__(self, data: bytes, url: str):
        self.data = data
        self.url = url
        self.offset = 0

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False

    def geturl(self):
        return self.url

    def read(self, limit: int) -> bytes:
        result = self.data[self.offset:self.offset + limit]
        self.offset += len(result)
        return result


class Opener:
    def __init__(self, response: Response):
        self.response = response

    def open(self, _request, timeout: int):
        if timeout <= 0:
            raise AssertionError("network timeout must be bounded")
        return self.response


class OscalFetchTests(unittest.TestCase):
    def test_synthetic_input_passes_independently_pinned_length_and_digest(self):
        self.assertEqual(
            fetcher.verify_bytes(SYNTHETIC_BYTES, len(SYNTHETIC_BYTES), SYNTHETIC_SHA256),
            SYNTHETIC_BYTES,
        )

    def test_length_and_digest_mismatch_are_refused(self):
        with self.assertRaises(fetcher.FetchError):
            fetcher.verify_bytes(SYNTHETIC_BYTES[:-1], len(SYNTHETIC_BYTES), SYNTHETIC_SHA256)
        with self.assertRaises(fetcher.FetchError):
            fetcher.verify_bytes(SYNTHETIC_BYTES, len(SYNTHETIC_BYTES), "0" * 64)

    def test_response_url_mismatch_is_refused(self):
        response = Response(SYNTHETIC_BYTES, "https://example.invalid/unpinned")
        with self.assertRaises(fetcher.FetchError):
            fetcher.read_response(response)

    def test_fetch_stores_only_exactly_verified_bytes(self):
        with tempfile.TemporaryDirectory(prefix="oscal-cache-fixture-") as directory:
            root = Path(directory)
            response = Response(SYNTHETIC_BYTES, fetcher.SOURCE_URL)
            with patch.object(fetcher, "ROOT", root), patch.object(
                fetcher, "SOURCE_BYTES", len(SYNTHETIC_BYTES)
            ), patch.object(fetcher, "SOURCE_SHA256", SYNTHETIC_SHA256), patch.object(
                fetcher, "MAX_SOURCE_BYTES", len(SYNTHETIC_BYTES)
            ), patch.object(fetcher, "build_opener", return_value=Opener(response)):
                receipt = fetcher.run(offline=False)
                cached = root / fetcher.CACHE_RELATIVE / f"{SYNTHETIC_SHA256}.json"
                self.assertTrue(cached.is_file())
                self.assertEqual(cached.read_bytes(), SYNTHETIC_BYTES)
                self.assertEqual(receipt["sha256"], SYNTHETIC_SHA256)
                self.assertEqual(receipt["bytes"], len(SYNTHETIC_BYTES))

    def test_fetch_refusal_leaves_cache_empty(self):
        with tempfile.TemporaryDirectory(prefix="oscal-reject-fixture-") as directory:
            root = Path(directory)
            response = Response(SYNTHETIC_BYTES, fetcher.SOURCE_URL)
            with patch.object(fetcher, "ROOT", root), patch.object(
                fetcher, "SOURCE_BYTES", len(SYNTHETIC_BYTES)
            ), patch.object(fetcher, "SOURCE_SHA256", "0" * 64), patch.object(
                fetcher, "MAX_SOURCE_BYTES", len(SYNTHETIC_BYTES)
            ), patch.object(fetcher, "build_opener", return_value=Opener(response)):
                with self.assertRaises(fetcher.FetchError):
                    fetcher.run(offline=False)
                cache = root / fetcher.CACHE_RELATIVE
                self.assertFalse(any(cache.iterdir()))

    def test_offline_mode_refuses_missing_cache_without_fetching(self):
        with tempfile.TemporaryDirectory(prefix="oscal-offline-fixture-") as directory:
            with patch.object(fetcher, "ROOT", Path(directory)), patch.object(
                fetcher, "fetch_source", side_effect=AssertionError("offline mode fetched")
            ):
                with self.assertRaises(fetcher.FetchError):
                    fetcher.run(offline=True)

    def test_symlink_cache_is_refused_before_target_read(self):
        with tempfile.TemporaryDirectory(prefix="oscal-symlink-fixture-") as directory:
            root = Path(directory)
            cache = root / fetcher.CACHE_RELATIVE
            cache.mkdir(parents=True)
            target = cache / f"{fetcher.SOURCE_SHA256}.json"
            target.symlink_to(root / "missing-target")
            with patch.object(fetcher, "ROOT", root):
                with self.assertRaises(fetcher.FetchError):
                    fetcher.run(offline=True)


if __name__ == "__main__":
    unittest.main()
