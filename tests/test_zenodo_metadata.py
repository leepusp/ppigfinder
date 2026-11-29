"""Offline release metadata tests; no network, releases, or DOI minting."""
from pathlib import Path
import json
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
CHECKER = ROOT / "scripts/release/verify_zenodo.py"

class ZenodoMetadataTests(unittest.TestCase):
    def run_check(self, root, *extra):
        return subprocess.run([sys.executable, str(CHECKER), "--root", str(root), *extra], text=True, capture_output=True)

    def test_preparation_valid(self):
        result = self.run_check(ROOT)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("ZENODO_METADATA=PASS", result.stdout)

    def test_mismatched_creator_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            tmp = Path(directory)
            for filename in [".zenodo.json", "CITATION.cff", "pyproject.toml"]:
                shutil.copy2(ROOT / filename, tmp / filename)
            metadata = json.loads((tmp / ".zenodo.json").read_text(encoding="utf-8"))
            metadata["creators"][0]["name"] = "Incorrect, Person"
            (tmp / ".zenodo.json").write_text(json.dumps(metadata), encoding="utf-8")
            result = self.run_check(tmp)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("creators", result.stderr)

    def test_release_rejects_incorrect_tag(self):
        result = self.run_check(ROOT, "--release-tag", "v0.0.invalid")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("differs from package", result.stderr)

if __name__ == "__main__":
    unittest.main()
