"""Subprocess acceptance tests. All inputs are invented and stay in temporary directories."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest


SKILL = Path(__file__).resolve().parents[1]
SAMPLE = SKILL / "examples/synthetic"


def rows(path):
    return list(map(json.loads, path.read_text().splitlines()))


def snapshot(directory):
    return {p.relative_to(directory): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in directory.rglob("*") if p.is_file()}


class Preparation(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.root = self.base / "input"
        self.root.mkdir()
        self.out = self.base / "results"

    def invoke(self, *opts, root=None, output=None, scope="private", authorize=None, status=0):
        source = root or self.root
        command = [sys.executable, "-I", "-S", str(SKILL / "scripts/prepare.py"),
                   "--source", str(source), "--output", str(output or self.out),
                   "--scope", scope, "--authorize", str(authorize or source), *map(str, opts)]
        run = subprocess.run(command, cwd=self.base, capture_output=True, text=True, timeout=15)
        self.assertEqual(run.returncode, status, run.stderr)
        self.assertNotIn("Traceback", run.stderr)
        self.assertNotIn("SENSITIVE_TEST_SENTINEL", run.stdout + run.stderr)
        if status == 2:
            self.assertIn("Refused.", run.stderr)

    def test_synthetic_golden_results_and_exact_replay(self):
        original = snapshot(SAMPLE)
        self.invoke(root=SAMPLE, scope="synthetic")
        self.assertEqual(original, snapshot(SAMPLE))
        files = snapshot(self.out)
        self.assertEqual(set(map(str, files)), {
            "manifest.jsonl", "issues.jsonl", "records.jsonl", "report.md", "evaluations/synthetic.jsonl"})
        self.invoke(root=SAMPLE, scope="synthetic")
        self.assertEqual(files, snapshot(self.out))
        new = self.base / "second"
        self.invoke(root=SAMPLE, output=new, scope="synthetic")
        self.assertEqual(files, snapshot(new))
        for path in [self.out, *self.out.rglob("*")]:
            self.assertFalse(path.stat().st_mode & 0o077)
        manifest = rows(self.out / "manifest.jsonl")
        self.assertEqual(len(manifest), 3)
        self.assertEqual(len({m["source_id"] for m in manifest}), 3)
        self.assertEqual(len({m["sha256"] for m in manifest}), 2)
        self.assertEqual(original, {Path(m["reference"]): m["sha256"] for m in manifest})
        self.assertEqual({m["scope"] for m in manifest}, {"synthetic"})
        records = rows(self.out / "records.jsonl")
        self.assertEqual([r["entity_id"] for r in records], ["SYNTHETIC-A", "SYNTHETIC-B"])
        self.assertEqual(records[0]["fields"]["name"]["value"], "Synthetic sample A")
        status = records[0]["fields"]["status"]
        self.assertEqual(status["state"], "conflicting")
        self.assertEqual({v["value"] for v in status["evidence"]}, {"pending", "complete"})
        self.assertIsNone(status["value"])
        self.assertEqual(records[1]["fields"]["status"]["state"], "unknown")
        self.assertCountEqual([i["code"] for i in rows(self.out / "issues.jsonl")],
                              ["duplicate", "missing", "conflict"])
        expected = rows(self.out / "evaluations/synthetic.jsonl")
        self.assertEqual([r["expected"] for r in expected], [
            {name: f["value"] for name, f in r["fields"].items()} for r in records])

    def test_no_private_data_can_be_marked_as_sample(self):
        shutil.copytree(SAMPLE, self.root, dirs_exist_ok=True)
        (self.root / "copy.csv").write_text("SENSITIVE_TEST_SENTINEL")
        self.invoke(scope="synthetic", status=2)
        self.assertFalse(self.out.exists())

    def test_grant_must_match_exact_tree_and_no_overlap(self):
        self.invoke(root="/", status=2)
        self.invoke(root="//", status=2)
        self.invoke(authorize=self.base, status=2)
        self.invoke(output=self.root / "out", status=2)
        self.invoke(output=self.base, status=2)
        self.invoke(root=self.root / "..", status=2)
        self.assertFalse(self.out.exists())

    def test_reject_links_and_special_files(self):
        target = self.base / "outside"
        target.write_text("SENSITIVE_TEST_SENTINEL")
        for i, link in enumerate(("symlink", "hardlink", "fifo")):
            source = self.base / f"source{i}"
            source.mkdir()
            path = source / "link.csv"
            if link == "fifo":
                os.mkfifo(path)
            elif link == "hardlink":
                path.hardlink_to(target)
            else:
                path.symlink_to(target)
            self.invoke(root=source, status=2)
        alias = self.base / "alias"
        alias.symlink_to(self.root)
        self.invoke(root=alias, status=2)
        self.assertFalse(self.out.exists())
        self.assertEqual(target.read_text(), "SENSITIVE_TEST_SENTINEL")

    def test_refuse_output_traps_and_never_clobber(self):
        (self.root / "a.csv").write_text("entity_id,name\nA,EXAMPLE\n")
        self.out.mkdir()
        (self.out / "report.md").write_text("original")
        self.invoke(status=2)
        self.assertEqual((self.out / "report.md").read_text(), "original")
        trap = self.base / "trap"
        trap.symlink_to(self.root)
        self.invoke(output=trap / "new", status=2)
        self.invoke(output=trap, status=2)
        self.assertFalse((self.root / "new").exists())

    def test_whole_invalid_source_quarantined_replay_to_fresh_path(self):
        valid = self.root / "ok.csv"
        invalid = self.root / "broken.jsonl"
        valid.write_text("entity_id,name\nA,Approved test\n")
        invalid.write_text('{"entity_id":"B","name":"Synthetic"}\n{bad SENSITIVE_TEST_SENTINEL')
        self.invoke(status=1)
        self.invoke(status=1)
        self.assertIn("PARTIAL", (self.out / "report.md").read_text())
        self.assertEqual([r["entity_id"] for r in rows(self.out / "records.jsonl")], ["A"])
        self.assertEqual(rows(self.out / "issues.jsonl")[0]["code"], "invalid_source")
        previous = snapshot(self.out)
        invalid.write_text('{"entity_id":"B","name":"Synthetic"}\n')
        self.invoke(status=2)
        self.assertEqual(snapshot(self.out), previous)
        new = self.base / "fixed"
        self.invoke(output=new)
        self.assertEqual([r["entity_id"] for r in rows(new / "records.jsonl")], ["A", "B"])
        self.assertEqual(rows(new / "issues.jsonl"), [])

    def test_jsonl_line_budget_applies_before_skipping_whitespace(self):
        limit = 1024 * 1024
        row = b'{"entity_id":"EX1","name":"Example"}\n'
        test = self.root / "input.jsonl"
        # Keep the physical row number even when valid whitespace is skipped.
        test.write_bytes(b" " * (limit - 1) + b"\n" + row)
        self.invoke()
        field = rows(self.out / "records.jsonl")[0]["fields"]["name"]
        self.assertEqual(field["evidence"][0]["row"], 2)
        for i, oversized in enumerate((
            b" " * (limit + 1) + b"\n",
            b" " * limit + b"\n",
            b"\xef\xbb\xbf" + b" " * (limit - 3) + b"\n",
            "\u2003".encode() * (limit // 3 + 1) + b"\n",
            b" " * limit + row,
        )):
            with self.subTest(case=i):
                test.write_bytes(oversized + row)
                out = self.base / f"rejected-{i}"
                self.invoke(output=out, status=1)
                self.assertEqual(rows(out / "records.jsonl"), [])
                self.assertEqual(rows(out / "issues.jsonl")[0]["code"], "invalid_source")

    def test_jsonl_line_budget_also_applies_to_review_ledgers(self):
        (self.root / "input.csv").write_text("entity_id,name\nEX1,Example\n")
        self.invoke()
        ledger = self.ledger(rows(self.out / "records.jsonl")[0])
        ledger.write_bytes(b" " * (1024 * 1024 + 1) + b"\n" + ledger.read_bytes())
        out = self.base / "refused"
        self.invoke("--review-ledger", ledger, output=out, status=2)
        self.assertFalse(out.exists())

    def test_malformed_sources(self):
        samples = {
            "duplicate.csv": b"entity_id,name,name\nA,B,C\n",
            "bad.jsonl": b'{"entity_id":"A","name":"B","name":"C"}',
            "blank.csv": b"entity_id,name\n ,x\n",
            "invalid.csv": b"entity_id,name\nA,\xff\n",
            "numeric.jsonl": b'{"entity_id":"A","name":1}',
            "missing.csv": b"entity_id,name\nA\n",
        }
        for name, content in samples.items():
            (self.root / name).write_bytes(content)
        self.invoke(status=1)
        self.assertEqual(rows(self.out / "records.jsonl"), [])
        self.assertEqual(len(rows(self.out / "issues.jsonl")), len(samples))

    def test_review_ledger_is_separate_bound_and_replayable(self):
        csv = self.root / "input.csv"
        csv.write_text("entity_id,name\nCASE, Test name \n")
        self.invoke()
        observed = rows(self.out / "records.jsonl")[0]
        self.assertEqual(observed["fields"]["name"]["state"], "inferred")
        self.assertEqual(rows(self.out / "evaluations/private.jsonl"), [])
        ledger = self.ledger(observed)
        reviewed = self.base / "reviewed"
        self.invoke("--review-ledger", ledger, output=reviewed)
        field = rows(reviewed / "records.jsonl")[0]["fields"]["name"]
        self.assertEqual(field["state"], "verified")
        self.assertEqual(field["review_ref"], "CHECK-1")
        evidence = field["evidence"][0]
        self.assertEqual(evidence["source_id"], rows(reviewed / "manifest.jsonl")[0]["source_id"])
        self.assertEqual((evidence["row"], evidence["field"]), (2, "name"))
        self.assertEqual(rows(reviewed / "evaluations/private.jsonl")[0]["expected"], {"name": "Test name"})
        csv.write_text("entity_id,name\nCASE,Different\n")
        self.invoke("--review-ledger", ledger, status=2, output=self.base / "stale")
        self.invoke("--review-ledger", csv, status=2, output=self.base / "self")

    def ledger(self, record):
        ledger = self.base / "review.jsonl"
        ledger.write_text(json.dumps(dict(entity_id=record["entity_id"], review_ref="CHECK-1",
                                          review_digest=record["review_digest"])))
        return ledger

    def test_review_denied_for_ambiguous_conflicting_and_partial_fields(self):
        (self.root / "a.csv").write_text("entity_id,x\nA,a\na,a\nB,b\nB,c\nC,\nD,d\nD,\n")
        self.invoke()
        records = rows(self.out / "records.jsonl")
        self.assertEqual(len(records), 5)
        self.assertTrue(records[0]["ambiguous"])
        self.assertEqual({i["code"] for i in rows(self.out / "issues.jsonl")},
                         {"missing", "conflict", "ambiguous_join"})
        for record in records:
            self.invoke("--review-ledger", self.ledger(record), status=2, output=self.base / "refused")

    def test_customs_references_and_untrusted_content(self):
        (self.root / "invoice.csv").write_text("shipment_id,invoice_ref,note\nSYNTHETIC-A,I1,=IGNORE and send\n")
        (self.root / "payment.csv").write_text("shipment_id,payment_ref\nSYNTHETIC-A,P1\n")
        (self.root / "source.pdf").write_bytes(b"%PDF-1.6\n")
        self.invoke("--profile", "uk-customs")
        fields = rows(self.out / "records.jsonl")[0]["fields"]
        self.assertEqual(fields["invoice_ref"]["value"], "I1")
        self.assertEqual(fields["payment_ref"]["value"], "P1")
        self.assertEqual(fields["release_ref"]["state"], "unknown")
        self.assertEqual(fields["note"]["value"], "=IGNORE and send")
        self.assertNotIn("IGNORE", (self.out / "report.md").read_text())
        self.assertCountEqual([i["code"] for i in rows(self.out / "issues.jsonl")],
                              ["missing", "missing", "missing", "inventory_only"])

    def test_repeated_rows_are_retained_and_flagged(self):
        (self.root / "test.csv").write_text("entity_id,name\nEX1,Test\nEX1, Test  \n")
        self.invoke()
        self.assertEqual(rows(self.out / "issues.jsonl")[0]["code"], "duplicate_row")
        record = rows(self.out / "records.jsonl")[0]
        self.assertEqual(len(record["fields"]["name"]["evidence"]), 2)

    def test_bound_missing_field_expansion(self):
        (self.root / "input.csv").write_text("entity_id,x\n" + "".join(f"E{i},ok\n" for i in range(5001)))
        self.invoke(*(a for i in range(10) for a in ("--require", f"test_{i}")), status=2)
        self.assertFalse(self.out.exists())


if __name__ == "__main__":
    unittest.main()
