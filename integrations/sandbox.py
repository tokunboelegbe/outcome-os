"""Offline rehearsal of deduplication, evidence and settlement matching.

Only synthetic observations are supported. Grants belong to trusted test code.
No provider client, credential, messaging or money movement exists here.
"""

import hashlib
import json
import re
import sqlite3
import time
from datetime import datetime, timezone
from pathlib import Path


# Normalized synthetic inputs. One settlement per payment, in GBP only.
_IDENTITY = {
    "workspace.document": "document_id",
    "highlevel.inquiry": "inquiry_id",
    "stripe.payment": "payment_id",
    "bkper.entry": "entry_id",
}
_FIELDS = {
    "workspace.document": {"document_id": "id", "sha256": "hash"},
    "highlevel.inquiry": {"inquiry_id": "id", "channel": ("web", "whatsapp", "email")},
    "stripe.payment": {
        "payment_id": "id", "gross_minor": "positive", "fee_minor": "nonnegative",
        "currency": ("GBP",), "state": ("settled",),
    },
    "bkper.entry": {
        "entry_id": "id", "payment_id": "id", "net_minor": "positive",
        "currency": ("GBP",),
        "state": ("posted",),
    },
}
VERSION = "0.1.0"


def _id(value):
    return type(value) is str and re.fullmatch(r"syn-[a-z0-9-]{1,60}", value)


def _check(operation, payload):
    fields = _FIELDS[operation]
    if type(payload) is not dict or payload.keys() != fields.keys():
        raise ValueError("Unexpected fields")
    for field, kind in fields.items():
        value = payload[field]
        if kind == "id":
            valid = _id(value)
        elif kind == "hash":
            valid = type(value) is str and re.fullmatch("[a-f0-9]{64}", value)
        elif kind in ("positive", "nonnegative"):
            valid = type(value) is int and int(kind == "positive") <= value <= 10**12
        else:
            valid = type(value) is str and value in kind
        if not valid:
            raise ValueError("Invalid observation")
    if operation == "stripe.payment" and payload["fee_minor"] >= payload["gross_minor"]:
        raise ValueError("Requires positive net")


def _canonical(data):
    return json.dumps(data, separators=(",", ":"), sort_keys=True)


def _digest(content):
    return hashlib.sha256(content.encode("ascii")).hexdigest()


def _now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


class Conflict(ValueError):
    """A known object has a different payload or ownership. Isolate and inspect."""


