"""Subprocess acceptance tests. All inputs are invented and stay in temporary directories."""
import calendar
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time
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

    def test_manifest_times_match_filesystem_through_utc_rollover(self):
        # Check what this filesystem actually recorded, including on coarse volumes.
        stamps = (0, 1, 1_000, 946684799_999999999, 951868800_123456789,
                  1735689599_999999999, 1735689600_000000000, 1735689600_000000001)
        for i, stamp in enumerate(stamps):
            path = self.root / f"case-{i}.csv"
            path.write_text(f"entity_id,name\nA{i},Test\n")
            os.utime(path, ns=(stamp, stamp))
        before = {p.name: p.stat().st_mtime_ns for p in self.root.iterdir()}
        self.invoke()
        manifest = rows(self.out / "manifest.jsonl")
        self.assertEqual({r["filename"]: r["modified_ns"] for r in manifest}, before)
        for row in manifest:
            with self.subTest(source=row["filename"]):
                text = row["modified_utc"]
                self.assertRegex(text, r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d{1,9})?\+00:00$")
                utc, _, fraction = text.removesuffix("+00:00").partition(".")
                epoch = calendar.timegm(time.strptime(utc, "%Y-%m-%dT%H:%M:%S"))
                self.assertEqual(epoch * 1_000_000_000 + int(fraction.ljust(9, "0")),
                                 before[row["filename"]])
        self.assertEqual({p.name: p.stat().st_mtime_ns for p in self.root.iterdir()}, before)

    def test_replay_preserves_prior_manifest_when_only_time_changes(self):
        path = self.root / "sample.csv"
        path.write_text("entity_id,name\nS,Test\n")
        boundary = 1735689600_000000000
        os.utime(path, ns=(boundary, boundary))
        first = path.stat().st_mtime_ns
        self.invoke()
        outputs = snapshot(self.out)
        original = snapshot(self.root)
        os.utime(path, ns=(boundary + 1, boundary + 1))
        if path.stat().st_mtime_ns == first:
            os.utime(path, ns=(boundary + 2_000_000_000,) * 2)
        self.assertNotEqual(first, path.stat().st_mtime_ns)
        self.invoke(status=2)
        self.assertEqual(snapshot(self.out), outputs)
        self.assertEqual(snapshot(self.root), original)
        new = self.base / "fresh"
        self.invoke(output=new)
        prior, = rows(self.out / "manifest.jsonl")
        current, = rows(new / "manifest.jsonl")
        self.assertEqual(prior["source_id"], current["source_id"])
        self.assertNotEqual(prior["modified_utc"], current["modified_utc"])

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
        # A read-only installation must still let us tamper with the scratch copy.
        for original in SAMPLE.iterdir():
            shutil.copyfile(original, self.root / original.name)
        self.assertEqual(snapshot(self.root), snapshot(SAMPLE))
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

    def test_search_only_ancestors_do_not_require_a_directory_listing(self):
        gate = self.base / "restricted"
        inner = gate / "second"
        source, runs = inner / "approved", inner / "runs"
        shutil.copytree(SAMPLE, source)
        runs.mkdir()
        for original in source.iterdir():
            original.chmod(0o400)
        self.addCleanup(source.chmod, 0o700)
        self.addCleanup(inner.chmod, 0o700)
        self.addCleanup(gate.chmod, 0o700)
        source.chmod(0o500)
        inner.chmod(0o100)
        gate.chmod(0o100)
        self.assertEqual(snapshot(source), snapshot(SAMPLE))
        dest = runs / "sample"
        self.invoke(root=source, scope="synthetic", output=dest)
        first = snapshot(dest)
        self.assertEqual(len(first), 5)
        self.invoke(root=source, scope="synthetic", output=dest)
        self.assertEqual(first, snapshot(dest))
        self.assertEqual(snapshot(source), snapshot(SAMPLE))
        self.assertEqual([d.stat().st_mode & 0o777 for d in (gate, inner, source)],
                         [0o100, 0o100, 0o500])
        alias = self.base / "alias"
        alias.symlink_to(gate, target_is_directory=True)
        self.invoke(root=alias / "second/approved", scope="synthetic", status=2)
        self.invoke(root=source, authorize=inner, scope="synthetic", status=2)
        self.assertFalse(self.out.exists())

    def test_refused_staging_leaves_no_empty_directories(self):
        for mask in (0o477, 0o577, 0o777):
            with self.subTest(mask=oct(mask)):
                parent = self.base / f"runs-{mask:o}"
                prior = parent / ".historical-prior"
                prior.mkdir(parents=True)
                args = [sys.executable, "-I", "-S", str(SKILL / "scripts/prepare.py"),
                        "--source", str(SAMPLE), "--authorize", str(SAMPLE),
                        "--scope", "synthetic", "--output", str(parent / "trial")]
                run = subprocess.run(args, cwd=self.base, umask=mask, timeout=15,
                                     capture_output=True, text=True)
                self.assertEqual(run.returncode, 2, run.stderr)
                self.assertIn("Refused.", run.stderr)
                self.assertEqual(list(parent.iterdir()), [prior])

    def test_inaccessible_paths_leave_no_partial_export(self):
        gate = self.base / "restricted"
        source = gate / "approved"
        shutil.copytree(SAMPLE, source)
        leaf = source / "update.jsonl"
        before = snapshot(source)
        for item, mode in ((gate, 0o400), (source, 0o100), (leaf, 0o000)):
            with self.subTest(mode=mode):
                original = item.stat().st_mode & 0o777
                item.chmod(mode)
                try:
                    self.assertFalse(os.access(item, os.X_OK if item == gate else os.R_OK),
                                     "Permission not denied. Run tests as an unprivileged Linux user.")
                    self.invoke(root=source, scope="synthetic", status=2)
                    self.assertFalse(self.out.exists())
                    self.assertEqual(list(self.base.glob(".historical-*")), [])
                finally:
                    item.chmod(original)
                self.assertEqual(snapshot(source), before)

    def test_known_ledger_file_does_not_require_listing_other_decisions(self):
        (self.root / "input.csv").write_text("entity_id,name\nSYNTHETIC-A,Example\n")
        self.invoke()
        protected = self.base / "decisions"
        protected.mkdir()
        decision = self.ledger(rows(self.out / "records.jsonl")[0]).rename(protected / "only.jsonl")
        self.addCleanup(protected.chmod, 0o700)
        protected.chmod(0o100)
        reviewed = self.base / "reviewed"
        self.invoke("--review-ledger", decision, output=reviewed)
        exported = rows(reviewed / "evaluations/private.jsonl")
        self.assertEqual([r["entity_id"] for r in exported], ["SYNTHETIC-A"])
        alias = self.base / "ledger-alias"
        alias.symlink_to(protected, target_is_directory=True)
        self.invoke("--review-ledger", alias / decision.name, output=self.base / "bad", status=2)
        self.assertFalse((self.base / "bad").exists())

    def test_ledger_requires_a_file_path_before_normalization(self):
        (self.root / "input.csv").write_text("entity_id,name\nSYNTHETIC-A,Example\n")
        self.invoke()
        ledger = self.ledger(rows(self.out / "records.jsonl")[0])
        before = ledger.read_bytes()
        for suffix in ("/", "/.", "/./", "//.", "//"):
            with self.subTest(suffix=suffix):
                raw = str(ledger) + suffix
                with self.assertRaises(NotADirectoryError):
                    os.stat(raw)
                output = self.base / "invalid"
                self.invoke("--review-ledger", raw, output=output, status=2)
                self.assertFalse(output.exists())
                self.assertEqual(ledger.read_bytes(), before)

    def test_options_are_single_use_except_require(self):
        (self.root / "example.csv").write_text("entity_id,name\nA,Fixture\n")
        other = self.base / "other"
        baseline = snapshot(self.root)
        for args in (("--source", self.root), ("--authorize=" + str(self.root),),
                     ("--output", other), ("--output=" + str(self.out),),
                     ("--scope=private",), ("--profile", "generic", "--profile=generic")):
            with self.subTest(args=args):
                self.invoke(*args, status=2)
                self.assertFalse(self.out.exists() or other.exists())
                self.assertEqual(snapshot(self.root), baseline)
        self.invoke("--require", "one", "--require=two")
        self.assertEqual({issue["field"] for issue in rows(self.out / "issues.jsonl")},
                         {"one", "two"})

    def test_empty_arguments_never_select_the_current_directory(self):
        (self.root / "example.csv").write_text("entity_id,name\nA,Fixture\n")
        for paths in (("--source", "", "--authorize", "."),
                      ("--source=.", "--authorize="),
                      ("--source=", "--authorize="),
                      ("--source", " ", "--authorize", " ")):
            with self.subTest(paths=paths):
                command = [sys.executable, "-I", "-S", str(SKILL / "scripts/prepare.py"),
                           "--scope", "private", "--output", str(self.out), *paths]
                proc = subprocess.run(command, cwd=self.root, capture_output=True, timeout=10)
                self.assertEqual(proc.returncode, 2)
                self.assertFalse(self.out.exists())

    def test_bad_arguments_never_echo_data_or_report_success(self):
        marker = "SENSITIVE_TEST_SENTINEL"
        for args in (("--profile", marker), ("--unexpected=" + marker,), (marker,),
                     ("--help",), ("-hh",), ("--version",)):
            with self.subTest(args=args):
                self.invoke(*args, status=2)
        self.invoke(scope=marker, status=2)
        self.assertFalse(self.out.exists())
        for flag in ("--help", "-h", "--version"):
            proc = subprocess.run([sys.executable, "-I", "-S", str(SKILL / "scripts/prepare.py"),
                                   flag], capture_output=True, timeout=10)
            self.assertEqual(proc.returncode, 0)
            self.assertIn(b"0.1.0" if flag == "--version" else b"--authorize", proc.stdout)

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

    def test_non_json_blank_line_quarantines_the_whole_source(self):
        (self.root / "ok.csv").write_bytes(b"entity_id,status\nA,open\n")
        broken = self.root / "invalid.jsonl"
        row = b'{"entity_id":"B","status":"SENSITIVE_TEST_SENTINEL"}\n'
        for i, marker in enumerate(("\v", "\f", "\x1c", "\x1d", "\x1e", "\x1f",
                                    "\x85", "\u00a0", "\u2003", "\u2028", "\u2029")):
            with self.subTest(codepoint=ord(marker)):
                broken.write_bytes(row + b" \t" + marker.encode() + b"\r\n" + row)
                before = snapshot(self.root)
                out = self.base / f"partial-{i}"
                self.invoke(output=out, status=1)
                self.assertEqual(snapshot(self.root), before)
                self.assertEqual([r["entity_id"] for r in rows(out / "records.jsonl")], ["A"])
                issue, = rows(out / "issues.jsonl")
                self.assertEqual(issue["code"], "invalid_source")
                sources = {r["source_id"]: r["reference"] for r in rows(out / "manifest.jsonl")}
                self.assertEqual([sources[x] for x in issue["source_ids"]], [broken.name])
                self.assertEqual(rows(out / "evaluations/private.jsonl"), [])

    def test_non_json_blank_line_refuses_the_entire_review_ledger(self):
        (self.root / "ok.csv").write_bytes(b"entity_id,status\nA,open\n")
        self.invoke()
        ledger = self.ledger(rows(self.out / "records.jsonl")[0])
        decision = ledger.read_bytes()
        for i, marker in enumerate(("\v", "\x1e", "\x85", "\u00a0", "\u2003", "\u2029")):
            with self.subTest(codepoint=ord(marker)):
                invalid = decision + b"\n \t" + marker.encode()
                ledger.write_bytes(invalid)
                out = self.base / f"refused-{i}"
                self.invoke("--review-ledger", ledger, output=out, status=2)
                self.assertEqual(ledger.read_bytes(), invalid)
                self.assertFalse(out.exists())

    def test_json_blank_lines_preserve_physical_rows_and_string_content(self):
        content = 'left\u2028right'
        row = json.dumps(dict(entity_id="A", status=content), ensure_ascii=False).encode()
        (self.root / "rows.jsonl").write_bytes(b"\xef\xbb\xbf \t\r\n\n" + row + b"\r\n\t ")
        self.invoke()
        record, = rows(self.out / "records.jsonl")
        field = record["fields"]["status"]
        self.assertEqual(field["value"], content)
        self.assertEqual(field["evidence"][0]["row"], 3)
        ledger = self.ledger(record)
        ledger.write_bytes(b" \r\n\t\n" + ledger.read_bytes() + b"\r\n ")
        out = self.base / "reviewed"
        self.invoke("--review-ledger", ledger, output=out)
        case, = rows(out / "evaluations/private.jsonl")
        self.assertEqual(case["expected"], {"status": content})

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
        self.invoke("--review-ledger", ledger, "--review-ledger=" + str(ledger),
                    output=reviewed, status=2)
        self.assertFalse(reviewed.exists())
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

    def test_hidden_exports_cannot_remove_a_conflict(self):
        (self.root / "ordinary.csv").write_bytes(b"entity_id,status\nA,first\nB,first\n")
        sub = self.root / ".archive"
        sub.mkdir()
        (sub / "..CsV").write_bytes(b"entity_id,status\nA,second\n")
        (sub / "...JSONL").write_bytes(b'{"entity_id":"B","status":"second"}\n')
        before = snapshot(self.root)
        self.invoke()
        self.invoke()
        self.assertEqual(snapshot(self.root), before)
        records = rows(self.out / "records.jsonl")
        self.assertEqual([r["entity_id"] for r in records], ["A", "B"])
        self.assertEqual([r["code"] for r in rows(self.out / "issues.jsonl")],
                         ["conflict", "conflict"])
        for record in records:
            field = record["fields"]["status"]
            self.assertEqual((field["state"], field["value"]), ("conflicting", None))
            self.assertEqual(sorted(e["value"] for e in field["evidence"]), ["first", "second"])
            refused = self.base / "reviewed"
            self.invoke("--review-ledger", self.ledger(record), output=refused, status=2)
            self.assertFalse(refused.exists())

    def test_extension_uses_the_last_dot_with_a_nonempty_prefix(self):
        files = {".csv": None, ".jsonl": None, "note.csv.": None, "update.jsonl.txt": None,
                 "plaincsv": None, ".hidden.csv": "text/csv", "..PdF": "application/pdf",
                 "...eml": "message/rfc822", "report.csv.JsOnL": "application/x-ndjson"}
        data = {"text/csv": b"entity_id,status\nA,first\n",
                "application/x-ndjson": b'{"entity_id":"B","status":"second"}\n'}
        for name, kind in files.items():
            (self.root / name).write_bytes(data.get(kind, name.encode()))
        self.invoke()
        self.assertEqual({r["reference"]: r["mime_type"] for r in rows(self.out / "manifest.jsonl")},
                         {k: v or "application/octet-stream" for k, v in files.items()})
        self.assertEqual([r["code"] for r in rows(self.out / "issues.jsonl")],
                         ["inventory_only"] * 7)

    def test_malformed_hidden_export_blocks_review(self):
        (self.root / "ordinary.csv").write_bytes(b"entity_id,status\nA,first\n")
        (self.root / "..jsonl").write_bytes(b'{"entity_id":"A","status":"other"}\ninvalid\n')
        self.invoke(status=1)
        self.assertEqual([r["code"] for r in rows(self.out / "issues.jsonl")], ["invalid_source"])
        record, = rows(self.out / "records.jsonl")
        self.assertEqual(len(record["fields"]["status"]["evidence"]), 1)
        refused = self.base / "reviewed"
        self.invoke("--review-ledger", self.ledger(record), output=refused, status=2)
        self.assertFalse(refused.exists())

    def test_field_boundary_conflicts_retain_distinct_observations(self):
        # All four information separators are absent from Unicode White_Space.
        left, right = self.root / "a.csv", self.root / "b.jsonl"
        left.write_bytes(b"entity_id,status\nDEMO,complete\n")
        for n in range(28, 32):
            for side in ("prefix", "suffix"):
                with self.subTest(marker=n, side=side):
                    observed = chr(n) + "complete" if side == "prefix" else "complete" + chr(n)
                    right.write_text(json.dumps(dict(entity_id="DEMO", status=" " + observed + "\t")) + "\n")
                    prior = snapshot(self.root)
                    out = self.base / f"trial-{n}-{side}"
                    self.invoke(output=out)
                    r, = rows(out / "records.jsonl")
                    field = r["fields"]["status"]
                    self.assertEqual(field["state"], "conflicting")
                    self.assertIsNone(field["value"])
                    self.assertEqual([e["value"] for e in field["evidence"]], ["complete", observed])
                    self.assertEqual([e["row"] for e in field["evidence"]], [2, 1])
                    issue, = rows(out / "issues.jsonl")
                    self.assertEqual(issue["code"], "conflict")
                    self.assertEqual(set(issue["source_ids"]), {e["source_id"] for e in field["evidence"]})
                    refused = self.base / f"review-{n}-{side}"
                    self.invoke("--review-ledger", self.ledger(r), output=refused, status=2)
                    self.assertFalse(refused.exists())
                    self.assertEqual(prior, snapshot(self.root))

    def test_field_boundary_separators_do_not_create_duplicate_rows(self):
        (self.root / "sample.csv").write_bytes(b'entity_id,status\nA,done\nA,"\x1ddone"\n')
        self.invoke()
        self.assertEqual([i["code"] for i in rows(self.out / "issues.jsonl")], ["conflict"])
        record, = rows(self.out / "records.jsonl")
        evidence = record["fields"]["status"]["evidence"]
        self.assertEqual([(e["row"], e["value"]) for e in evidence], [(2, "done"), (3, "\x1ddone")])

    def test_field_boundary_marker_only_cells_stay_missing(self):
        (self.root / "sample.jsonl").write_text(json.dumps(
            dict(entity_id="A", note="\x1c \t\x1d\u2028\x1e\x1f", stage=" x\x1fy ")) + "\n")
        self.invoke()
        record, = rows(self.out / "records.jsonl")
        self.assertIsNone(record["fields"]["note"]["value"])
        self.assertEqual(record["fields"]["note"]["state"], "unknown")
        self.assertEqual(record["fields"]["stage"]["value"], "x\x1fy")
        self.assertEqual([i["code"] for i in rows(self.out / "issues.jsonl")], ["missing"])
        self.invoke("--review-ledger", self.ledger(record), output=self.base / "refused", status=2)
        self.assertFalse((self.base / "refused").exists())

    def test_field_boundary_ordinary_padding_preserves_exact_identifier(self):
        padding = "\t\n\v\f\r \x85\xa0\u1680\u2000\u2001\u2002\u2003\u2004\u2005\u2006" \
                  "\u2007\u2008\u2009\u200a\u2028\u2029\u202f\u205f\u3000"
        batch = [dict(entity_id=f"X{n:03}", amount=ch + "001" + ch) for n, ch in enumerate(padding)]
        (self.root / "sample.jsonl").write_text("".join(json.dumps(r) + "\n" for r in batch))
        self.invoke()
        data = rows(self.out / "records.jsonl")
        self.assertEqual([r["entity_id"] for r in data], [r["entity_id"] for r in batch])
        self.assertTrue(all(r["fields"]["amount"]["value"] == "001" for r in data))
        self.assertEqual(rows(self.out / "issues.jsonl"), [])

    def test_repeated_rows_are_retained_and_flagged(self):
        (self.root / "test.csv").write_text("entity_id,name\nEX1,Test\nEX1, Test  \n")
        self.invoke()
        self.assertEqual(rows(self.out / "issues.jsonl")[0]["code"], "duplicate_row")
        record = rows(self.out / "records.jsonl")[0]
        self.assertEqual(len(record["fields"]["name"]["evidence"]), 2)

    def test_observed_limit_refuses_the_whole_export_in_either_order(self):
        # Each file is valid. At the limit all 500 contradictions must survive.
        header = "entity_id,status," + ",".join(f"c{i}" for i in range(49)) + "\n"

        def body(value):
            return header + "".join(f"S{i},{value}" + ",x" * 49 + "\n" for i in range(500))

        (self.root / "a.csv").write_text(body("alpha"))
        (self.root / "b.csv").write_text(body("beta"))
        original = snapshot(self.root)
        self.invoke()
        expected = snapshot(self.out)
        records = rows(self.out / "records.jsonl")
        self.assertEqual(len(records), 500)
        for record in records:
            status = record["fields"]["status"]
            self.assertEqual(status["state"], "conflicting")
            self.assertIsNone(status["value"])
            self.assertEqual({e["value"] for e in status["evidence"]}, {"alpha", "beta"})
        for name in ("0.jsonl", "z.jsonl"):
            extra = self.root / name
            extra.write_text('{"entity_id":"S0","status":"alpha"}\n')
            before = snapshot(self.root)
            target = self.base / ("run-" + name)
            self.invoke(output=target, status=2)
            self.assertFalse(target.exists())
            self.invoke(status=2)
            self.assertEqual(snapshot(self.out), expected)
            self.assertEqual(snapshot(self.root), before)
            extra.unlink()
        self.assertEqual(original, snapshot(self.root))
        fresh = self.base / "fresh"
        self.invoke(output=fresh)
        self.assertEqual(snapshot(fresh), expected)

    def test_malformed_suffix_quarantines_only_that_source_near_the_limit(self):
        # The prefix would exceed the remaining budget, but the file is invalid.
        header = "entity_id," + ",".join(f"c{i}" for i in range(50)) + "\n"
        good = header + "".join(f"S{i}" + ",x" * 50 + "\n" for i in range(501))
        (self.root / "b.csv").write_text(good)
        for name in ("a.csv", "z.csv"):
            bad = self.root / name
            bad.write_text(good + "incomplete\n")
            dest = self.base / name
            self.invoke(output=dest, status=1)
            issue, = rows(dest / "issues.jsonl")
            self.assertEqual(issue["code"], "invalid_source")
            names = {i["source_id"]: i["filename"] for i in rows(dest / "manifest.jsonl")}
            self.assertEqual([names[i] for i in issue["source_ids"]], [name])
            self.assertEqual(len(rows(dest / "records.jsonl")), 501)
            bad.unlink()

    def test_bound_missing_field_expansion(self):
        (self.root / "input.csv").write_text("entity_id,x\n" + "".join(f"E{i},ok\n" for i in range(5001)))
        self.invoke(*(a for i in range(10) for a in ("--require", f"test_{i}")), status=2)
        self.assertFalse(self.out.exists())

    def test_csv_quoted_note_cannot_supply_an_unrelated_status(self):
        # Leading padding makes this an unquoted field. The two commas
        # inside the apparent note otherwise produce a plausible row width.
        (self.root / "bad.csv").write_bytes(
            b'entity_id,note,status,tail\r\nEARLY,ok,ok,ok\r\nA, "note,ready,end"\r\n')
        (self.root / "ok.csv").write_bytes(
            b'entity_id,note,status,tail\r\nB,"note,ready,end",,\r\n')
        before = snapshot(self.root)
        self.invoke(status=1)
        self.assertEqual(before, snapshot(self.root))
        records = rows(self.out / "records.jsonl")
        self.assertEqual([r["entity_id"] for r in records], ["B"])
        fields = records[0]["fields"]
        self.assertEqual(fields["note"]["value"], "note,ready,end")
        self.assertIsNone(fields["status"]["value"])
        self.assertIsNone(fields["tail"]["value"])
        sources = {m["reference"]: m["source_id"] for m in rows(self.out / "manifest.jsonl")}
        errors = [i for i in rows(self.out / "issues.jsonl") if i["code"] == "invalid_source"]
        self.assertEqual([i["source_ids"] for i in errors], [[sources["bad.csv"]]])
        self.assertIn("PARTIAL", (self.out / "report.md").read_text())

    def test_csv_unquoted_quotes_quarantine_each_source(self):
        for n, cell in enumerate([b'a"b', b'a""b', b'a"', b'\t"x"', b'x""""', b' "x"']):
            (self.root / f"{n}.csv").write_bytes(b"entity_id,note\nA," + cell)
        self.invoke(status=1)
        self.assertEqual(rows(self.out / "records.jsonl"), [])
        self.assertEqual([i["code"] for i in rows(self.out / "issues.jsonl")],
                         ["invalid_source"] * 6)

    def test_csv_doubled_quotes_and_multiline_logical_row_numbers(self):
        (self.root / "ok.csv").write_bytes(
            b'\xef\xbb\xbf"entity_id","note"\r\nA,"line 1, ""yes""\r\nline 2"\r'
            b'B,""""\nC,""\r\nD,"""a""""b"""')
        self.invoke()
        cells = [r["fields"]["note"] for r in rows(self.out / "records.jsonl")]
        self.assertEqual([c["value"] for c in cells], ['line 1, "yes"\r\nline 2', '"', None, '"a""b"'])
        self.assertEqual([c["evidence"][0]["row"] for c in cells], [2, 3, 4, 5])
        self.assertEqual([i["code"] for i in rows(self.out / "issues.jsonl")], ["missing"])

    def test_csv_malformed_quote_blocks_review_of_otherwise_valid_batch(self):
        (self.root / "ok.csv").write_bytes(b"entity_id,note\nA,one\n")
        self.invoke()
        ledger = self.ledger(rows(self.out / "records.jsonl")[0])
        (self.root / "broken.csv").write_bytes(b'entity_id,note\nB,one"two\n')
        target = self.base / "must-not-export"
        self.invoke("--review-ledger", ledger, output=target, status=2)
        self.assertFalse(target.exists())


