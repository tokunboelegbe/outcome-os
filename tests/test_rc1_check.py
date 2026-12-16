"""Offline guardrails for the public RC1 diagnostic. No downloads in CI."""
from hashlib import sha256
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from zipfile import ZipFile

from tools.package_rc1_check import build
from tools.rc1_check.trial_historical_rc1 import check_tests


class RC1Check(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.folder = Path(directory.name)
        self.app = build(self.folder)

    def test_exact_source_archive_and_no_overwrite(self):
        original = self.app.read_bytes()
        self.assertEqual(sha256(original).hexdigest(),
                         "3e6fdbe48ec1c48bc27aa75355796f0474d961f86e8c2cdc71c9f908f522d060")
        with ZipFile(self.app) as archive:
            self.assertIsNone(archive.testzip())
            self.assertEqual(len(archive.namelist()), 7)
            for name in archive.namelist():
                root = Path(__file__).resolve().parents[1]
                source = root / name if name == "LICENSE" else root / "tools/rc1_check" / name
                self.assertEqual(archive.read(name), source.read_bytes())
        with self.assertRaises(FileExistsError):
            build(self.folder)
        self.assertEqual(self.app.read_bytes(), original)

    def refusal(self, *args):
        p = subprocess.run([sys.executable, "-I", "-S", "-B", self.app.name, *args],
                           cwd=self.folder, capture_output=True, timeout=15)
        self.assertEqual(p.returncode, 2)
        self.assertEqual(p.stdout, b"")
        self.assertIn(b"Unconfirmed", p.stderr)
        self.assertNotIn(b"Traceback", p.stderr)

    def test_missing_and_truncated_archives_leave_no_trial(self):
        self.refusal()
        (self.folder / "component.zip").write_bytes(b"PK")
        self.refusal()
        self.refusal("--inspect")
        self.assertEqual(sorted(p.name for p in self.folder.iterdir()), ["component.zip", "rc1-check.zip"])

    def test_occupied_trial_preserves_prior_result(self):
        folder = self.folder / "trial"
        folder.mkdir()
        marker = folder / "original"
        marker.write_bytes(b"preserve")
        self.refusal()
        self.assertEqual(list(folder.iterdir()), [marker])
        self.assertEqual(marker.read_bytes(), b"preserve")

    def test_transcript_requires_each_original_test_once(self):
        names = [f"test_synthetic_{i:02d}" for i in range(12)]
        source = "class Preparation:\n" + "".join(f"    def {name}(self): pass\n" for name in names)
        lines = [f"{name} (test_prepare.Preparation.{name}) ... ok" for name in names]
        summary = ["", "-" * 70, "Ran 12 tests in 1.00s", "", "OK"]

        def verify(records):
            return check_tests("\n".join(records + summary).encode(), source)

        self.assertEqual(verify(lines), names)
        for changed in (lines[:-1], lines[1:] + [lines[1]], [lines[0] + " skipped"] + lines[1:],
                        [lines[0].replace("Preparation", "Other")] + lines[1:]):
            with self.assertRaises(ValueError):
                verify(changed)
