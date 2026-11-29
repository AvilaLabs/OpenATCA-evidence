#!/usr/bin/env python3
"""Fetch or verify the exact public OSCAL input for the offline evidence procedure."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import sys
import tempfile
from urllib.error import HTTPError, URLError
from urllib.request import HTTPRedirectHandler, Request, build_opener

ROOT = Path(__file__).resolve().parents[1]
CACHE_RELATIVE = Path(".cache/oscal")
SOURCE_REPOSITORY = "usnistgov/oscal-content"
SOURCE_COMMIT = "78650f02ad9321bb7b817846f8fbd4f2bcd620de"
SOURCE_PATH = (
    "nist.gov/SP800-53/rev5/json/"
    "NIST_SP-800-53_rev5_HIGH-baseline-resolved-profile_catalog.json"
)
SOURCE_URL = (
    f"https://raw.githubusercontent.com/{SOURCE_REPOSITORY}/"
    f"{SOURCE_COMMIT}/{SOURCE_PATH}"
)
SOURCE_BYTES = 4_637_935
SOURCE_SHA256 = "e2c1a3dbc1d003ce2aea7e70f64527b17fea3a032b972a5fcb8645d1a75f9ed0"
MAX_SOURCE_BYTES = SOURCE_BYTES
CHUNK_BYTES = 64 * 1024


class FetchError(ValueError):
    """The requested bytes cannot be proven to match the pinned source."""


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def cache_directory() -> Path:
    cache = ROOT / CACHE_RELATIVE
    if cache.is_symlink() or cache.parent.is_symlink():
        raise FetchError("cache path contains a symlink")
    cache.mkdir(parents=True, exist_ok=True, mode=0o700)
    if not cache.is_dir():
        raise FetchError("cache path is not a directory")
    return cache


def verify_bytes(payload: bytes, expected_bytes: int, expected_sha256: str) -> bytes:
    if len(payload) != expected_bytes or len(payload) > MAX_SOURCE_BYTES:
        raise FetchError("pinned source length mismatch")
    digest = hashlib.sha256(payload).hexdigest()
    if digest != expected_sha256:
        raise FetchError("pinned source digest mismatch")
    return payload


def read_cache(path: Path) -> bytes:
    if path.is_symlink() or not path.is_file():
        raise FetchError("cached source is not a regular file")
    size = path.stat().st_size
    if size != SOURCE_BYTES or size > MAX_SOURCE_BYTES:
        raise FetchError("cached source length mismatch")
    with path.open("rb") as stream:
        payload = stream.read(MAX_SOURCE_BYTES + 1)
    return verify_bytes(payload, SOURCE_BYTES, SOURCE_SHA256)


def read_response(response) -> bytes:
    if response.geturl() != SOURCE_URL:
        raise FetchError("response URL differs from pinned source")
    chunks: list[bytes] = []
    total = 0
    while total <= MAX_SOURCE_BYTES:
        part = response.read(min(CHUNK_BYTES, MAX_SOURCE_BYTES + 1 - total))
        if not part:
            break
        chunks.append(part)
        total += len(part)
    payload = b"".join(chunks)
    return verify_bytes(payload, SOURCE_BYTES, SOURCE_SHA256)


def fetch_source() -> bytes:
    request = Request(SOURCE_URL, headers={"User-Agent": "OpenATCA-evidence-source-pin/1"})
    opener = build_opener(NoRedirect)
    try:
        with opener.open(request, timeout=30) as response:
            return read_response(response)
    except (HTTPError, URLError, TimeoutError, OSError) as exc:
        raise FetchError("pinned source download failed") from exc


def persist_cache(payload: bytes, cache: Path) -> Path:
    verified = verify_bytes(payload, SOURCE_BYTES, SOURCE_SHA256)
    target = cache / f"{SOURCE_SHA256}.json"
    if target.exists() or target.is_symlink():
        read_cache(target)
        return target
    temp_name: str | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="wb", dir=cache, prefix=".catalog-", suffix=".tmp", delete=False
        ) as stream:
            temp_name = stream.name
            stream.write(verified)
            stream.flush()
            os.fsync(stream.fileno())
        os.chmod(temp_name, 0o600)
        os.replace(temp_name, target)
        temp_name = None
        read_cache(target)
        return target
    finally:
        if temp_name is not None:
            try:
                os.unlink(temp_name)
            except FileNotFoundError:
                pass


def run(offline: bool) -> dict[str, object]:
    cache = cache_directory()
    target = cache / f"{SOURCE_SHA256}.json"
    if target.exists() or target.is_symlink():
        read_cache(target)
    elif offline:
        raise FetchError("verified offline cache is unavailable")
    else:
        persist_cache(fetch_source(), cache)
    return {
        "status": "verified",
        "repository": SOURCE_REPOSITORY,
        "commit": SOURCE_COMMIT,
        "source_path": SOURCE_PATH,
        "bytes": SOURCE_BYTES,
        "sha256": SOURCE_SHA256,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--offline", action="store_true", help="verify cache without network access")
    args = parser.parse_args(argv)
    try:
        print(json.dumps(run(args.offline), sort_keys=True, separators=(",", ":")))
        return 0
    except (FetchError, OSError) as exc:
        print(json.dumps({"status": "unavailable", "reason": type(exc).__name__}), file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
