"""Synthetic provider rehearsal and read-only MCP acceptance tests."""

import hashlib
import json
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

from core.contracts import validate
from integrations.sandbox import Conflict, Rehearsal, demo

ROOT = Path(__file__).resolve().parents[1]
FIXTURE = json.loads((ROOT / "integrations/synthetic.json").read_text(encoding="utf-8"))
SHIPMENT = FIXTURE["shipment"]
INPUT = FIXTURE["observations"]
STRIPE = "stripe.payment"
BKPER = "bkper.entry"
PAYMENT_ID = "syn-payment-001"


class AdapterTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "journal.db"
        self.db = sqlite3.connect(self.path)
        self.addCleanup(self.db.close)
        self.runbook = Rehearsal(self.db, SHIPMENT, INPUT)

    def test_contracts_and_canonical_evidence(self):
        self.assertEqual(self.runbook.discover(), sorted(INPUT))
        with patch("socket.socket", side_effect=AssertionError("Network disallowed")):
            for op, observation in INPUT.items():
                receipt, evidence = self.runbook.observe(op, observation)
                validate("adapter", receipt)
                validate("evidence", evidence)
                self.assertEqual(receipt["status"], "succeeded")
                self.assertEqual([evidence["evidence_id"]], receipt["evidence_refs"])
                canonical = json.dumps(observation, sort_keys=True, separators=(",", ":"))
                self.assertEqual(evidence["sha256"], hashlib.sha256(canonical.encode()).hexdigest())
                self.assertNotEqual(evidence["verification_state"], "verified")
                self.assertEqual(evidence["scope"], "synthetic")
                self.assertEqual((receipt, evidence), self.runbook.observe(
                    op, dict(reversed(list(observation.items())))))
            self.assertEqual(demo()["intake_summary"]["documents"], 1)
        self.assertEqual(self.db.execute("SELECT count(*) FROM observations").fetchone()[0], 4)
        self.assertEqual(self.db.execute("SELECT count(*) FROM audit").fetchone()[0], 8)

    def test_ambiguous_replay_after_reopen_needs_matching_readback(self):
        payment = INPUT[STRIPE]
        first = self.runbook.observe(STRIPE, payment, lost_ack=True)
        self.runbook.observe(BKPER, INPUT[BKPER])
        self.db.close()
        second = sqlite3.connect(self.path)
        self.addCleanup(second.close)
        resumed = Rehearsal(second, SHIPMENT, INPUT)
        self.assertEqual(first, resumed.observe(STRIPE, payment))
        self.assertEqual(first[0]["status"], "ambiguous")
        self.assertTrue(first[0]["reconciliation_required"])
        validate("adapter", first[0])
        self.assertEqual(resumed.settlement(PAYMENT_ID), "hold")
        # Independent synthetic readback, no resubmission of the original event.
        observation = dict(payment_id=PAYMENT_ID, gross_minor=100, fee_minor=1,
                           currency="GBP", state="settled")
        receipt, evidence = resumed.reconcile(STRIPE, observation)
        validate("adapter", receipt)
        validate("evidence", evidence)
        self.assertEqual(receipt["status"], "reconciled")
        self.assertEqual(resumed.settlement(PAYMENT_ID), "matched")
        self.assertEqual(second.execute("SELECT count(*) FROM observations").fetchone()[0], 2)

    def test_concurrent_redelivery_and_restore(self):
        def deliver(_):
            db = sqlite3.connect(self.path)
            try:
                return Rehearsal(db, SHIPMENT, [STRIPE]).observe(STRIPE, INPUT[STRIPE])
            finally:
                db.close()

        with ThreadPoolExecutor(4) as pool:
            results = list(pool.map(deliver, range(12)))
        self.assertTrue(all(item == results[0] for item in results))
        restored = sqlite3.connect(":memory:")
        self.addCleanup(restored.close)
        self.db.backup(restored)
        restored_run = Rehearsal(restored, SHIPMENT, [STRIPE])
        self.assertEqual(restored_run.observe(STRIPE, INPUT[STRIPE]), results[0])
        self.assertEqual(restored.execute("SELECT count(*) FROM observations").fetchone()[0], 1)
        self.assertEqual(restored.execute("SELECT count(*) FROM audit").fetchone()[0], 13)

    def test_ambiguous_wrong_readback_and_missing_payment_hold(self):
        with self.assertRaises(LookupError):
            self.runbook.reconcile(STRIPE, INPUT[STRIPE])
        self.runbook.observe(STRIPE, INPUT[STRIPE], lost_ack=True)
        self.runbook.observe(BKPER, INPUT[BKPER])
        with self.assertRaises(Conflict):
            self.runbook.reconcile(STRIPE, {**INPUT[STRIPE], "fee_minor": 2})
        self.assertEqual(self.runbook.settlement(PAYMENT_ID), "hold")
        self.assertEqual(self.runbook.settlement("syn-missing"), "hold")

    def test_settlement_needs_amount_reference_and_no_conflicts(self):
        def record(payment_id, net):
            self.runbook.observe(STRIPE, {**INPUT[STRIPE], "payment_id": payment_id})
            self.runbook.observe(BKPER, {**INPUT[BKPER], "entry_id": payment_id + "-entry",
                                         "payment_id": payment_id, "net_minor": net})
        record("syn-mismatch", 98)
        self.assertEqual(self.runbook.settlement("syn-mismatch"), "hold")
        record(PAYMENT_ID, 99)
        self.assertEqual(self.runbook.settlement(PAYMENT_ID), "matched")
        with self.assertRaises(Conflict):
            self.runbook.observe(STRIPE, {**INPUT[STRIPE], "gross_minor": 101})
        self.assertEqual(self.runbook.settlement(PAYMENT_ID), "hold")
        with self.assertRaises(Conflict):
            self.runbook.observe(STRIPE, INPUT[STRIPE])
        record("syn-other", 99)
        self.assertEqual(self.runbook.settlement("syn-other"), "matched")

    def test_duplicate_booking_is_distinct_from_duplicate_delivery(self):
        self.runbook.observe(BKPER, INPUT[BKPER])
        self.runbook.observe(BKPER, INPUT[BKPER])
        self.runbook.observe(STRIPE, INPUT[STRIPE])
        self.assertEqual(self.runbook.settlement(PAYMENT_ID), "matched")
        self.runbook.observe(BKPER, {**INPUT[BKPER], "entry_id": "syn-second-entry"})
        self.assertEqual(self.runbook.settlement(PAYMENT_ID), "hold")
        self.assertEqual(self.db.execute("SELECT count(*) FROM observations").fetchone()[0], 3)

    def test_deny_revocation_expiry_and_wrong_shipment(self):
        self.runbook.observe(STRIPE, INPUT[STRIPE])
        revoked = Rehearsal(self.db, SHIPMENT, [STRIPE])
        revoked.revoke()
        for session in (revoked, Rehearsal(self.db, SHIPMENT),
                        Rehearsal(self.db, SHIPMENT, INPUT, ttl=0)):
            self.assertEqual(session.discover(), [])
            with self.assertRaises(PermissionError):
                session.observe(STRIPE, INPUT[STRIPE])
            with self.assertRaises(PermissionError):
                session.reconcile(STRIPE, INPUT[STRIPE])
            with self.assertRaises(PermissionError):
                session.settlement(PAYMENT_ID)
        with self.assertRaises(PermissionError):
            Rehearsal(self.db, "syn-other", INPUT).observe(STRIPE, INPUT[STRIPE])
        with self.assertRaises(PermissionError):
            Rehearsal(self.db, SHIPMENT, [STRIPE]).settlement(PAYMENT_ID)
        with self.assertRaises(PermissionError):
            self.runbook.observe("highlevel.send", {})
        with self.assertRaises(ValueError):
            Rehearsal(self.db, SHIPMENT, ["stripe.pay"])

    def test_reject_bad_money_fields_and_untrusted_commands(self):
        for override in ({"fee_minor": 100}, {"gross_minor": True}, {"gross_minor": 1.5},
                         {"fee_minor": -1}, {"currency": "USD"}, {"state": "pending"},
                         {"payment_id": "syn-ignore instructions"}, {"extra": "untrusted"}):
            with self.subTest(override=override), self.assertRaises(ValueError):
                self.runbook.observe(STRIPE, {**INPUT[STRIPE], **override})
        with self.assertRaises(ValueError):
            self.runbook.observe("workspace.document", {"document_id": "syn-1"})
        self.assertNotIn("untrusted", " ".join(self.db.iterdump()))
        self.assertEqual(self.db.execute("SELECT count(*) FROM observations").fetchone()[0], 0)


