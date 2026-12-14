"""Offline compatibility and misuse tests for the public wire contracts."""

import hashlib
import io
import json
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

from jsonschema import Draft202012Validator

from core.contracts import KINDS, SCHEMAS, ContractError, validate, validate_shipment
from core.contracts.__main__ import main

BASE = Path(__file__).resolve().parents[1] / "core/contracts/v0.1.0"
FIXTURES = BASE / "fixtures"


def fixture(kind):
    return json.loads((FIXTURES / f"{kind}.json").read_text("utf-8"))


def contract_digest():
    digest = hashlib.sha256()
    for path in sorted(BASE.rglob("*.json")):
        obj = json.loads(path.read_text("utf-8"))
        digest.update(json.dumps([path.relative_to(BASE).as_posix(), obj],
                                 sort_keys=True).encode())
    return digest.hexdigest()


class ContractTests(unittest.TestCase):
    def invalid(self, kind, **fields):
        with self.subTest(kind=kind, fields=list(fields)):
            with self.assertRaises(ContractError):
                validate(kind, {**fixture(kind), **fields})

    def test_pinned_contracts(self):
        # New wire formats must ship beside this one, preserving the snapshot.
        self.assertEqual(contract_digest(), "d6ed2d3324f89dd8e2af9fb8157a24b0d51504989e73a136ad4ac8f8b69df9a0")

    def test_all_schemas_and_fixtures(self):
        self.assertEqual(SCHEMAS.resolve(), BASE)
        self.assertEqual(set(KINDS), {p.stem for p in FIXTURES.glob("*.json")})
        for kind in KINDS:
            with self.subTest(kind=kind):
                schema = json.loads((BASE / f"{kind}.schema.json").read_text("utf-8"))
                Draft202012Validator.check_schema(schema)
                record = fixture(kind)
                validate(kind, record)
                for field in record:
                    with self.subTest(missing=field), self.assertRaises(ContractError):
                        validate(kind, {k: v for k, v in record.items() if k != field})
                self.invalid(kind, schema_version="0.2.0")
                self.invalid(kind, unexpected="untrusted content")
                for other in set(KINDS) - {kind}:
                    with self.assertRaises(ContractError):
                        validate(other, record)

    def test_evidence_matches_source_and_shipment(self):
        evidence = fixture("evidence")
        shipment = fixture("shipment")
        validate_shipment(shipment, [evidence])
        self.assertEqual(evidence["scope"], "synthetic")
        self.assertEqual(evidence["verification_state"], "verified")
        self.assertEqual(shipment["document_refs"], [evidence["source_ref"]])
        self.assertEqual(evidence["field_path"], "line:2/shipment_id")
        source = (FIXTURES / "syn-invoice-001.txt").read_bytes()
        self.assertEqual(hashlib.sha256(source).hexdigest(), evidence["sha256"])
        self.assertEqual(source.decode().splitlines()[1], "shipment_id=" + shipment["shipment_id"])

    def test_broken_evidence_graph(self):
        shipment = fixture("shipment")
        evidence = fixture("evidence")
        for items in ([], [evidence, evidence], [dict(evidence, evidence_id="other")]):
            with self.assertRaises(ContractError):
                validate_shipment(shipment, items)
        second = dict(evidence, evidence_id="other", scope="private")
        with self.assertRaises(ContractError):
            validate_shipment(dict(shipment, evidence_refs=["other", evidence["evidence_id"]]),
                              [evidence, second])
        self.invalid("shipment", document_refs=["same", "same"])
        self.invalid("shipment", evidence_refs=[])
        self.invalid("shipment", shipment_id="syn-001\n")
        self.invalid("evidence", sha256="a" * 63)
        self.invalid("evidence", verification_state="assumed")

    def test_evidenced_deadline_and_calendar(self):
        shipment = fixture("shipment")
        deadline = dict(kind="collection", due_at="2028-02-29T00:00:00Z",
                        evidence_ref=shipment["evidence_refs"][0])
        validate("shipment", dict(shipment, deadlines=[deadline]))
        self.invalid("shipment", deadlines=[dict(deadline, evidence_ref="unknown")])
        for timestamp in ("2027-02-29T00:00:00Z", "2028-01-01T00:00:00",
                          "2028-01-01T00:00:00+01:00", "2028-01-01T24:00:00Z"):
            self.invalid("shipment", deadlines=[dict(deadline, due_at=timestamp)])
            self.invalid("evidence", observed_at=timestamp)

    def test_capability_limits_and_exception(self):
        for limit in ("external_writes", "spend_minor_units"):
            self.invalid("capability", limits={**fixture("capability")["limits"], limit: 1})
        self.invalid("capability", input_schema="../shipment.schema.json")
        self.invalid("capability", failure_modes=[])
        self.invalid("exception", recovery_attempts=-1)
        self.invalid("exception", next_action="   ")

    def test_adapter_reconciliation(self):
        receipt = fixture("adapter")
        self.invalid("adapter", operation="unexpected")
        self.invalid("adapter", mode="live")
        self.invalid("adapter", status="ambiguous")
        self.invalid("adapter", reconciliation_required=True)
        self.invalid("adapter", idempotency_key="")
        self.invalid("adapter", evidence_refs=[])
        self.invalid("adapter", input_validated=False)
        validate("adapter", dict(receipt, status="ambiguous", reconciliation_required=True))
        validate("adapter", dict(receipt, status="reconciled"))
        validate("adapter", dict(receipt, status="denied", input_validated=False, evidence_refs=[]))

    def test_release_identity_and_versions(self):
        self.invalid("release", commit="main")
        self.invalid("release", test_evidence=[])
        self.invalid("release", compatible_schemas=["latest"])
        for version in ("0.1", "v0.1.0", "0.1.0-01", "1.0.0-", "0.01.0", "latest"):
            self.invalid("release", version=version)
        validate("release", dict(fixture("release"), version="1.2.3-rc.0+build.01"))

    def test_cli_rejects_ambiguous_or_malformed_json_privately(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "opaque.json"
            good = json.dumps(fixture("shipment"))
            with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()) as err:
                path.write_text(good)
                self.assertEqual(main(["shipment", str(path)]), 0)
                self.assertEqual(main(["../shipment", str(path)]), 1)
                for data in ('{"status":"sensitive",' + good[1:],
                             '{"extra":NaN}', "sensitive", " " * 1_048_576 + good):
                    path.write_text(data)
                    self.assertEqual(main(["shipment", str(path)]), 1)
                self.assertNotIn("sensitive", err.getvalue())
                self.assertNotIn(str(path), err.getvalue())
