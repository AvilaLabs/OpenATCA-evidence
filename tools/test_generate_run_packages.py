from __future__ import annotations

import hashlib
import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import generate_run_packages as packages


class RunPackageCatalogTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="run-discovery-")
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        (self.root / "overlays").mkdir()
        (self.root / "packages/runs").mkdir(parents=True)
        (self.root / "overlays/index.json").write_text(
            json.dumps({"overlays": [{"id": str(i)} for i in range(11)]}), encoding="utf-8")
        for number in range(34):
            destination = self.root / "packages/runs" / f"fixture-{number:02d}" / "manifest.json"
            destination.parent.mkdir(parents=True)
            destination.write_text(json.dumps({
                "package_id": f"fixture-{number:02d}",
                "title": "Synthetic source package",
                "label": "EXACT-SOURCE HISTORICAL",
                "status": "unqualified",
                "source": {
                    "commit": packages.ACCEPTED_SOURCE_COMMIT,
                    "source_files": [{"path": "fixture.py", "source_sha256": "a" * 64}],
                },
            }), encoding="utf-8")

    def test_discovery_index_points_to_manifest_digests_without_embedding_contents(self):
        catalog = packages.build_catalog(self.root)
        self.assertEqual(catalog["run_package_count"], len(catalog["packages"]))
        self.assertEqual(len(catalog["packages"]), 34)
        for entry in catalog["packages"]:
            raw = (self.root / entry["manifest_path"]).read_bytes()
            self.assertEqual(entry["manifest_sha256"], hashlib.sha256(raw).hexdigest())
            self.assertNotIn("source_files", entry)
            self.assertEqual(set(entry), {
                "package_id", "title", "label", "status", "manifest_path", "manifest_sha256"})

    def test_missing_overlay_entry_is_refused(self):
        path = self.root / "overlays/index.json"
        path.write_text(json.dumps({"overlays": []}), encoding="utf-8")
        with self.assertRaises(packages.CatalogError):
            packages.build_catalog(self.root)

    def test_package_on_wrong_source_commit_is_refused(self):
        path = self.root / "packages/runs/fixture-00/manifest.json"
        manifest = json.loads(path.read_text(encoding="utf-8"))
        manifest["source"]["commit"] = "0" * 40
        path.write_text(json.dumps(manifest), encoding="utf-8")
        with self.assertRaises(packages.CatalogError):
            packages.build_catalog(self.root)


if __name__ == "__main__":
    unittest.main()
