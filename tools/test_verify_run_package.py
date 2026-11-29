from __future__ import annotations

import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from unittest import mock
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import verify_run_package as verifier


class VerifyRunPackageTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="run-package-verify-")
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.checkout = self.root / "checkout"
        self.checkout.mkdir()
        self.package_root = self.root / "evidence"
        self.commit = verifier.ACCEPTED_SOURCE_COMMIT
        self.relative = "tools/example.py"
        self.source_bytes = b"synthetic source line\n"
        self.overlay_bytes = b"synthetic overlay line\n"
        self.source_sha = hashlib.sha256(self.source_bytes).hexdigest()
        self.result_sha = hashlib.sha256(self.overlay_bytes).hexdigest()
        self.blob = "a" * 40
        self.source_manifest_path = self.package_root / "source/64c44e7/manifest.json"
        self.overlay_path = self.package_root / "overlays/01-example.json"
        self.overlay_index_path = self.package_root / "overlays/index.json"
        self.manifest_path = self.package_root / "packages/fixture/manifest.json"
        for path in (self.source_manifest_path, self.overlay_path, self.overlay_index_path, self.manifest_path):
            path.parent.mkdir(parents=True, exist_ok=True)
        self.source_manifest_path.write_text(json.dumps({
            "format": "openatca-source-manifest-v1",
            "commit": self.commit,
            "files": [{"path": self.relative, "blob": self.blob, "mode": "100644"}],
        }), encoding="utf-8")
        edit = {
            "schema": "openatca.compatibility-overlay.v1",
            "label": "compatibility overlay",
            "source_commit": self.commit,
            "source_path": self.relative,
            "original_sha256": self.source_sha,
            "original_bytes": len(self.source_bytes),
            "result_sha256": self.result_sha,
            "result_bytes": len(self.overlay_bytes),
            "operations": [{
                "offset": 0,
                "remove_length": len(self.source_bytes),
                "original_slice_sha256": self.source_sha,
                "replacement_utf8": self.overlay_bytes.decode(),
            }],
        }
        self.overlay_path.write_text(json.dumps(edit), encoding="utf-8")
        self.write_overlay_index()
        self.manifest = {
            "package_id": "fixture",
            "source": {
                "commit": self.commit,
                "manifest_path": "source/64c44e7/manifest.json",
                "source_files": [{
                    "path": self.relative,
                    "source_sha256": self.source_sha,
                    "bytes": len(self.source_bytes),
                    "compatibility_overlay": {
                        "path": "overlays/01-example.json",
                        "sha256": self.sha(self.overlay_path.read_bytes()),
                        "result_sha256": self.result_sha,
                    },
                }],
                "mixed_source_context": [],
            },
            "input_bindings": [{"sha256": "UNKNOWN"}],
        }
        self.refresh_manifest_and_catalog()

    @staticmethod
    def sha(payload: bytes) -> str:
        return hashlib.sha256(payload).hexdigest()

    def write_overlay_index(self) -> None:
        row = {
            "path": "overlays/01-example.json",
            "sha256": self.sha(self.overlay_path.read_bytes()),
            "source_path": self.relative,
            "source_commit": self.commit,
        }
        self.overlay_index_path.write_text(json.dumps({"overlays": [row]}), encoding="utf-8")

    def refresh_manifest_and_catalog(self) -> None:
        self.manifest_path.write_text(json.dumps(self.manifest), encoding="utf-8")
        self.catalog_path = self.root / "catalog.json"
        self.catalog_path.write_text(json.dumps({
            "accepted_source_commit": self.commit,
            "compatibility_overlay_index": {
                "path": "overlays/index.json",
                "sha256": self.sha(self.overlay_index_path.read_bytes()),
                "count": 1,
            },
            "packages": [{
                "package_id": "fixture",
                "manifest_path": "packages/fixture/manifest.json",
                "manifest_sha256": self.sha(self.manifest_path.read_bytes()),
            }],
        }), encoding="utf-8")

    def mock_git(self, checkout: Path, *args: str) -> bytes:
        if args == ("status", "--porcelain"):
            return b""
        if args == ("rev-parse", "HEAD"):
            return self.commit.encode()
        if args == ("show", f"{self.commit}:{self.relative}"):
            return self.source_bytes
        if args == ("rev-parse", f"{self.commit}:{self.relative}"):
            return self.blob.encode()
        raise AssertionError("unexpected Git query")

    def verify(self):
        with mock.patch.object(verifier, "run_git", side_effect=self.mock_git):
            return verifier.verify_package("fixture", self.checkout, self.catalog_path, self.package_root)

    def test_source_overlay_and_unknown_binding_are_reported_separately(self):
        receipt = self.verify()
        self.assertEqual(receipt["status"], "source_verified_inputs_unqualified")
        self.assertFalse(receipt["execution_performed"])
        self.assertEqual(receipt["source_files_verified"], 1)
        self.assertEqual(receipt["compatibility_overlays_verified"], 1)

    def test_overlay_slice_digest_mutation_is_refused(self):
        patch = json.loads(self.overlay_path.read_text(encoding="utf-8"))
        patch["operations"][0]["original_slice_sha256"] = "0" * 64
        self.overlay_path.write_text(json.dumps(patch), encoding="utf-8")
        self.write_overlay_index()
        self.manifest["source"]["source_files"][0]["compatibility_overlay"]["sha256"] = self.sha(self.overlay_path.read_bytes())
        self.refresh_manifest_and_catalog()
        with self.assertRaises(verifier.VerificationError):
            self.verify()

    def test_wrong_git_blob_binding_is_refused(self):
        self.blob = "b" * 40
        self.source_manifest_path.write_text(json.dumps({
            "format": "openatca-source-manifest-v1",
            "commit": self.commit,
            "files": [{"path": self.relative, "blob": "c" * 40, "mode": "100644"}],
        }), encoding="utf-8")
        self.refresh_manifest_and_catalog()
        with self.assertRaises(verifier.VerificationError):
            self.verify()

    def test_source_checkout_must_be_exact_pinned_commit(self):
        with mock.patch.object(verifier, "run_git", return_value=b"d" * 40):
            with self.assertRaises(verifier.VerificationError):
                verifier.verify_package("fixture", self.checkout, self.catalog_path, self.package_root)

    def test_manifest_digest_mutation_is_refused(self):
        self.manifest["title"] = "tampered"
        self.manifest_path.write_text(json.dumps(self.manifest), encoding="utf-8")
        with self.assertRaises(verifier.VerificationError):
            self.verify()

    def test_symlinked_overlay_is_refused(self):
        self.overlay_path.unlink()
        other = self.root / "outside.json"
        other.write_text("{}", encoding="utf-8")
        self.overlay_path.symlink_to(other)
        with self.assertRaises(verifier.VerificationError):
            self.verify()

    def test_overlay_materialization_preserves_executable_mode(self):
        destination = self.root / "isolated"
        source_file = destination / self.relative
        source_file.parent.mkdir(parents=True)
        source_file.write_bytes(self.source_bytes)
        with mock.patch.object(verifier, "validate_clean_checkout", return_value=destination.resolve()):
            count = verifier.materialize_overlays(
                destination, self.commit, [(self.relative, self.overlay_bytes, "100755")])
        self.assertEqual(count, 1)
        self.assertEqual(source_file.read_bytes(), self.overlay_bytes)
        self.assertEqual(source_file.stat().st_mode & 0o777, 0o755)

    def test_overlay_preflight_refusal_leaves_all_targets_unchanged(self):
        destination = self.root / "isolated"
        first = destination / self.relative
        first.parent.mkdir(parents=True)
        first.write_bytes(self.source_bytes)
        with mock.patch.object(verifier, "validate_clean_checkout", return_value=destination.resolve()):
            with self.assertRaises(verifier.VerificationError):
                verifier.materialize_overlays(destination, self.commit, [
                    (self.relative, self.overlay_bytes, "100644"),
                    ("missing/target.py", b"bad", "100644"),
                ])
        self.assertEqual(first.read_bytes(), self.source_bytes)
        self.assertFalse(first.with_name(f".{first.name}.overlay-tmp").exists())


if __name__ == "__main__":
    unittest.main()