class Rehearsal:
    """Local synthetic test harness. The caller owns one SQLite connection."""

    def __init__(self, db, shipment, operations=(), *, ttl=300):
        if not _id(shipment):
            raise ValueError("Synthetic shipment required")
        self._allowed = frozenset(operations)
        if not self._allowed <= _FIELDS.keys() or type(ttl) is not int or not 0 <= ttl <= 3600:
            raise ValueError("Invalid grant")
        self._until = time.monotonic() + ttl
        self._shipment = shipment
        self._db = db
        if (db.in_transaction or db.isolation_level is None
                or getattr(db, "autocommit", False) is True):
            raise ValueError("Provide an idle connection with transactions enabled")
        db.executescript("""
            CREATE TABLE IF NOT EXISTS observations(
              key TEXT PRIMARY KEY, shipment TEXT, operation TEXT, payload TEXT,
              observed TEXT, status TEXT, payment_id TEXT, disputed INTEGER DEFAULT 0);
            CREATE INDEX IF NOT EXISTS settlement_refs ON observations(shipment, payment_id);
            CREATE INDEX IF NOT EXISTS posting_refs ON observations(payment_id, operation);
            CREATE TABLE IF NOT EXISTS settlement_holds(
              reference TEXT NOT NULL PRIMARY KEY, observed TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS audit(
              sequence INTEGER PRIMARY KEY, at TEXT, decision TEXT, key TEXT);
        """)

    def discover(self):
        return sorted(self._allowed) if time.monotonic() < self._until else []

    def revoke(self):
        self._until = 0
        self._audit("revoked")

    def _audit(self, decision, key=None):
        with self._db:
            self._db.execute("INSERT INTO audit(at,decision,key) VALUES (?,?,?)",
                             (_now(), decision, key))

    def _require(self, operation):
        if operation not in self.discover():
            self._audit("denied")
            raise PermissionError("Operation outside active grant")

    def observe(self, operation, payload, *, lost_ack=False):
        """Record once. A simulated lost acknowledgement requires readback."""
        return self._record(operation, payload, lost_ack=lost_ack, readback=False)

    def reconcile(self, operation, observation):
        """Require exact object and value equality before clearing ambiguity."""
        return self._record(operation, observation, lost_ack=False, readback=True)

    def _reference(self, payment_id):
        return _digest(_canonical([self._shipment, payment_id]))

    def _quarantine(self, operation, payload):
        """Under the caller's write lock and grant, hold both sides of a dispute."""
        if type(payload) is not dict:
            return
        # The original link is immutable. Dispute its observation only if owned.
        object_id = payload.get(_IDENTITY[operation])
        if _id(object_id):
            self._db.execute(
                "UPDATE observations SET disputed=1 WHERE shipment=? AND key=?",
                (self._shipment, f"{operation}:{object_id}"),
            )
        # A new or retargeted entry may name a different payment. Persist a
        # scoped reference even if the matching pair has not arrived yet.
        payment = payload.get("payment_id")
        if operation in ("stripe.payment", "bkper.entry") and _id(payment):
            self._db.execute(
                "INSERT INTO settlement_holds VALUES (?,?) ON CONFLICT(reference) DO NOTHING",
                (self._reference(payment), _now()),
            )

    def _record(self, operation, payload, *, lost_ack, readback):
        self._require(operation)
        if type(payload) is dict:
            payload = payload.copy()
        try:
            _check(operation, payload)
        except ValueError:
            with self._db:
                self._db.execute("BEGIN IMMEDIATE")
                self._require(operation)
                self._quarantine(operation, payload)
                self._db.execute("INSERT INTO audit(at,decision) VALUES (?, 'invalid')", (_now(),))
            raise
        # Key on the provider's immutable object, never a delivery event ID.
        object_id = payload[_IDENTITY[operation]]
        key = f"{operation}:{object_id}"
        body = _canonical(payload)
        db = self._db
        with db:
            db.execute("BEGIN IMMEDIATE")
            self._require(operation)
            row = db.execute(
                "SELECT shipment,payload,observed,status,disputed FROM observations WHERE key=?",
                (key,),
            ).fetchone()
            if not row and readback:
                # An unmatched readback cannot confirm the submitted reference.
                self._quarantine(operation, payload)
                decision = "unknown"
            elif not row:
                timestamp = _now()
                status = "ambiguous" if lost_ack else "succeeded"
                db.execute("INSERT INTO observations VALUES (?,?,?,?,?,?,?,0)",
                           (key, self._shipment, operation, body, timestamp,
                            status, payload.get("payment_id")))
                decision = status
            else:
                owner, original, timestamp, status, disputed = row
                if owner != self._shipment:
                    decision = "denied"
                elif disputed or original != body:
                    self._quarantine(operation, payload)
                    decision = "conflict"
                elif readback and status == "ambiguous":
                    status = decision = "reconciled"
                    db.execute("UPDATE observations SET status=? WHERE key=?", (status, key))
                else:
                    decision = "replay"
            db.execute("INSERT INTO audit(at,decision,key) VALUES (?,?,?)",
                       (_now(), decision, key if decision != "denied" else None))
        if decision == "unknown":
            raise LookupError("Unknown observation")
        if decision == "denied":
            raise PermissionError("Outside shipment grant")
        if decision == "conflict":
            raise Conflict("Disputed input quarantined")
        evidence_id = "syn-evidence-" + _digest(key + ":" + status + ":" + body)
        receipt = dict(
            schema_version=VERSION, adapter_id=operation.split(".")[0],
            supported_operations=[operation], auth_flow="mock", mode="sandbox",
            operation=operation, input_validated=True, idempotency_key=key, status=status,
            reconciliation_required=status == "ambiguous", evidence_refs=[evidence_id],
        )
        evidence = dict(
            schema_version=VERSION, evidence_id=evidence_id, scope="synthetic",
            source_ref=key, sha256=_digest(body), observed_at=timestamp,
            field_path="/" + _IDENTITY[operation],
            verification_state="unknown" if status == "ambiguous" else "inferred",
        )
        return receipt, evidence

    def settlement(self, payment_id):
        """Compare two observations. Matching alone never proves payment."""
        for op in ("stripe.payment", "bkper.entry"):
            self._require(op)
        if not _id(payment_id):
            raise ValueError("Synthetic payment ID required")
        # Require one posting across this organization's journal. Perform the
        # check and scoped read in the same snapshot. No foreign rows escape.
        rows = self._db.execute(
            "SELECT operation,payload,status,disputed FROM observations "
            "WHERE shipment=? AND payment_id=? AND "
            "NOT EXISTS (SELECT 1 FROM settlement_holds WHERE reference=?) AND "
            "(SELECT count(*) FROM observations WHERE payment_id=? AND operation='bkper.entry')=1",
            (self._shipment, payment_id, self._reference(payment_id), payment_id),
        ).fetchall()
        if len(rows) != 2 or any(
            status not in ("succeeded", "reconciled") or disputed
            for _, _, status, disputed in rows
        ):
            return "hold"
        observations = {op: json.loads(body) for op, body, _, _ in rows}
        if observations.keys() != {"stripe.payment", "bkper.entry"}:
            return "hold"
        charge, entry = observations["stripe.payment"], observations["bkper.entry"]
        if (charge["currency"] == entry["currency"] and
                charge["payment_id"] == entry["payment_id"] == payment_id and
                charge["gross_minor"] - charge["fee_minor"] == entry["net_minor"]):
            return "matched"
        return "hold"


def demo():
    """Return low-disclosure projections from a fresh, trusted synthetic fixture."""
    fixture = json.loads(Path(__file__).with_name("synthetic.json").read_text(encoding="utf-8"))
    db = sqlite3.connect(":memory:")
    try:
        run = Rehearsal(db, fixture["shipment"], _FIELDS)
        for op, payload in fixture["observations"].items():
            run.observe(op, payload)
        status = run.settlement(fixture["observations"]["stripe.payment"]["payment_id"])
        counts = dict(db.execute("SELECT operation, count(*) FROM observations "
                                 "WHERE status='succeeded' GROUP BY operation"))
        return {
            "intake_summary": {
                "synthetic": True,
                "documents": counts.get("workspace.document", 0),
                "inquiries": counts.get("highlevel.inquiry", 0),
            },
            "settlement_summary": {"synthetic": True, "comparison": status},
        }
    finally:
        db.close()


if __name__ == "__main__":
    print(_canonical(demo()))
