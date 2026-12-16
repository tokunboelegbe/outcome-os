"""Synthetic regression checks for CSV headings encountered as records."""
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

SCRIPT = Path(__file__).resolve().parents[1] / "skills/historical-data-preparation/scripts/prepare.py"


def rows(folder, name):
    return [json.loads(line) for line in (folder / name).read_bytes().splitlines()]


class HistoricalHeaders(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.source = self.root / "source"
        self.source.mkdir()

    def prepare(self, *args, output="run", status=0):
        target = self.root / output
        run = subprocess.run(
            [sys.executable, "-I", "-S", "-B", str(SCRIPT), "--scope", "private",
             "--source", str(self.source), "--authorize", str(self.source),
             "--output", str(target), *args], capture_output=True, timeout=15)
        self.assertEqual(run.returncode, status, run.stderr)
        self.assertNotIn(b"Traceback", run.stderr)
        return target

    def test_keep_heading_and_withhold_ambiguous_decision(self):
        data = (b'\xef\xbb\xbfentity_id,status\r\nA,"first\r\nentity_id,status"\r\n'
                b'"entity_id","status"\r\nB,done\r\n')
        source = self.source / "joined.csv"
        source.write_bytes(data)
        out = self.prepare()
        records = {r["entity_id"]: r for r in rows(out, "records.jsonl")}
        self.assertEqual(set(records), {"A", "B", "entity_id"})
        record = records["entity_id"]
        self.assertTrue(record["ambiguous"])
        self.assertFalse(records["A"]["ambiguous"])
        manifest, = rows(out, "manifest.jsonl")
        self.assertEqual(manifest["sha256"], hashlib.sha256(data).hexdigest())
        issue, = rows(out, "issues.jsonl")
        self.assertEqual(issue["code"], "ambiguous_join")
        self.assertEqual(issue["source_ids"], [manifest["source_id"]])
        self.assertEqual(issue["entity_ids"], ["entity_id"])
        self.assertIn("header", issue["resolution"].lower())
        evidence, = record["fields"]["status"]["evidence"]
        self.assertEqual((evidence["row"], evidence["value"]), (3, "status"))
        self.assertEqual(evidence["source_id"], manifest["source_id"])
        ledger = self.root / "example.jsonl"
        ledger.write_text(json.dumps(dict(entity_id="entity_id", review_ref="SYNTHETIC",
                                          review_digest=record["review_digest"])) + "\n")
        refused = self.prepare("--review-ledger", str(ledger), output="refused", status=2)
        self.assertFalse(refused.exists())
        self.assertEqual(source.read_bytes(), data)

    def test_header_in_customs_profile_with_key_in_middle(self):
        header = "invoice_ref,shipment_id,payment_ref,declaration_ref,release_ref,delivery_ref\n"
        (self.source / "test.csv").write_text(header + "I,A,P,D,R,T\n" + header)
        out = self.prepare("--profile", "uk-customs")
        issue, = rows(out, "issues.jsonl")
        self.assertEqual((issue["code"], issue["entity_ids"]), ("ambiguous_join", ["shipment_id"]))
        self.assertEqual(len(rows(out, "records.jsonl")), 2)

    def test_require_a_complete_csv_match(self):
        (self.source / "test.csv").write_text(
            'entity_id,note,status\nentity_id,note,open\nA,"first\nentity_id,note,status",status\n')
        (self.source / "test.jsonl").write_text('{"entity_id":"entity_id","note":"note"}\n')
        out = self.prepare()
        self.assertEqual(rows(out, "issues.jsonl"), [])
        self.assertFalse(any(r["ambiguous"] for r in rows(out, "records.jsonl")))

    def test_quarantine_has_no_effect_on_other_sources(self):
        (self.source / "bad.csv").write_text("entity_id,note\nentity_id,note\nextra,value,column\n")
        (self.source / "good.csv").write_text("entity_id,note\nentity_id,kept\n")
        out = self.prepare(status=1)
        issue, = rows(out, "issues.jsonl")
        self.assertEqual(issue["code"], "invalid_source")
        record, = rows(out, "records.jsonl")
        self.assertFalse(record["ambiguous"])

    def test_duplicate_and_case_collision_survive(self):
        for name in ("one.csv", "two.csv"):
            (self.source / name).write_text("entity_id,note\nentity_id,note\nentity_id,note\nENTITY_ID,test\n")
        out = self.prepare()
        codes = [i["code"] for i in rows(out, "issues.jsonl")]
        self.assertCountEqual(codes, ["ambiguous_join", "ambiguous_join", "duplicate_row", "duplicate"])
        records = {r["entity_id"]: r for r in rows(out, "records.jsonl")}
        self.assertTrue(all(r["ambiguous"] for r in records.values()))
        self.assertEqual(len(records["entity_id"]["fields"]["note"]["evidence"]), 4)
        self.assertIn("Ambiguous identifiers: 2", (out / "report.md").read_text())

    def test_column_order_change_quarantines_whole_file(self):
        data = ("entity_id,status,note\nA,ready,first\nentity_id,status,note\n"
                "status,entity_id,note\nopen,B,last\n")
        (self.source / "joined.csv").write_text(data)
        (self.source / "keep.csv").write_text("entity_id,status\nC,ready\n")
        out = self.prepare(status=1)
        manifest = {m["filename"]: m for m in rows(out, "manifest.jsonl")}
        self.assertEqual(set(manifest), {"joined.csv", "keep.csv"})
        issue, = rows(out, "issues.jsonl")
        self.assertEqual((issue["code"], issue["severity"]), ("invalid_source", "error"))
        self.assertEqual(issue["source_ids"], [manifest["joined.csv"]["source_id"]])
        self.assertIn("record 4", issue["resolution"])
        kept, = rows(out, "records.jsonl")
        self.assertEqual(kept["entity_id"], "C")
        ledger = self.root / "ledger.jsonl"
        ledger.write_text(json.dumps(dict(entity_id="C", review_ref="SYNTHETIC",
                                          review_digest=kept["review_digest"])) + "\n")
        self.assertFalse(self.prepare("--review-ledger", str(ledger), output="blocked", status=2).exists())
        self.assertEqual((self.source / "joined.csv").read_text(), data)

    def test_swapped_columns_even_with_key_unchanged(self):
        (self.source / "joined.csv").write_text(
            'entity_id,status,note\nA,valid,"text\nentity_id,note,status"\n'
            'entity_id,"note","status"\nB,example,ready\n')
        out = self.prepare(status=1)
        self.assertEqual(rows(out, "records.jsonl"), [])
        issue, = rows(out, "issues.jsonl")
        self.assertEqual(issue["code"], "invalid_source")
        self.assertIn("record 3", issue["resolution"])

    def test_partial_label_overlap_is_data(self):
        (self.source / "partial.csv").write_text("entity_id,status,note\nstatus,entity_id,detail\n")
        (self.source / "labels.jsonl").write_text('{"entity_id":"note","note":"entity_id"}\n')
        out = self.prepare()
        self.assertEqual(rows(out, "issues.jsonl"), [])
        self.assertEqual([r["entity_id"] for r in rows(out, "records.jsonl")], ["note", "status"])


if __name__ == "__main__":
    unittest.main()