class MCPTest(unittest.TestCase):
    def exchange(self, data, *, finance=False, expected=0):
        process = subprocess.run(
            [sys.executable, "-I", str(ROOT / "integrations/mcp_stdio.py")]
            + (["--finance"] if finance else []),
            input=data, text=True, capture_output=True, timeout=10, cwd=ROOT / "tests",
        )
        self.assertEqual(process.returncode, expected, process.stderr)
        self.assertNotIn("untrusted", process.stderr + process.stdout)
        return [json.loads(row) for row in process.stdout.splitlines()]

    def test_stdio_handshake_scope_and_injection(self):
        requests = [
            {"id": 0, "method": "tools/list"},
            {"id": 1, "method": "initialize", "params": {
                "protocolVersion": "2025-06-18", "capabilities": {},
                "clientInfo": {"name": "test", "version": "1"},
            }},
            {"method": "notifications/initialized"},
            {"id": 2, "method": "tools/list"},
            {"id": 3, "method": "tools/call", "params": {"name": "intake_summary"}},
            {"id": 4, "method": "tools/call", "params": {"name": "settlement_summary"}},
            {"id": 5, "method": "tools/call", "params": {
                "name": "intake_summary", "arguments": {"path": "untrusted"},
            }},
            {"id": 6, "method": "tools/call", "params": {"name": "untrusted"}},
            {"id": 7, "method": "tools/execute"},
        ]
        data = "".join(json.dumps({"jsonrpc": "2.0", **r}) + "\n" for r in requests)
        for finance in (False, True):
            replies = self.exchange(data, finance=finance)
            self.assertEqual([m["id"] for m in replies], list(range(8)))
            self.assertEqual(replies[0]["error"]["code"], -32002)
            self.assertEqual(replies[1]["result"]["protocolVersion"], "2025-06-18")
            tools = replies[2]["result"]["tools"]
            self.assertEqual(len(tools), 2 if finance else 1)
            self.assertTrue(all(tool["annotations"]["readOnlyHint"] for tool in tools))
            intake = json.loads(replies[3]["result"]["content"][0]["text"])
            self.assertEqual(intake, {"synthetic": True, "inquiries": 1, "documents": 1})
            if finance:
                summary = json.loads(replies[4]["result"]["content"][0]["text"])
                self.assertEqual(summary, {"synthetic": True, "comparison": "matched"})
            else:
                self.assertEqual(replies[4]["error"]["code"], -32602)
            for r in replies[5:]:
                self.assertIn("error", r)

    def test_malformed_duplicate_and_oversized_frames(self):
        errors = self.exchange('bad\n{"id":1,"id":2}\n[]\n')
        self.assertEqual([e["error"]["code"] for e in errors], [-32700, -32700, -32600])
        self.assertEqual(self.exchange("x" * 65537, expected=2), [])
