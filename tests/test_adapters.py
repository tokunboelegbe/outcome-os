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

from core.contracts import SCHEMAS, validate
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

    def test_distinct_fixture_bytes_have_distinct_source_ids(self):
        fixture = (SCHEMAS / "fixtures/evidence.json").read_text(encoding="utf-8")
        shared = json.loads(fixture)
        document = INPUT["workspace.document"]
        self.assertEqual(document["sha256"], hashlib.sha256(b"synthetic").hexdigest())
        self.assertNotEqual(document["sha256"], shared["sha256"])
        self.assertNotEqual(document["document_id"], shared["source_ref"])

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

    def test_duplicate_booking_in_other_shipment_holds_both(self):
        self.runbook.observe(STRIPE, INPUT[STRIPE])
        self.runbook.observe(BKPER, INPUT[BKPER])
        self.assertEqual(self.runbook.settlement(PAYMENT_ID), "matched")
        other = Rehearsal(self.db, "syn-other", INPUT)
        self.assertEqual(other.settlement(PAYMENT_ID), "hold")
        other.observe(BKPER, {**INPUT[BKPER], "entry_id": "syn-another-posting"})
        self.assertEqual(other.settlement(PAYMENT_ID), "hold")
        self.assertEqual(self.runbook.settlement(PAYMENT_ID), "hold")

    def test_invalid_updates_quarantine_owned_observations_across_restarts(self):
        for i, (op, change) in enumerate((
                (STRIPE, {"currency": "USD"}), (STRIPE, {"state": "pending"}),
                (BKPER, {"net_minor": -1}), (BKPER, {"net_minor": False}))):
            with self.subTest(change=change):
                payment = "syn-payment-" + str(i)
                records = {
                    STRIPE: dict(INPUT[STRIPE], payment_id=payment),
                    BKPER: dict(INPUT[BKPER], payment_id=payment, entry_id=f"syn-entry-{i}"),
                }
                for name, data in records.items():
                    self.runbook.observe(name, data)
                self.assertEqual(self.runbook.settlement(payment), "matched")
                invalid = {**records[op], **change}
                other = Rehearsal(self.db, "syn-other", INPUT)
                with self.assertRaises(ValueError):
                    other.observe(op, invalid)
                self.assertEqual(self.runbook.settlement(payment), "matched")
                submit = self.runbook.reconcile if i % 2 else self.runbook.observe
                with self.assertRaises(ValueError):
                    submit(op, invalid)
                restored = sqlite3.connect(self.path)
                self.addCleanup(restored.close)
                resumed = Rehearsal(restored, SHIPMENT, INPUT)
                self.assertEqual(resumed.settlement(payment), "hold")
                with self.assertRaises(Conflict):
                    resumed.observe(op, records[op])

    def matched_pair(self, run, payment):
        run.observe(STRIPE, dict(INPUT[STRIPE], payment_id=payment))
        entry = dict(INPUT[BKPER], entry_id=payment + "-entry", payment_id=payment)
        run.observe(BKPER, entry)
        self.assertEqual(run.settlement(payment), "matched")
        return entry

    def test_conflicting_targets_survive_restore_without_holding_unrelated_pairs(self):
        for i, (known, malformed, error) in enumerate([
            (True, False, Conflict), (True, True, ValueError),
            (False, True, ValueError), (False, False, LookupError),
        ]):
            with self.subTest(known=known, malformed=malformed):
                a, b, c = (f"syn-{i}-{name}" for name in "abc")
                first = self.matched_pair(self.runbook, a)
                self.matched_pair(self.runbook, b)
                self.matched_pair(self.runbook, c)
                correction = dict(first, payment_id=b)
                if not known:
                    correction["entry_id"] = f"syn-new-{i}"
                if malformed:
                    correction["net_minor"] = -1
                submit = self.runbook.observe if i % 2 == 0 else self.runbook.reconcile
                with self.assertRaises(error):
                    submit(BKPER, correction)
                copy = sqlite3.connect(":memory:")
                self.addCleanup(copy.close)
                self.db.backup(copy)
                restored = Rehearsal(copy, SHIPMENT, INPUT)
                for run in (self.runbook, restored):
                    self.assertEqual(run.settlement(a), "hold" if known else "matched")
                    self.assertEqual(run.settlement(b), "hold")
                    self.assertEqual(run.settlement(c), "matched")

    def test_disputes_are_confined_to_granted_shipment_and_operation(self):
        foreign = Rehearsal(self.db, "syn-foreign", INPUT)
        first = self.matched_pair(self.runbook, "syn-a")
        self.matched_pair(foreign, "syn-b")
        self.matched_pair(self.runbook, "syn-c")
        with self.assertRaises(Conflict):
            self.runbook.observe(BKPER, dict(first, payment_id="syn-b"))
        self.assertEqual(self.runbook.settlement("syn-a"), "hold")
        self.assertEqual(foreign.settlement("syn-b"), "matched")
        malformed = dict(first, entry_id="syn-new", net_minor=-1, payment_id="syn-c")
        denied = Rehearsal(self.db, SHIPMENT, [STRIPE])
        with self.assertRaises(PermissionError):
            denied.observe(BKPER, malformed)
        with self.assertRaises(ValueError):
            self.runbook.observe("workspace.document", malformed)
        with self.assertRaises(ValueError):
            foreign.observe(BKPER, malformed)
        self.assertEqual(self.runbook.settlement("syn-c"), "matched")

    def test_rejected_posting_before_valid_pair_cannot_be_erased_by_redelivery(self):
        # A known payment reference is enough to hold, even without a usable entry ID.
        invalid = {"payment_id": PAYMENT_ID, "net_minor": "untrusted"}
        for _ in range(2):
            with self.assertRaises(ValueError):
                self.runbook.observe(BKPER, invalid)
        self.runbook.observe(STRIPE, INPUT[STRIPE])
        self.runbook.observe(BKPER, INPUT[BKPER])
        self.assertEqual(self.runbook.settlement(PAYMENT_ID), "hold")
        self.assertNotIn("untrusted", " ".join(self.db.iterdump()))

    def test_no_autocommit(self):
        settings = [{"isolation_level": None}]
        if hasattr(sqlite3, "LEGACY_TRANSACTION_CONTROL"):
            settings.append({"autocommit": True})
        for kwargs in settings:
            with self.subTest(settings=kwargs):
                db = sqlite3.connect(":memory:", **kwargs)
                self.addCleanup(db.close)
                with self.assertRaises(ValueError):
                    Rehearsal(db, SHIPMENT, INPUT)
                self.assertEqual(db.execute("SELECT count(*) FROM sqlite_master").fetchone()[0], 0)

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

    def test_initialization_requires_valid_client_and_notification(self):
        params = {"protocolVersion": "2025-06-18", "capabilities": {}}
        requests = [
            {"id": i, "method": "initialize", "params": {**params, "clientInfo": client}}
            for i, client in enumerate((
                {}, {"name": "test", "version": 1}, {"name": " ", "version": "1"},
                {"name": "test", "version": "1"},
            ))
        ] + [
            {"method": "notifications/initialized", "params": "untrusted"},
            {"id": 4, "method": "tools/list"},
            {"method": "notifications/initialized", "params": {"_meta": 123}},
            {"id": 5, "method": "tools/list"},
            {"method": "notifications/initialized", "params": {}},
            {"id": 6, "method": "tools/list"},
        ]
        data = "".join(json.dumps({"jsonrpc": "2.0", **r}) + "\n" for r in requests)
        responses = self.exchange(data)
        self.assertEqual([r["id"] for r in responses], list(range(7)))
        self.assertEqual([r["error"]["code"] for r in responses[:3]], [-32602] * 3)
        self.assertIn("result", responses[3])
        self.assertEqual([r["error"]["code"] for r in responses[4:6]], [-32002] * 2)
        self.assertIn("result", responses[6])

    def test_single_page_tool_list_rejects_invalid_cursors_and_extra_fields(self):
        requests = [
            {"id": 0, "method": "initialize", "params": {
                "protocolVersion": "2025-06-18", "capabilities": {},
                "clientInfo": {"name": "test", "version": "1"},
            }},
            {"method": "notifications/initialized"},
        ]
        invalid = [{"cursor": 42}, {"cursor": None}, {"cursor": "untrusted"}, {"extra": 1}]
        requests.extend({"id": i, "method": "tools/list", "params": params}
                        for i, params in enumerate(invalid + [{"_meta": {}}], 1))
        data = "".join(json.dumps({"jsonrpc": "2.0", **r}) + "\n" for r in requests)
        responses = self.exchange(data)
        for response in responses[1:-1]:
            self.assertEqual(response.get("error", {}).get("code"), -32602)
        self.assertEqual(len(responses), len(invalid) + 2)
        self.assertNotIn("nextCursor", responses[-1]["result"])
        self.assertEqual(len(responses[-1]["result"]["tools"]), 1)

    def test_malformed_duplicate_and_oversized_frames(self):
        errors = self.exchange('bad\n{"id":1,"id":2}\n[]\n')
        self.assertEqual([e["error"]["code"] for e in errors], [-32700, -32700, -32600])
        self.assertEqual(self.exchange("x" * 65537, expected=2), [])
