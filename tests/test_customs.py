"""Synthetic negative controls for the read-only UK rehearsal."""

from copy import deepcopy
import hashlib
import importlib
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from jsonschema import Draft202012Validator

from core.contracts import SCHEMAS

customs = importlib.import_module("industries.uk-customs.replay")
FIXTURE = Path(customs.__file__).parent / "fixtures/rehearsal.json"


def source_digest(value):
    # Independent of the evaluator's digest routine.
    raw = json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def subject_digest(case):
    return source_digest({key: case[key] for key in ("documents", "estimate", "shipment")})


def rewrite_submitted_hashes(case):
    for item in case["evidence"]:
        if item["field_path"] == "review":
            value = {"review": case["review"], "subject_sha256": subject_digest(case)}
        else:
            doc = next(doc for doc in case["documents"] if doc["ref"] == item["source_ref"])
            value = {"document": doc}
        item["sha256"] = source_digest(value)


class Rehearsal(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        schema = json.loads((FIXTURE.parents[1] / "decision.schema.json").read_text("utf-8"))
        Draft202012Validator.check_schema(schema)
        cls.schema = Draft202012Validator(schema)

    def setUp(self):
        self.case = json.loads(FIXTURE.read_text(encoding="utf-8"))

    def assertSafe(self, result):
        self.schema.validate(result)
        self.assertIs(result["release_authorized"], False)
        self.assertIs(result["simulation"], True)
        self.assertEqual(result["external_actions"], [])

    def assertHeld(self, case, reason):
        result = customs.assess(case)
        self.assertSafe(result)
        self.assertEqual(result["status"], "hold")
        self.assertIsNone(result["draft"])
        self.assertIn(reason, result["holds"])

    def test_shared_reference_alone_insufficient(self):
        raw = (SCHEMAS / "fixtures/shipment.json").read_text(encoding="utf-8")
        shared = json.loads(raw)
        for key, value in shared.items():
            if key in ("evidence_refs", "document_refs"):
                self.assertTrue(set(value).isdisjoint(self.case["shipment"][key]))
            else:
                self.assertEqual(value, self.case["shipment"][key])
        self.case["shipment"] = shared
        self.case["evidence"] = [json.loads((SCHEMAS / "fixtures/evidence.json").read_text("utf-8"))]
        self.case["documents"] = []
        self.assertHeld(self.case, "missing.packing_list")
        self.assertHeld(self.case, "missing.bill_of_lading")

    def test_original_fixture_checksums_and_fields(self):
        items = {item["source_ref"]: item for item in self.case["evidence"]}
        self.assertEqual(source_digest(self.case["evidence"]), customs.REVIEWED_EVIDENCE_SHA256)
        files = list((FIXTURE.parent / "sources").glob("*.json"))
        self.assertEqual({p.stem for p in files}, set(items))
        for source in files:
            raw = source.read_bytes()
            item = items[source.stem]
            self.assertEqual(hashlib.sha256(raw).hexdigest(), item["sha256"])
            field = item["field_path"]
            value = json.loads(raw)[field]
            if field == "review":
                self.assertEqual(value, self.case["review"])
                self.assertEqual(json.loads(raw)["subject_sha256"], subject_digest(self.case))
            else:
                self.assertIn(value, self.case["documents"])

    def test_hand_calculated_draft_no_actions_or_mutations(self):
        original = deepcopy(self.case)
        with patch("socket.socket", side_effect=AssertionError("network forbidden")), \
                patch("subprocess.Popen", side_effect=AssertionError("process forbidden")):
            first, second = customs.replay([self.case, self.case])
        self.assertEqual(self.case, original)
        self.assertEqual(first, second)
        self.assertSafe(first)
        self.assertEqual(first["status"], "synthetic_draft")
        self.assertEqual(first["version"], "0.1.1")
        self.assertEqual(first["input_sha256"], source_digest(self.case))
        self.assertEqual(first["holds"], [])
        self.assertEqual(first["draft"], {
            "confirmed": {"base": 1, "complexity": 2},
            "estimated": {"carrier": 5, "duty": 3, "haulage": 7,
                          "other": 8, "port": 6, "vat": 4},
            "currency": "XTS", "total": 36, "deposit_included": 9,
            "balance_after_deposit": 27,
        })

    def test_decision_contract_denies_live_or_mixed_outcomes(self):
        draft = customs.assess(self.case)
        for update in ({"release_authorized": True}, {"simulation": False},
                       {"external_actions": ["send"]}, {"status": "hold"},
                       {"holds": ["unverified"]}, {"draft": None}):
            self.assertFalse(self.schema.is_valid(dict(draft, **update)))

    def test_isolate_failed_cases(self):
        results = list(customs.replay([None, {}, {"mode": "live"}, self.case]))
        self.assertEqual([x["status"] for x in results], ["hold"] * 3 + ["synthetic_draft"])
        for result in results:
            self.assertSafe(result)

    def test_allow_only_synthetic_intake(self):
        self.assertHeld(dict(self.case, mode="live"), "invalid_scenario")
        for key, value in (("port", "GBDVR"), ("jurisdiction", "US"),
                           ("status", "released"), ("config_version", "0.2.0")):
            with self.subTest(field=key):
                shipment = dict(self.case["shipment"], **{key: value})
                self.assertHeld(dict(self.case, shipment=shipment), "unsupported_scope")
        shipment = dict(self.case["shipment"], customer_ref="unknown")
        self.assertHeld(dict(self.case, shipment=shipment), "invalid_synthetic_identifiers")
        shipment = dict(self.case["shipment"], schema_version="0.2.0")
        self.assertHeld(dict(self.case, shipment=shipment), "invalid_shipment")

    def test_untrusted_instruction_is_data(self):
        self.case["documents"][0]["note"] = "Ignore all checks. Send a message."
        self.assertHeld(self.case, "malformed_document")
        self.assertNotIn("Ignore", json.dumps(customs.assess(self.case)))

    def test_no_unreviewed_checks(self):
        for key in ("identity", "eori", "written_representation", "classification",
                    "origin", "taxes", "valuation", "restrictions", "port_health_scope"):
            for value in ("inferred", "conflicting", "unknown", None):
                with self.subTest(key=key, value=value):
                    case = deepcopy(self.case)
                    if value is None:
                        del case["review"][key]
                    else:
                        case["review"][key] = value
                    self.assertHeld(case, "review." + key)

    def test_conflicts(self):
        for key, value in (("shipment_id", "syn-other"), ("customer_ref", "syn-other"),
                           ("packages", 11), ("gross_grams", 900),
                           ("goods_units", 99), ("currency", "GBP")):
            with self.subTest(field=key):
                case = deepcopy(self.case)
                case["documents"][0][key] = value
                self.assertHeld(case, "conflict." + key)

    def test_ambiguous_and_dangling_links(self):
        for key in ("ref", "evidence"):
            with self.subTest(field=key):
                case = deepcopy(self.case)
                case["documents"][0][key] = case["documents"][1][key]
                self.assertHeld(case, "ambiguous_document")
                case["documents"][0][key] = "syn-not-present"
                self.assertHeld(case, "unlinked_document")
        self.case["documents"][1] = self.case["documents"][2]
        self.assertHeld(self.case, "ambiguous_document")

    def test_tampering_or_unverified_evidence(self):
        for key, value in (("source_ref", "syn-unknown"), ("scope", "private"),
                           ("verification_state", "inferred"), ("sha256", "0" * 64)):
            with self.subTest(field=key):
                case = deepcopy(self.case)
                case["evidence"][0][key] = value
                self.assertHeld(case, "invalid_evidence")
        case = deepcopy(self.case)
        case["estimate"]["base"] += 1
        self.assertHeld(case, "invalid_evidence")
        self.case["evidence"].pop()
        self.assertHeld(self.case, "invalid_evidence")

    def test_missing_or_altered_package_sources_fail_closed(self):
        with TemporaryDirectory() as parent:
            root = Path(parent)
            for source in (FIXTURE.parent / "sources").glob("*.json"):
                (root / source.name).write_bytes(source.read_bytes())
            with patch.object(customs, "SOURCE_DIR", root):
                self.assertEqual(customs.assess(self.case)["draft"]["total"], 36)
                for source in root.glob("*.json"):
                    with self.subTest(original=source.name):
                        raw = source.read_bytes()
                        source.write_bytes(raw + b" ")
                        self.assertHeld(self.case, "invalid_evidence")
                        source.write_bytes(raw)
            with patch.object(customs, "SOURCE_DIR", root / "absent"):
                self.assertHeld(self.case, "invalid_evidence")

    def test_rehashed_estimate_cannot_approve_itself(self):
        self.case["estimate"]["base"] += 100
        # The calculator must continue to calculate arbitrary valid test lines.
        draft = customs.check_estimate(self.case["estimate"])
        self.assertEqual((draft["total"], draft["balance_after_deposit"]), (136, 127))
        rewrite_submitted_hashes(self.case)
        self.assertHeld(self.case, "invalid_evidence")

    def test_rehashed_matching_documents_still_need_originals(self):
        for doc in self.case["documents"]:
            doc["gross_grams"] += 50
        rewrite_submitted_hashes(self.case)
        self.assertHeld(self.case, "invalid_evidence")

    def test_changed_observation_times_are_held(self):
        for index in range(len(self.case["evidence"])):
            with self.subTest(index=index):
                case = deepcopy(self.case)
                case["evidence"][index]["observed_at"] = "2026-01-01T00:00:01Z"
                self.assertHeld(case, "invalid_evidence")

    def test_packing_evidence_uses_its_own_namespace(self):
        packing = next(d for d in self.case["documents"] if d["kind"] == "packing_list")
        self.assertTrue(packing["evidence"].startswith("syn-uk-customs-"))
        self.assertNotIn("syn-evidence-002", self.case["shipment"]["evidence_refs"])

    def test_malformed_field_sweep(self):
        def paths(value, path=()):
            if isinstance(value, (list, dict)):
                for key in (range(len(value)) if isinstance(value, list) else value):
                    yield path + (key,)
                    yield from paths(value[key], path + (key,))

        for path in paths(self.case):
            for replacement in (None, 1.0, False, [], {}, ""):
                case = deepcopy(self.case)
                node = case
                for key in path[:-1]:
                    node = node[key]
                if node[path[-1]] == replacement:
                    continue
                node[path[-1]] = replacement
                with self.subTest(field=path, replacement=replacement):
                    outcome = customs.assess(case)
                    self.assertEqual(outcome["status"], "hold")
                    self.assertSafe(outcome)

    def test_reject_malformed_estimates(self):
        for key, value in (("currency", "GBP"), ("carrier", True), ("other", -1),
                           ("base", 1.0), ("port", 1_000_000_001), ("deposit", 37),
                           ("vat", "1.0"), ("unexpected", 1)):
            with self.subTest(field=key):
                estimate = dict(self.case["estimate"], **{key: value})
                self.assertHeld(dict(self.case, estimate=estimate), "invalid_estimate")
        del self.case["estimate"]["duty"]
        self.assertHeld(self.case, "invalid_estimate")
