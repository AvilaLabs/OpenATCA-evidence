#!/usr/bin/env python3
import argparse, json, os, re, stat, subprocess, sys
from pathlib import Path, PurePosixPath

MAX_MANIFEST, MAX_ENTRIES, MAX_PATH_BYTES, MAX_FILE_BYTES, MAX_TOTAL_BYTES = 128 * 1024, 300, 64 * 1024, 8 * 1024 * 1024, 64 * 1024 * 1024

def run_git(root, args, data=None):
    try:
        result = subprocess.run(["git", "-C", str(root), *args], input=data, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=30, check=False)
    except (OSError, subprocess.TimeoutExpired):
        raise ValueError("git inspection failed") from None
    if result.returncode: raise ValueError("git inspection failed")
    return result.stdout

def unique_fields(items):
    fields = {}
    for key, value in items:
        if key in fields: raise ValueError("duplicate JSON field")
        fields[key] = value
    return fields


def read_source(root_fd, name, remaining):
    parts = PurePosixPath(name).parts
    directory = os.dup(root_fd)
    try:
        for part in parts[:-1]:
            child = os.open(part, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=directory)
            os.close(directory); directory = child
        fd = os.open(parts[-1], os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=directory)
    finally:
        os.close(directory)
    try:
        before = os.fstat(fd); limit = min(MAX_FILE_BYTES, remaining)
        if not stat.S_ISREG(before.st_mode) or before.st_size > limit: raise ValueError("source file type or size refused")
        chunks, length = [], 0
        while length <= limit:
            chunk = os.read(fd, min(65536, limit + 1 - length))
            if not chunk: break
            chunks.append(chunk); length += len(chunk)
        after = os.fstat(fd)
        state = lambda s: (s.st_dev, s.st_ino, s.st_mode, s.st_size, s.st_mtime_ns, s.st_ctime_ns)
        if length > limit or length != before.st_size or state(before) != state(after): raise ValueError("source file changed or exceeds byte limit")
        mode = "100755" if before.st_mode & 0o111 else "100644"
        return b"".join(chunks), mode
    finally:
        os.close(fd)

def main():
    parser = argparse.ArgumentParser(description="Check a source manifest against its pinned public checkout.")
    parser.add_argument("manifest", help="openatca-source-manifest-v1 JSON")
    parser.add_argument("checkout", help="public source checkout at the manifest commit")
    args = parser.parse_args()
    try:
        manifest_path = Path(args.manifest)
        with manifest_path.open("rb") as stream: raw_manifest = stream.read(MAX_MANIFEST + 1)
        if len(raw_manifest) > MAX_MANIFEST: raise ValueError("manifest exceeds byte limit")
        doc = json.loads(raw_manifest, object_pairs_hook=unique_fields)
        if not isinstance(doc, dict) or set(doc) != {"format", "commit", "files"}: raise ValueError("invalid manifest fields")
        commit, files = doc["commit"], doc["files"]
        if doc["format"] != "openatca-source-manifest-v1" or not isinstance(commit, str) or not re.fullmatch(r"[0-9a-f]{40}", commit): raise ValueError("invalid manifest identity")
        if not isinstance(files, list) or not files or len(files) > MAX_ENTRIES: raise ValueError("invalid entry count")
        paths, seen, path_bytes = [], set(), 0
        for row in files:
            if not isinstance(row, dict) or set(row) != {"path", "blob", "mode"}: raise ValueError("invalid file entry")
            name, blob, mode = row["path"], row["blob"], row["mode"]
            if not isinstance(name, str) or not name or "\\" in name or any(ord(c) < 32 or ord(c) == 127 for c in name): raise ValueError("invalid source path")
            encoded = name.encode("utf-8"); path_bytes += len(encoded); parts = PurePosixPath(name)
            if path_bytes > MAX_PATH_BYTES or len(encoded) > 512 or parts.is_absolute() or str(parts) != name or any(p in ("", ".", "..") for p in parts.parts): raise ValueError("invalid source path")
            if name in seen or not isinstance(blob, str) or not re.fullmatch(r"[0-9a-f]{40}", blob) or mode not in ("100644", "100755"): raise ValueError("invalid or duplicate source entry")
            seen.add(name); paths.append(name)
        root = Path(args.checkout).resolve(strict=True)
        if not root.is_dir() or Path(run_git(root, ["rev-parse", "--show-toplevel"]).decode().strip()).resolve() != root: raise ValueError("checkout must be a repository root")
        head = run_git(root, ["rev-parse", "--verify", "HEAD^{commit}"]).decode().strip()
        if head != commit: raise ValueError("checkout HEAD does not match manifest commit")
        specs = [":(literal)" + name for name in paths]
        raw = run_git(root, ["ls-tree", "-z", "--full-tree", commit, "--", *specs])
        if len(raw) > MAX_PATH_BYTES + MAX_ENTRIES * 128: raise ValueError("tree result exceeds byte limit")
        tree = {}
        for item in raw.split(b"\0"):
            if item:
                meta, raw_name = item.split(b"\t", 1); mode, kind, blob = meta.decode("ascii").split()
                tree[raw_name.decode("utf-8")] = (mode, kind, blob)
        if len(tree) != len(files): raise ValueError("pinned tree has missing or duplicate entries")
        if not all(hasattr(os, flag) for flag in ("O_NOFOLLOW", "O_DIRECTORY", "O_NONBLOCK")): raise ValueError("no-follow file access unavailable")
        root_fd = os.open(root, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        try:
            total = 0
            for row in files:
                name, blob, mode = row["path"], row["blob"], row["mode"]
                if tree.get(name) != (mode, "blob", blob): raise ValueError("manifest differs from pinned Git tree")
                content, actual_mode = read_source(root_fd, name, MAX_TOTAL_BYTES - total)
                if actual_mode != mode: raise ValueError("source mode differs from pinned Git tree")
                total += len(content)
                digest = run_git(root, ["hash-object", "--no-filters", "--stdin"], content).decode("ascii").strip()
                if digest != blob: raise ValueError("working source bytes differ from pinned blobs")
        finally:
            os.close(root_fd)
        print(f"checked {len(files)} source entries at {commit}")
        return 0
    except (OSError, ValueError, TypeError, KeyError, UnicodeError, json.JSONDecodeError):
        print("refused: manifest or checkout does not match bounded source rules", file=sys.stderr)
        return 2

if __name__ == "__main__":
    raise SystemExit(main())
