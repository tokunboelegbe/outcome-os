"""Regression cases for the optional public 0.1.0 contract rehearsal."""
from hashlib import sha256
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest


ROOT = Path(__file__).resolve().parents[1]
PROBE = ROOT / "evaluations" / "contract_rehearsal.py"


class ContractRehearsal(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / "INVENTED_MARKER"
        shutil.copytree(ROOT / "core/contracts", self.root / "core/contracts",
                        ignore=shutil.ignore_patterns("__pycache__"))
        (self.root / "tests").mkdir()
        self.test_file = self.root / "tests/test_contracts.py"
        shutil.copyfile(ROOT / "tests/test_contracts.py", self.test_file)
        shutil.copyfile(ROOT / "requirements.txt", self.root / "requirements.txt")

    def run_check(self, ok=False):
        result = subprocess.run([sys.executable, "-I", "-B", PROBE, self.root],
                                cwd=self.root.parent, capture_output=True, timeout=12)
        if ok:
            self.assertEqual(result.returncode, 0)
            self.assertEqual(result.stderr, b"")
            return json.loads(result.stdout)
        self.assertEqual(result.returncode, 1)
        self.assertEqual(result.stdout, b"")
        self.assertEqual(result.stderr, b"Unconfirmed. Check the contract files, "
                                        b"isolated environment and pinned dependencies.\n")

    def test_exact_inputs_replayed_without_importing_neighboring_code(self):
        (self.root / "core/__init__.py").write_text("raise RuntimeError('INVENTED_MARKER')")
        (self.root / "tests/json.py").write_text("raise RuntimeError('INVENTED_MARKER')")

        def snapshot():
            return {p.relative_to(self.root): (sha256(p.read_bytes()).hexdigest(), p.stat().st_mtime_ns)
                    for p in self.root.rglob("*") if p.is_file()}

        before = snapshot()
        data = self.run_check(True)
        self.assertEqual(data["inputs"], 18)
        self.assertEqual(data["reference"], "41638601be18850ea3e2586748295484a33febde")
        self.assertEqual(len(set(data["passed"])), 9)
        self.assertEqual(data, self.run_check(True))
        self.assertEqual(before, snapshot())

    def test_nested_scratch_files_stay_outside_the_source(self):
        # The reference suite itself uses TemporaryDirectory without a dir.
        fixed = 1600000000000000000
        os.utime(self.root, ns=(fixed, fixed))
        env = dict(os.environ, TMPDIR=str(self.root), TEMP=str(self.root), TMP=str(self.root))
        r = subprocess.run([sys.executable, "-I", "-B", PROBE, self.root],
                           cwd=self.root.parent, env=env, capture_output=True, timeout=12)
        self.assertEqual(r.returncode, 0)
        self.assertEqual(self.root.stat().st_mtime_ns, fixed)

    def test_missing_shortened_and_skipped_suite(self):
        full = self.test_file.read_bytes()
        self.test_file.unlink()
        self.run_check()
        self.test_file.write_bytes(full.split(b"    def test_all_schemas_and_fixtures")[0])
        self.run_check()
        self.test_file.write_bytes(full.replace(b"    def test_pinned_contracts",
                                              b"    @unittest.skip('example')\n    def test_pinned_contracts"))
        self.run_check()
        marker = self.root.parent / "invoked"
        self.test_file.write_text(f"open({str(marker)!r}, 'w').close()")
        self.run_check()
        self.assertFalse(marker.exists())

    def test_wrong_reference_or_dependency_is_quiet(self):
        for name in ("requirements.txt", "core/contracts/__init__.py",
                     "core/contracts/v0.1.0/shipment.schema.json",
                     "core/contracts/v0.1.0/fixtures/syn-invoice-001.txt"):
            with self.subTest(name=name):
                p = self.root / name
                raw = p.read_bytes()
                p.write_bytes(raw + b"\n")
                self.run_check()
                p.write_bytes(raw)

    def test_links_and_non_regular_input(self):
        saved = self.root.parent / "backup"
        self.test_file.rename(saved)
        self.test_file.symlink_to(saved)
        self.run_check()
        self.test_file.unlink()
        self.test_file.hardlink_to(saved)
        self.run_check()
        self.test_file.unlink()
        os.mkfifo(self.test_file)
        self.run_check()


class RehearsalResults(unittest.TestCase):
    def test_count_alone_cannot_confirm_all_passed(self):
        from evaluations.contract_rehearsal import CASES, Results
        names = sorted(CASES)
        self.assertEqual(len(names), 9)
        for case in ("complete", "empty", "duplicate", "replacement", "skip", "expected",
                     "unexpected", "stopped", "extra"):
            with self.subTest(case=case):
                result = Results()
                result.passed = names.copy()
                result.testsRun = len(names)
                if case == "complete":
                    self.assertEqual(result.complete(), names)
                    continue
                if case == "empty":
                    result = Results()
                elif case == "duplicate":
                    result.passed[0] = names[1]
                elif case == "replacement":
                    result.passed[-1] = "other"
                elif case == "skip":
                    result.skipped.append((None, "example"))
                elif case == "expected":
                    result.expectedFailures.append((None, "example"))
                elif case == "unexpected":
                    result.unexpectedSuccesses.append(None)
                elif case == "stopped":
                    result.stop()
                elif case == "extra":
                    result.testsRun += 1
                with self.assertRaises(ValueError):
                    result.complete()
