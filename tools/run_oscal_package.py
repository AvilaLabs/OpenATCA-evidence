#!/usr/bin/env python3
"""Run the pinned OSCAL inventory tests without tracking the large public catalog."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys

import fetch_oscal_catalog

ROOT = Path(__file__).resolve().parents[1]
SOURCE_COMMIT = "64c44e714bc47bdeb956e671d7e15aa4f06edfde"
CONTROL_MAP_SHA256 = "d4dff0a3c660671a9060f5bfc535a53c2addd4ec9202055e7128bc755c954ac3"
CONTROL_MAP_BYTES = 181_154
MAX_CONTROL_MAP_BYTES = 2 * 1024 * 1024
CATALOG_RELATIVE = Path(
    "docs/security/oscal/NIST_SP-800-53_rev5_HIGH-baseline-resolved-profile_catalog.json"
)
SOURCE_TOOL_HASHES = {
    "generate_oscal_control_map.py": "c0fd20768fc9240a889b85be4c2951cba9e5443f48c1277f859722c99b62f709",
    "test_generate_oscal_control_map.py": "3f1e82152353ea17d6185c14db24d3d17e37201ec6975f96331b2f45a9d98104",
}


class PackageError(ValueError):
    """The pinned package inputs or exact-source checks are unavailable."""


def read_control_map(path: Path) -> bytes:
    if path.is_symlink() or not path.is_file():
        raise PackageError("control map is not a regular file")
    size = path.stat().st_size
    if size != CONTROL_MAP_BYTES or size > MAX_CONTROL_MAP_BYTES:
        raise PackageError("control map length differs from source pin")
    payload = path.read_bytes()
    if len(payload) != size or hashlib.sha256(payload).hexdigest() != CONTROL_MAP_SHA256:
        raise PackageError("control map digest differs from source pin")
    return payload


def ensure_directory(root: Path, directory: Path) -> list[Path]:
    try:
        relative = directory.relative_to(root)
    except ValueError as exc:
        raise PackageError("staging directory escapes source checkout") from exc
    created: list[Path] = []
    current = root
    for part in relative.parts:
        current = current / part
        if current.is_symlink():
            raise PackageError("staging path contains a symlink")
        if not current.exists():
            current.mkdir()
            created.append(current)
        elif not current.is_dir():
            raise PackageError("staging path component is not a directory")
    return created


def stage_file(root: Path, relative: Path, payload: bytes) -> tuple[Path, bool, list[Path]]:
    target = root / relative
    if target.is_symlink():
        raise PackageError("refusing symlink staging target")
    directories = ensure_directory(root, target.parent)
    if target.exists():
        if not target.is_file() or target.read_bytes() != payload:
            raise PackageError("existing source-tree input differs from pinned bytes")
        return target, False, directories
    descriptor = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(descriptor, "wb") as stream:
        stream.write(payload)
        stream.flush()
        os.fsync(stream.fileno())
    return target, True, directories


def cleanup_staging(files: list[Path], directories: list[Path]) -> None:
    for path in reversed(files):
        try:
            path.unlink()
        except FileNotFoundError:
            pass
    for path in reversed(directories):
        try:
            path.rmdir()
        except OSError:
            pass


def run_source_checks(source_root: Path) -> int:
    tools = source_root / "tools"
    for name, expected_sha256 in SOURCE_TOOL_HASHES.items():
        path = tools / name
        if path.is_symlink() or not path.is_file() or path.stat().st_size > 1024 * 1024:
            raise PackageError(f"pinned source tool is not a bounded regular file: {name}")
        payload = path.read_bytes()
        if hashlib.sha256(payload).hexdigest() != expected_sha256:
            raise PackageError(f"pinned source tool digest mismatch: {name}")
    test = subprocess.run([sys.executable, str(tools / "test_generate_oscal_control_map.py")], cwd=tools)
    if test.returncode != 0:
        return test.returncode
    generator = subprocess.run(
        [sys.executable, str(tools / "generate_oscal_control_map.py"), "--check"],
        cwd=source_root,
    )
    return generator.returncode


def validate_source_checkout(source_root: Path) -> Path:
    if source_root.is_symlink() or not source_root.is_dir():
        raise PackageError("source checkout is not a regular directory")
    resolved = source_root.resolve(strict=True)
    result = subprocess.run(["git", "-C", str(resolved), "rev-parse", "HEAD"],
                            capture_output=True, check=False, timeout=30)
    try:
        actual = result.stdout.decode("ascii", "strict").strip()
    except UnicodeDecodeError as exc:
        raise PackageError("source checkout commit is unreadable") from exc
    if result.returncode or result.stderr or actual != SOURCE_COMMIT:
        raise PackageError("source checkout commit differs from exact source pin")
    status = subprocess.run(["git", "-C", str(resolved), "status", "--porcelain"],
                            capture_output=True, check=False, timeout=30)
    if status.returncode or status.stderr or status.stdout:
        raise PackageError("source checkout is not clean")
    return resolved


def run_package(offline: bool, source_checkout: Path) -> int:
    source_root = validate_source_checkout(source_checkout)
    fetch_oscal_catalog.run(offline=offline)
    cache = ROOT / fetch_oscal_catalog.CACHE_RELATIVE
    catalog_path = cache / f"{fetch_oscal_catalog.SOURCE_SHA256}.json"
    catalog = fetch_oscal_catalog.read_cache(catalog_path)
    control_map = read_control_map(source_root / "docs/security/control-map.json")
    created_files: list[Path] = []
    created_directories: list[Path] = []
    try:
        for relative, payload in (
            (CATALOG_RELATIVE, catalog),
        ):
            path, created, directories = stage_file(source_root, relative, payload)
            created_directories.extend(directories)
            if created:
                created_files.append(path)
        return run_source_checks(source_root)
    finally:
        cleanup_staging(created_files, created_directories)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--offline", action="store_true", help="require the verified OSCAL cache")
    parser.add_argument("--source-checkout", type=Path, required=True,
                        help="disposable exact source checkout used by the metadata checks")
    args = parser.parse_args(argv)
    try:
        result = run_package(offline=args.offline, source_checkout=args.source_checkout)
        if result == 0:
            print(json.dumps({"package": "oscal-high-inventory", "status": "verified"}, sort_keys=True))
        return result
    except (OSError, PackageError, fetch_oscal_catalog.FetchError) as exc:
        print(json.dumps({"package": "oscal-high-inventory", "status": "unavailable", "reason": type(exc).__name__}), file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
