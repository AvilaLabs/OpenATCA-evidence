#!/usr/bin/env python3
"""Refresh the small discovery index from separately pinned package manifests."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
ACCEPTED_SOURCE_COMMIT = "64c44e714bc47bdeb956e671d7e15aa4f06edfde"


class CatalogError(ValueError):
    """A package or discovery binding is incomplete or inconsistent."""


def sha256(payload: bytes) -> str:
    return hashlib.sha256(payload).hexdigest()


def read_json(path: Path) -> tuple[dict[str, object], bytes]:
    if path.is_symlink() or not path.is_file():
        raise CatalogError("expected a regular metadata file")
    if path.stat().st_size > 16 * 1024 * 1024:
        raise CatalogError("metadata file exceeds size limit")
    payload = path.read_bytes()
    try:
        value = json.loads(payload)
    except json.JSONDecodeError as exc:
        raise CatalogError("metadata JSON is malformed") from exc
    if not isinstance(value, dict):
        raise CatalogError("metadata root must be an object")
    return value, payload


def package_entry(path: Path, root: Path = ROOT) -> dict[str, object]:
    manifest, payload = read_json(path)
    package_id = manifest.get("package_id")
    source = manifest.get("source")
    if not isinstance(package_id, str) or not isinstance(source, dict):
        raise CatalogError("package manifest lacks its id or source binding")
    if source.get("commit") != ACCEPTED_SOURCE_COMMIT:
        raise CatalogError("run package uses a different accepted source commit")
    return {
        "package_id": package_id,
        "title": manifest.get("title"),
        "label": manifest.get("label"),
        "status": manifest.get("status"),
        "manifest_path": path.relative_to(root).as_posix(),
        "manifest_sha256": sha256(payload),
    }


def build_catalog(root: Path = ROOT) -> dict[str, object]:
    package_root = root / "packages/runs"
    overlay_index = root / "overlays/index.json"
    overlay, overlay_bytes = read_json(overlay_index)
    overlays = overlay.get("overlays")
    if not isinstance(overlays, list) or len(overlays) != 11:
        raise CatalogError("compatibility overlay index is incomplete")
    entries = [package_entry(path, root) for path in sorted(package_root.glob("*/manifest.json"))]
    ids = [entry["package_id"] for entry in entries]
    if len(entries) != 34 or len(ids) != len(set(ids)):
        raise CatalogError("run package manifests are missing or duplicated")
    return {
        "schema": "openatca.evidence-run-discovery.v1",
        "accepted_source_commit": ACCEPTED_SOURCE_COMMIT,
        "compatibility_overlay_index": {
            "path": overlay_index.relative_to(root).as_posix(),
            "sha256": sha256(overlay_bytes),
            "count": len(overlays),
        },
        "run_package_count": len(entries),
        "packages": entries,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.parse_args(argv)
    try:
        catalog = build_catalog()
        destination = ROOT / "packages/runs/index.json"
        encoded = json.dumps(catalog, ensure_ascii=False, indent=2) + "\n"
        destination.write_text(encoded, encoding="utf-8")
        print(json.dumps({"status": "index-written", "packages": catalog["run_package_count"]}, sort_keys=True))
        return 0
    except (OSError, CatalogError, json.JSONDecodeError) as exc:
        print(json.dumps({"status": "unavailable", "reason": type(exc).__name__}), file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
