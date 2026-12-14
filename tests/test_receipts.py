"""Synthetic scheduler and journal snapshots. No production timer runs here."""
from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from tools.exchange import receipts


WORKER = "demo/worker"
SLOT = "2026-01-01T12:29:00Z"
DEADLINE = "2026-01-01T12:49:00Z"
NOW = datetime(2026, 1, 1, 12, 50, tzinfo=timezone.utc)
TOOL = Path(receipts.__file__)


class ReceiptTests(unittest.TestCase):
    def setUp(self):
        self.run = dict(worker=WORKER, trigger="scheduled", id="SYNTHETIC-ID",
                        scheduled_for=SLOT, started_at="2026-01-01T12:29:01+00:00",
                        completed_at="2026-01-01T12:31:00Z", recorded_status="completed")
        self.start = dict(v=1, kind="start", worker=WORKER, trigger="scheduled", slot=SLOT,
                          source="agent-reported", start="2026-01-01T12:29:02Z",
                          run_ref=sha256(b"SYNTHETIC-ID").hexdigest(), status="started")
        self.done = dict(self.start, kind="finish", finish="2026-01-01T12:30:00Z",
                         status="ok", head="a" * 40)
        self.set_result()
        self.runs = [self.run]
        self.rows = [self.start, self.done]

    def set_result(self, **changes):
        result = dict(disposition="café checked", changed_count=2, acknowledged=True,
                      duplicate_effects=False, check_id=123, issue3_comments=0)
        result.update(changes)
        self.done["result"] = result
        self.done["result_sha256"] = sha256(json.dumps(
            result, separators=(",", ":"), sort_keys=True, ensure_ascii=False
        ).encode("utf-8")).hexdigest()

    def check(self, now=NOW):
        return receipts.reconcile(self.runs, self.rows, WORKER, SLOT, DEADLINE, now)

    def test_match_or_idle_produces_only_sanitized_metadata(self):
        self.rows.insert(0, {"kind": "diagnostic", "slot": SLOT, "trigger": "diagnostic"})
        self.rows.append({"kind": "audit", "slot": SLOT, "status": "unverified"})
        for status in ("ok", "idle"):
            self.done["status"] = status
            if status == "idle":
                self.set_result(changed_count=0, acknowledged=False)
            reply = self.check()
            self.assertEqual(reply["status"], "matched")
            self.assertEqual(reply["result_sha256"], self.done["result_sha256"])
            self.assertEqual(reply["outcome"], status)
            self.assertNotIn("SYNTHETIC-ID", str(reply))
            self.assertNotIn("café", str(reply))

    def test_missing_either_side_or_unfinished_is_held(self):
        for runs, rows in (([], self.rows), (self.runs, []), (self.runs, [self.start]),
                           (self.runs, [self.done]), (self.runs, self.rows[::-1])):
            with self.assertRaises(receipts.Alert):
                receipts.reconcile(runs, rows, WORKER, SLOT, DEADLINE, NOW)

    def test_replay_across_slots_or_same_slot_is_held(self):
        for changed in (self.run, dict(self.run, scheduled_for="2026-01-01T11:29:00Z"),
                        dict(self.run, id="another"), dict(self.run, scheduled_for=SLOT[:-1]+".00Z")):
            self.runs.append(changed)
            with self.assertRaises(receipts.Alert):
                self.check()
            self.runs.pop()
        for changed in (self.start, self.done, dict(self.done, slot="2026-01-01T11:29:00Z"),
                        dict(self.start, run_ref="b" * 64), dict(self.done, slot=SLOT[:-1]+".00Z"),
                        dict(self.done, kind="unknown")):
            self.rows.append(changed)
            with self.assertRaises(receipts.Alert):
                self.check()
            self.rows.pop()

    def test_scheduler_errors_and_unrelated_invocations(self):
        for change in ({"worker": "other"}, {"id": ""}, {"id": "another"},
                       {"trigger": "manual"}, {"trigger": "pull_request"},
                       {"scheduled_for": "2026-01-01T11:29:00Z"},
                       {"recorded_status": "in_progress"}, {"recorded_status": "failed"},
                       {"recorded_status": "no_update"}, {"completed_at": None}):
            self.runs = [dict(self.run, **change)]
            with self.subTest(change=change), self.assertRaises(receipts.Alert):
                self.check()

    def test_ambiguous_worker_evidence(self):
        for idx, edits in ((0, [{"v": True}, {"kind": "finish"}, {"status": "ok"},
                                {"source": "verified"}, {"trigger": "interactive"},
                                {"finish": self.done["finish"]},
                                {"start": "2026-01-01T12:29:04Z"}, {"run_ref": None}]),
                           (1, [{"status": "failed"}, {"status": "blocked"}, {"worker": "other"},
                                {"run_ref": None}, {"trigger": "diagnostic"}, {"head": "main"},
                                {"head": "0" * 40}, {"result_sha256": "b" * 64},
                                {"result": {}, "result_sha256": sha256(b"{}").hexdigest()}])):
            for change in edits:
                self.rows = [self.start, self.done]
                self.rows[idx] = dict(self.rows[idx], **change)
                with self.subTest(change=change), self.assertRaises(receipts.Alert):
                    self.check()

    def test_rehashed_contradictions_do_not_establish_reconciliation(self):
        for change in ({"disposition": " "}, {"disposition": None}, {"changed_count": -1},
                       {"changed_count": True}, {"changed_count": 0}, {"acknowledged": 1},
                       {"acknowledged": False}, {"duplicate_effects": True},
                       {"duplicate_effects": 0}, {"duplicate_effects": None},
                       {"check_id": False}, {"issue3_comments": -1}, {"unreconciled": True}):
            self.set_result(**change)
            with self.subTest(change=change), self.assertRaises(receipts.Alert):
                self.check()
        self.set_result()
        self.done["status"] = "idle"
        with self.assertRaises(receipts.Alert):
            self.check()
        self.set_result(changed_count=0, acknowledged=False)
        self.done["status"] = "ok"
        self.assertEqual(self.check()["outcome"], "ok")

    def test_bounds_do_not_allow_future_or_late_completions(self):
        with self.assertRaises(receipts.Alert):
            self.check(NOW.replace(minute=30))
        for change in ({"started_at": "2026-01-01T12:28:59Z"},
                       {"started_at": "2026-01-01T12:29:03Z"},
                       {"completed_at": "2026-01-01T12:29:59Z"},
                       {"completed_at": "2026-01-01T12:49:00.000001Z"}):
            self.runs = [dict(self.run, **change)]
            with self.assertRaises(receipts.Alert):
                self.check()
        self.runs = [self.run]
        for stamp in (self.start["start"], "2026-01-01T12:29:01Z", "2026-01-01T12:30:00",
                      "2026-01-01T12:30:00.0000001Z", "2026-01-01X12:30:00Z"):
            self.done["finish"] = stamp
            with self.subTest(stamp=stamp), self.assertRaises(receipts.Alert):
                self.check()

    def test_isolated_cli_fails_closed_and_redacts_bad_inputs(self):
        with tempfile.TemporaryDirectory() as root:
            scheduler = Path(root) / "scheduler"
            journal = Path(root) / "journal"
            args = [sys.executable, "-I", "-S", str(TOOL), "--scheduler", str(scheduler),
                    "--journal", str(journal), "--worker", WORKER, "--slot", SLOT,
                    "--deadline", DEADLINE]

            def invoke(expected):
                proc = subprocess.run(args, capture_output=True, timeout=5)
                self.assertEqual(proc.returncode, expected)
                self.assertEqual(proc.stderr, b"")
                self.assertNotIn(b"SYNTHETIC-ID", proc.stdout)
                return json.loads(proc.stdout)

            scheduler.write_text(json.dumps(self.run))
            rows = "\n".join(map(json.dumps, self.rows))
            self.assertEqual(invoke(1)["status"], "alert")
            journal.write_text(rows)
            self.assertEqual(invoke(0)["status"], "matched")
            for bad in (b"", b"\xff", b"[]", b'{"x":"SYNTHETIC-ID","x":2}',
                        b'{"x":NaN}', b'{"x":'):
                journal.write_bytes(rows.encode() + b"\n" + bad + b"\n" if bad else bad)
                self.assertIn("reason", invoke(1))
            journal.unlink()
            journal.hardlink_to(scheduler)
            self.assertEqual(invoke(1)["status"], "alert")