class BoundedInput(unittest.TestCase):
    def setUp(self):
        import runpy
        self.impl = runpy.run_path(str(SKILL / "scripts/prepare.py"))

    def test_small_input_reads_one_extra_byte_instead_of_the_batch_budget(self):
        from contextlib import contextmanager
        from unittest.mock import Mock, patch
        original = os.fdopen
        reads = []

        @contextmanager
        def observed(*args, **kwargs):
            with original(*args, **kwargs) as stream:
                probe = Mock(wraps=stream)
                yield probe
                reads.append(probe.read.call_args.args[0])

        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "tiny.csv"
            fd = os.open(folder, os.O_DIRECTORY | os.O_RDONLY)
            try:
                with patch.object(os, "fdopen", observed):
                    for data in (b"", b"entity_id,note\nA,one\n"):
                        path.write_bytes(data)
                        result, info = self.impl["read_file"](fd, path.name, self.impl["MAX_BYTES"])
                        self.assertEqual(result, data)
                        self.assertEqual(reads[-1], info.st_size + 1)
            finally:
                os.close(fd)

    def test_overwide_csv_stops_before_row_materialization(self):
        from unittest.mock import patch
        import csv
        original = csv.reader
        passed = []

        def watched(lines):
            for line in lines:
                passed.append(len(line))
                yield line

        header = b"entity_id,note\n"
        with patch.object(csv, "reader", lambda lines, **kw: original(watched(lines), **kw)):
            with self.assertRaises(ValueError):
                list(self.impl["rows"](header + b"A," + b"," * 2000, "text/csv"))
        self.assertEqual(passed, [len(header)])

    def test_overwide_json_stops_before_object_materialization(self):
        from unittest.mock import patch
        row = {"entity_id": "A", **{f"a{i}": "x" for i in range(100)}}
        data = json.dumps(row).encode()
        with patch.object(json, "loads", side_effect=AssertionError("decoded too early")):
            with self.assertRaises(ValueError):
                list(self.impl["rows"](data, "application/x-ndjson"))

    def test_memory_failure_cannot_report_a_partial_export(self):
        from contextlib import redirect_stderr
        from io import StringIO
        from unittest.mock import patch
        with tempfile.TemporaryDirectory() as folder:
            source, target = Path(folder) / "input", Path(folder) / "result"
            source.mkdir()
            argv = ["prepare.py", "--source", str(source), "--authorize", str(source),
                    "--scope", "private", "--output", str(target)]
            err = StringIO()
            with patch.object(sys, "argv", argv), patch.object(os, "scandir", side_effect=MemoryError):
                with redirect_stderr(err):
                    self.assertEqual(self.impl["main"](), 2)
            self.assertIn("Refused.", err.getvalue())
            self.assertFalse(target.exists())


if __name__ == "__main__":
    unittest.main()
