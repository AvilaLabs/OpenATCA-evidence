#!/usr/bin/env python3
"""Verify pinned source files and explicit compatibility overlays without executing a recipe."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
CATALOG = ROOT / "packages/runs/index.json"
MAX_MANIFEST_BYTES = 16 * 1024 * 1024
MAX_FILES = 2048
MAX_OPERATIONS = 4096
MAX_FILE_BYTES = 16 * 1024 * 1024
MAX_GIT_OUTPUT_BYTES = 32 * 1024 * 1024
ACCEPTED_SOURCE_COMMIT = "64c44e714bc47bdeb956e671d7e15aa4f06edfde"


class VerificationError(ValueError):
    """A source or package binding cannot be confirmed."""


def bounded_bytes(path: Path) -> bytes:
    if path.is_symlink() or not path.is_file():
        raise VerificationError("expected a regular, non-symlink file")
    size = path.stat().st_size
    if size > MAX_MANIFEST_BYTES:
        raise VerificationError("metadata file exceeds verification size limit")
    payload = path.read_bytes()
    if len(payload) != size:
        raise VerificationError("file changed while being read")
    return payload


def checked_path(root: Path, relative: str) -> Path:
    rel = Path(relative)
    if rel.is_absolute() or not rel.parts or any(part in {"", ".", ".."} for part in rel.parts):
        raise VerificationError("manifest path is not a safe relative path")
    target = root / rel
    current = root
    for part in rel.parts:
        current = current / part
        if current.is_symlink():
            raise VerificationError("manifest path traverses a symlink")
    try:
        target.resolve(strict=False).relative_to(root.resolve())
    except ValueError as exc:
        raise VerificationError("manifest path escapes its root") from exc
    return target


def read_object(path: Path) -> tuple[dict[str, object], bytes]:
    raw = bounded_bytes(path)
    try:
        value = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise VerificationError("metadata JSON is malformed") from exc
    if not isinstance(value, dict):
        raise VerificationError("metadata root must be an object")
    return value, raw


def run_git(checkout: Path, *args: str) -> bytes:
    completed = subprocess.run(["git", "-C", str(checkout), *args], check=False,
                               stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=30)
    if completed.returncode:
        raise VerificationError("git could not verify the accepted source pin")
    if len(completed.stdout) > MAX_GIT_OUTPUT_BYTES:
        raise VerificationError("git output exceeds verification size limit")
    return completed.stdout


def sha256(payload: bytes) -> str:
    return hashlib.sha256(payload).hexdigest()


def select_entry(catalog: dict[str, object], package_id: str) -> dict[str, object]:
    entries = catalog.get("packages")
    if not isinstance(entries, list):
        raise VerificationError("discovery index has no package list")
    matches = [entry for entry in entries
               if isinstance(entry, dict) and entry.get("package_id") == package_id]
    if len(matches) != 1:
        raise VerificationError("package id is missing or duplicated")
    return matches[0]


def validate_source_manifest(source_manifest: dict[str, object], accepted: str) -> dict[str, dict[str, object]]:
    rows = source_manifest.get("files")
    if (source_manifest.get("format") != "openatca-source-manifest-v1" or
            source_manifest.get("commit") != accepted or not isinstance(rows, list) or
            not rows or len(rows) > MAX_FILES):
        raise VerificationError("source manifest schema or commit is invalid")
    by_path: dict[str, dict[str, object]] = {}
    for row in rows:
        if not isinstance(row, dict):
            raise VerificationError("source manifest row is malformed")
        path, blob, mode = row.get("path"), row.get("blob"), row.get("mode")
        if (not isinstance(path, str) or not isinstance(blob, str) or len(blob) != 40 or
                mode not in {"100644", "100755"} or path in by_path):
            raise VerificationError("source manifest row is incomplete or duplicated")
        checked_path(Path("/manifest-root"), path)
        by_path[path] = row
    return by_path


def apply_overlay(original: bytes, patch: dict[str, object]) -> bytes:
    if (len(original) > MAX_FILE_BYTES or patch.get("label") != "compatibility overlay" or
            sha256(original) != patch.get("original_sha256") or
            patch.get("original_bytes") != len(original)):
        raise VerificationError("compatibility overlay original binding differs")
    operations = patch.get("operations")
    if not isinstance(operations, list) or len(operations) > MAX_OPERATIONS:
        raise VerificationError("compatibility overlay operations are malformed")
    output = bytearray()
    cursor = 0
    for operation in operations:
        if not isinstance(operation, dict):
            raise VerificationError("compatibility overlay operation is malformed")
        offset, remove_length = operation.get("offset"), operation.get("remove_length")
        replacement = operation.get("replacement_utf8")
        slice_hash = operation.get("original_slice_sha256")
        if (not isinstance(offset, int) or isinstance(offset, bool) or
                not isinstance(remove_length, int) or isinstance(remove_length, bool) or
                not isinstance(replacement, str) or not isinstance(slice_hash, str) or
                offset < cursor or remove_length < 0 or offset + remove_length > len(original)):
            raise VerificationError("compatibility overlay edit range is invalid")
        end = offset + remove_length
        if ((offset and original[offset - 1:offset] != b"\n") or
                (end < len(original) and original[end - 1:end] != b"\n")):
            raise VerificationError("compatibility overlay edit is not line-bounded")
        removed = original[offset:end]
        if sha256(removed) != slice_hash:
            raise VerificationError("compatibility overlay source slice differs")
        try:
            inserted = replacement.encode("utf-8", "strict")
        except UnicodeEncodeError as exc:
            raise VerificationError("compatibility overlay replacement is not UTF-8") from exc
        output.extend(original[cursor:offset])
        output.extend(inserted)
        cursor = end
        if len(output) > MAX_FILE_BYTES:
            raise VerificationError("compatibility overlay output exceeds size limit")
    output.extend(original[cursor:])
    result = bytes(output)
    if (len(result) > MAX_FILE_BYTES or patch.get("result_bytes") != len(result) or
            sha256(result) != patch.get("result_sha256")):
        raise VerificationError("compatibility overlay result digest differs")
    return result


def verify_overlay(record: dict[str, object], original: bytes, package_root: Path,
                   accepted: str, indexed_overlays: dict[str, dict[str, object]]) -> bytes | None:
    binding = record.get("compatibility_overlay")
    if binding is None:
        return None
    if not isinstance(binding, dict):
        raise VerificationError("package overlay binding is malformed")
    overlay_path = binding.get("path")
    if not isinstance(overlay_path, str):
        raise VerificationError("package overlay path is malformed")
    indexed = indexed_overlays.get(overlay_path)
    if not isinstance(indexed, dict) or indexed.get("sha256") != binding.get("sha256"):
        raise VerificationError("overlay is not pinned by the overlay index")
    patch_path = checked_path(package_root, overlay_path)
    patch, raw = read_object(patch_path)
    if sha256(raw) != binding.get("sha256"):
        raise VerificationError("overlay metadata digest differs from package binding")
    if (patch.get("source_path") != record.get("path") or
            patch.get("source_commit") != accepted or
            indexed.get("source_path") != record.get("path") or
            indexed.get("source_commit") != accepted or
            patch.get("result_sha256") != binding.get("result_sha256")):
        raise VerificationError("overlay metadata differs from package source binding")
    result = apply_overlay(original, patch)
    if sha256(result) != binding.get("result_sha256"):
        raise VerificationError("overlay result differs from package binding")
    return result


def validate_clean_checkout(checkout: Path, accepted: str) -> Path:
    if checkout.is_symlink() or not checkout.is_dir():
        raise VerificationError("source checkout is not a regular directory")
    resolved = checkout.resolve(strict=True)
    head = run_git(resolved, "rev-parse", "HEAD").decode("ascii", errors="strict").strip()
    if head != accepted:
        raise VerificationError("source checkout HEAD differs from package pin")
    if run_git(resolved, "status", "--porcelain"):
        raise VerificationError("source checkout is not clean")
    return resolved


def materialize_overlays(destination: Path, accepted: str,
                         records: list[tuple[str, bytes, str]]) -> int:
    destination = validate_clean_checkout(destination, accepted)
    targets: list[tuple[Path, bytes, int]] = []
    seen_targets: set[Path] = set()
    for relative, result, mode in records:
        target = checked_path(destination, relative)
        if target.is_symlink() or not target.is_file():
            raise VerificationError("overlay target is not a regular source file")
        if target in seen_targets:
            raise VerificationError("overlay destination path is duplicated")
        seen_targets.add(target)
        if not isinstance(result, bytes) or target.stat().st_size > MAX_FILE_BYTES or len(result) > MAX_FILE_BYTES:
            raise VerificationError("overlay source or result exceeds size limit")
        if mode not in {"100644", "100755"}:
            raise VerificationError("overlay source mode is invalid")
        temp = target.with_name(f".{target.name}.overlay-tmp")
        if temp.exists() or temp.is_symlink():
            raise VerificationError("overlay temporary path already exists")
        permissions = 0o755 if mode == "100755" else 0o644
        targets.append((target, result, permissions))

    staged: list[tuple[Path, Path, int]] = []
    try:
        for target, result, permissions in targets:
            temp = target.with_name(f".{target.name}.overlay-tmp")
            staged.append((temp, target, permissions))
            descriptor = os.open(temp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, permissions)
            with os.fdopen(descriptor, "wb") as stream:
                stream.write(result)
                stream.flush()
                os.fsync(stream.fileno())
        for temp, target, permissions in staged:
            os.chmod(temp, permissions)
            os.replace(temp, target)
        return len(staged)
    finally:
        for temp, _target, _permissions in staged:
            try:
                temp.unlink()
            except FileNotFoundError:
                pass


def source_records(manifest: dict[str, object]) -> list[dict[str, object]]:
    source = manifest.get("source")
    if not isinstance(source, dict):
        raise VerificationError("package has no source binding")
    records = []
    for key in ("source_files", "mixed_source_context"):
        values = source.get(key, [])
        if not isinstance(values, list):
            raise VerificationError("source file binding is malformed")
        records.extend(item for item in values if isinstance(item, dict))
    if not records or len(records) > MAX_FILES:
        raise VerificationError("source file count is empty or exceeds the cap")
    return records


def verify_package(package_id: str, checkout: Path, catalog_path: Path = CATALOG,
                   package_root: Path = ROOT,
                   overlay_destination: Path | None = None) -> dict[str, object]:
    catalog, _catalog_bytes = read_object(catalog_path)
    if catalog.get("accepted_source_commit") != ACCEPTED_SOURCE_COMMIT:
        raise VerificationError("run catalog does not use the accepted source commit")
    overlay_binding = catalog.get("compatibility_overlay_index")
    if not isinstance(overlay_binding, dict) or not isinstance(overlay_binding.get("path"), str):
        raise VerificationError("discovery index has no compatibility overlay index")
    overlay_index_path = checked_path(package_root, overlay_binding["path"])
    overlay_index, overlay_index_bytes = read_object(overlay_index_path)
    overlay_rows = overlay_index.get("overlays")
    if (sha256(overlay_index_bytes) != overlay_binding.get("sha256") or
            not isinstance(overlay_rows, list) or len(overlay_rows) != overlay_binding.get("count")):
        raise VerificationError("compatibility overlay index differs from its discovery binding")
    indexed_overlays = {}
    for row in overlay_rows:
        if not isinstance(row, dict) or not isinstance(row.get("path"), str) or row["path"] in indexed_overlays:
            raise VerificationError("compatibility overlay index row is malformed or duplicated")
        indexed_overlays[row["path"]] = row
    entry = select_entry(catalog, package_id)
    manifest_path = entry.get("manifest_path")
    manifest_digest = entry.get("manifest_sha256")
    if not isinstance(manifest_path, str) or not isinstance(manifest_digest, str):
        raise VerificationError("discovery entry lacks the manifest path/digest")
    manifest_file = checked_path(package_root, manifest_path)
    manifest, manifest_bytes = read_object(manifest_file)
    if sha256(manifest_bytes) != manifest_digest or manifest.get("package_id") != package_id:
        raise VerificationError("package manifest differs from its discovery digest")
    source = manifest.get("source")
    if not isinstance(source, dict):
        raise VerificationError("package has no source binding")
    accepted = source.get("commit")
    manifest_rel = source.get("manifest_path")
    if accepted != ACCEPTED_SOURCE_COMMIT or not isinstance(manifest_rel, str):
        raise VerificationError("package source binding is malformed")
    source_manifest_file = checked_path(package_root, manifest_rel)
    source_manifest, _source_manifest_bytes = read_object(source_manifest_file)
    source_rows = validate_source_manifest(source_manifest, accepted)
    checkout = validate_clean_checkout(checkout, accepted)
    if overlay_destination is not None:
        if overlay_destination.resolve(strict=True) == checkout:
            raise VerificationError("overlay destination must be a separate checkout")
        validate_clean_checkout(overlay_destination, accepted)
    records = source_records(manifest)
    checked: set[str] = set()
    overlays_checked: set[str] = set()
    overlay_outputs: dict[str, tuple[bytes, str]] = {}
    for record in records:
        relative = record.get("path")
        original_sha = record.get("source_sha256")
        size = record.get("bytes")
        if (not isinstance(relative, str) or not isinstance(original_sha, str) or
                not isinstance(size, int) or isinstance(size, bool)):
            raise VerificationError("source record is missing its relative path, hash or size")
        if relative not in source_rows:
            raise VerificationError("package source path is absent from the source manifest")
        git_blob = run_git(checkout, "show", f"{accepted}:{relative}")
        if len(git_blob) != size or sha256(git_blob) != original_sha:
            raise VerificationError(f"accepted source file differs: {relative}")
        blob_id = run_git(checkout, "rev-parse", f"{accepted}:{relative}").decode("ascii", errors="strict").strip()
        if blob_id != source_rows[relative].get("blob"):
            raise VerificationError(f"source manifest Git blob differs: {relative}")
        result = verify_overlay(record, git_blob, package_root, accepted, indexed_overlays)
        checked.add(relative)
        binding = record.get("compatibility_overlay")
        if isinstance(binding, dict) and isinstance(binding.get("path"), str):
            overlays_checked.add(binding["path"])
            if result is not None:
                overlay_outputs[relative] = (result, str(source_rows[relative].get("mode")))
    materialized = 0
    if overlay_destination is not None:
        materialized = materialize_overlays(
            overlay_destination, accepted,
            [(path, result, mode) for path, (result, mode) in sorted(overlay_outputs.items())])
    bindings = manifest.get("input_bindings")
    if not isinstance(bindings, list):
        raise VerificationError("package input bindings are malformed")
    unknown = [item for item in bindings if isinstance(item, dict) and item.get("sha256") == "UNKNOWN"]
    return {"package_id": package_id, "source_commit": accepted,
            "source_files_verified": len(checked), "compatibility_overlays_verified": len(overlays_checked),
            "overlay_files_materialized": materialized,
            "status": "source_verified_inputs_unqualified" if unknown else "source_verified",
            "unknown_input_binding_count": len(unknown), "execution_performed": False}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("package_id")
    parser.add_argument("--checkout", type=Path, required=True,
                        help="isolated full public source checkout at the package's exact commit")
    parser.add_argument("--overlay-destination", type=Path,
                        help="separate clean checkout to receive only verified compatibility overlays")
    args = parser.parse_args(argv)
    try:
        result = verify_package(args.package_id, args.checkout,
                                overlay_destination=args.overlay_destination)
        print(json.dumps(result, sort_keys=True))
        return 0
    except (OSError, subprocess.SubprocessError, VerificationError, json.JSONDecodeError) as exc:
        print(json.dumps({"status": "unavailable", "reason": type(exc).__name__}, sort_keys=True), file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
