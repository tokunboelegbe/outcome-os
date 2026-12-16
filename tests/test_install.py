from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
import zipfile

from jsonschema import Draft202012Validator
from tools.check_public import check
from tools.package_skill import build, NAME, FILES


def hashes(directory):
    return {p.relative_to(directory).as_posix(): sha256(p.read_bytes()).hexdigest()
            for p in directory.rglob("*") if p.is_file()}


class Installation(unittest.TestCase):
    def test_clean_install_and_replay(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            backup = root / "backup"
            backup.mkdir()
            path, digest = build(root)
            self.assertEqual(build(backup)[1], digest)
            self.assertEqual(sha256(path.read_bytes()).hexdigest(), digest)
            with zipfile.ZipFile(path) as archive:
                self.assertEqual(set(archive.namelist()), {NAME + "/" + f for f in FILES})
                self.assertIsNone(archive.testzip())
                archive.extractall(root)
            base = root / NAME
            script = [sys.executable, "-I", "-S", "scripts/prepare.py"]
            self.assertEqual(subprocess.check_output(script + ["--version"], cwd=base).strip(), b"0.1.0")
            source = base / "examples/synthetic"
            originals = hashes(source)
            output = root / "result"
            args = script + ["--scope", "synthetic", "--source", str(source),
                             "--authorize", str(source), "--output", str(output)]

            def run(_):
                subprocess.run(args, check=True, capture_output=True, cwd=base, timeout=25)
                return hashes(output)

            with ThreadPoolExecutor(max_workers=4) as pool:
                results = list(pool.map(run, range(8)))
            self.assertTrue(all(h == results[0] for h in results))
            self.assertEqual(len(results[0]), 5)
            self.assertEqual(hashes(source), originals)
            validators = {}
            for path in (base / "schemas").glob("*.schema.json"):
                rule = json.loads(path.read_bytes())
                Draft202012Validator.check_schema(rule)
                validators[path.name.split(".")[0]] = Draft202012Validator(rule)
            self.assertEqual(len(validators), 7)
            docs = {}
            for path in output.rglob("*.jsonl"):
                kind = "evaluations" if path.parent != output else path.stem
                docs[kind] = [json.loads(s) for s in path.read_bytes().splitlines()]
                for row in docs[kind]:
                    validators[kind].validate(row)
                    self.assertEqual(row["scope"], "synthetic")
            self.assertEqual({m["reference"]: m["sha256"] for m in docs["manifest"]}, originals)
            self.assertEqual(len({m["source_id"] for m in docs["manifest"]}), 3)
            self.assertCountEqual([i["code"] for i in docs["issues"]], ["missing", "duplicate", "conflict"])
            self.assertEqual(len(docs["records"]), 2)
            self.assertEqual([r["fields"]["status"]["state"] for r in docs["records"]],
                             ["conflicting", "unknown"])
            self.assertEqual({r["entity_id"]: {k: v["value"] for k, v in r["fields"].items()}
                              for r in docs["records"]},
                             {r["entity_id"]: r["expected"] for r in docs["evaluations"]})

    def test_publication_guard(self):
        for path in ["data/private/input.csv", ".env", "credentials.json", "run/manifest.jsonl",
                     "private.key", "exports/a", "mail.eml"]:
            self.assertFalse(check(path, b"demo"))
        for data in [b"ghp_" + b"a" * 36, b"Bearer " + b"x" * 36,
                     b"file\0", b"name@" + b"customer.invalid"]:
            self.assertFalse(check("test.py", data))
        self.assertTrue(check("README.md", b"synthetic only"))
