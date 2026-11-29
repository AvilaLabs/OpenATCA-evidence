from __future__ import annotations

import hashlib
from pathlib import Path
import tempfile
import unittest
from unittest import mock

import run_oscal_package as package


class OscalPackageTests(unittest.TestCase):
    def test_control_map_is_read_from_the_pinned_checkout_path(self):
        payload = b"independently pinned synthetic control map\n"
        digest = hashlib.sha256(payload).hexdigest()
        with tempfile.TemporaryDirectory(prefix="oscal-map-fixture-") as directory:
            path = Path(directory) / "control-map.json"
            path.write_bytes(payload)
            with mock.patch.object(package, "CONTROL_MAP_BYTES", len(payload)), \
                 mock.patch.object(package, "CONTROL_MAP_SHA256", digest):
                self.assertEqual(package.read_control_map(path), payload)

    def test_control_map_digest_mutation_is_refused(self):
        with tempfile.TemporaryDirectory(prefix="oscal-map-fixture-") as directory:
            path = Path(directory) / "control-map.json"
            path.write_bytes(b"modified control map")
            with mock.patch.object(package, "CONTROL_MAP_BYTES", path.stat().st_size), \
                 mock.patch.object(package, "CONTROL_MAP_SHA256", "0" * 64):
                with self.assertRaises(package.PackageError):
                    package.read_control_map(path)

    def test_missing_source_checkout_is_refused(self):
        with tempfile.TemporaryDirectory(prefix="oscal-checkout-fixture-") as directory:
            missing = Path(directory) / "missing"
            with self.assertRaises(package.PackageError):
                package.validate_source_checkout(missing)

    def test_wrong_source_commit_is_refused(self):
        with tempfile.TemporaryDirectory(prefix="oscal-checkout-fixture-") as directory:
            source_root = Path(directory)
            responses = [mock.Mock(returncode=0, stderr=b"", stdout=b"0" * 40 + b"\n")]
            with mock.patch.object(package, "SOURCE_COMMIT", "c" * 40), \
                 mock.patch.object(package.subprocess, "run", side_effect=responses):
                with self.assertRaises(package.PackageError):
                    package.validate_source_checkout(source_root)

    def test_exact_clean_source_checkout_is_accepted(self):
        with tempfile.TemporaryDirectory(prefix="oscal-checkout-fixture-") as directory:
            source_root = Path(directory)
            source_pin = "c" * 40
            responses = [
                mock.Mock(returncode=0, stderr=b"", stdout=(source_pin + "\n").encode()),
                mock.Mock(returncode=0, stderr=b"", stdout=b""),
            ]
            with mock.patch.object(package, "SOURCE_COMMIT", source_pin), \
                 mock.patch.object(package.subprocess, "run", side_effect=responses):
                self.assertEqual(package.validate_source_checkout(source_root), source_root.resolve())

    def test_preexisting_source_input_is_preserved_and_mismatch_refused(self):
        with tempfile.TemporaryDirectory(prefix="oscal-stage-fixture-") as directory:
            root = Path(directory)
            existing = root / "docs/security/catalog.json"
            existing.parent.mkdir(parents=True)
            existing.write_bytes(b"caller-owned")
            with self.assertRaises(package.PackageError):
                package.stage_file(root, Path("docs/security/catalog.json"), b"pinned")
            self.assertEqual(existing.read_bytes(), b"caller-owned")

    def test_owned_staging_is_removed_after_the_run(self):
        with tempfile.TemporaryDirectory(prefix="oscal-cleanup-fixture-") as directory:
            root = Path(directory)
            staged, created, directories = package.stage_file(
                root, Path("docs/security/catalog.json"), b"pinned input"
            )
            self.assertTrue(created)
            package.cleanup_staging([staged] if created else [], directories)
            self.assertFalse(staged.exists())

    def test_matching_preexisting_input_is_not_removed(self):
        with tempfile.TemporaryDirectory(prefix="oscal-existing-fixture-") as directory:
            root = Path(directory)
            existing = root / "docs/security/catalog.json"
            existing.parent.mkdir(parents=True)
            existing.write_bytes(b"pinned input")
            staged, created, directories = package.stage_file(
                root, Path("docs/security/catalog.json"), b"pinned input"
            )
            package.cleanup_staging([staged] if created else [], directories)
            self.assertFalse(created)
            self.assertEqual(existing.read_bytes(), b"pinned input")

    def test_symlinked_staging_target_is_refused(self):
        with tempfile.TemporaryDirectory(prefix="oscal-stage-link-") as directory:
            root = Path(directory)
            elsewhere = root / "elsewhere"
            elsewhere.write_bytes(b"caller-owned")
            target = root / "docs/security/catalog.json"
            target.parent.mkdir(parents=True)
            target.symlink_to(elsewhere)
            with self.assertRaises(package.PackageError):
                package.stage_file(root, Path("docs/security/catalog.json"), b"pinned")
            self.assertEqual(elsewhere.read_bytes(), b"caller-owned")

    def test_tampered_generator_is_refused_before_source_test_execution(self):
        self._source_tool_tamper_case("generate_oscal_control_map.py")

    def test_tampered_generator_test_is_refused_before_source_test_execution(self):
        self._source_tool_tamper_case("test_generate_oscal_control_map.py")

    def _source_tool_tamper_case(self, filename: str) -> None:
        with tempfile.TemporaryDirectory(prefix="oscal-source-pin-") as directory:
            source_root = Path(directory)
            tools = source_root / "tools"
            tools.mkdir()
            for name in package.SOURCE_TOOL_HASHES:
                (tools / name).write_bytes(b"pinned source tool")
            changed = tools / filename
            changed.write_bytes(b"mutated source tool")
            with mock.patch.object(package.subprocess, "run") as run:
                with self.assertRaises(package.PackageError):
                    package.run_source_checks(source_root)
            run.assert_not_called()


if __name__ == "__main__":
    unittest.main()
