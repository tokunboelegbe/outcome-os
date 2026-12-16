"""Pure, local GB sea-freight evidence checks. Every outcome prohibits real actions."""

import hashlib
import json
from pathlib import Path

from core.contracts import ContractError, validate, validate_shipment

VERSION = "0.1.1"
CONFIG_VERSION = "0.1.0"
# Trust the reviewed package revision separately from any submitted case.
# This pin binds the ordered evidence records, timestamps and source digests.
REVIEWED_EVIDENCE_SHA256 = "43849b046841107e2fc8cc495294f0a93196f3f2a18e242d616cc685b8081bfc"
SOURCE_DIR = Path(__file__).with_name("fixtures") / "sources"
ORIGINALS = {"syn-packing-002", "syn-invoice-002", "syn-bill-001", "syn-review-source-002"}
REQUIRED = {"invoice", "packing_list", "bill_of_lading"}
COMMON = {"kind", "ref", "evidence", "shipment_id", "customer_ref", "packages", "gross_grams"}
VALUES = {"goods_units", "currency"}
CHECKS = {
    "identity", "written_representation", "eori", "classification", "origin",
    "valuation", "taxes", "restrictions", "port_health_scope",
}
CONFIRMED = ("base", "complexity")
ESTIMATES = ("duty", "vat", "carrier", "port", "haulage", "other")
CHARGES = CONFIRMED + ESTIMATES


def units(number, minimum=0):
    # In Python a bool is also an int. Reject bool and whole-valued floats.
    return type(number) is int and minimum <= number <= 1_000_000_000


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()


def digest(value):
    return hashlib.sha256(canonical(value)).hexdigest()


def matches_original(ref, value):
    """Resolve only trusted package filenames and compare exact source bytes."""
    if ref not in ORIGINALS:
        return False
    source = SOURCE_DIR / (ref + ".json")
    expected = canonical(value)
    try:
        if SOURCE_DIR.is_symlink() or source.is_symlink() or not source.is_file():
            return False
        with source.open("rb") as stream:
            return stream.read(len(expected) + 1) == expected
    except OSError:
        return False


def bound_evidence(case):
    """Bind normalized fixture documents and the separate review to their evidence."""
    try:
        validate_shipment(case["shipment"], case["evidence"])
    except ContractError:
        return False
    if digest(case["evidence"]) != REVIEWED_EVIDENCE_SHA256:
        return False
    sources = {doc["evidence"]: (doc["ref"], "document", {"document": doc})
               for doc in case["documents"]}
    subject = {k: case[k] for k in ("shipment", "documents", "estimate")}
    summary = {"review": case["review"], "subject_sha256": digest(subject)}
    sources[case["review"]["evidence"]] = (case["review"]["source_ref"], "review", summary)
    if set(sources) != set(case["shipment"]["evidence_refs"]):
        return False
    for item in case["evidence"]:
        ref, field, value = sources[item["evidence_id"]]
        if (item["scope"] != "synthetic" or item["verification_state"] != "verified"
                or item["source_ref"] != ref or item["field_path"] != field
                or item["sha256"] != digest(value)
                or not matches_original(ref, value)):
            return False
    return True


def check_documents(shipment, documents, review):
    reasons = set()
    if not isinstance(documents, list) or len(documents) > len(REQUIRED):
        return {"invalid_document_set"}
    seen, refs, evidence = set(), set(), set()
    packages, grams = set(), set()
    for doc in documents:
        if not isinstance(doc, dict) or not isinstance(doc.get("kind"), str):
            return {"malformed_document"}
        kind = doc["kind"]
        if kind not in REQUIRED or set(doc) != (COMMON | VALUES if kind == "invoice" else COMMON):
            return {"malformed_document"}
        if (doc["ref"] not in shipment["document_refs"]
                or doc["evidence"] not in shipment["evidence_refs"]):
            return {"unlinked_document"}
        if kind in seen or doc["ref"] in refs or doc["evidence"] in evidence:
            reasons.add("ambiguous_document")
        seen.add(kind)
        refs.add(doc["ref"])
        evidence.add(doc["evidence"])
        for key in ("shipment_id", "customer_ref"):
            if doc[key] != shipment[key]:
                reasons.add("conflict." + key)
        if not units(doc["packages"], 1) or not units(doc["gross_grams"], 1):
            return {"invalid_measurement"}
        packages.add(doc["packages"])
        grams.add(doc["gross_grams"])
        if kind == "invoice":
            if not units(doc["goods_units"], 1) or doc["goods_units"] != review.get("goods_units"):
                reasons.add("conflict.goods_units")
            if doc["currency"] != "XTS" or doc["currency"] != review.get("currency"):
                reasons.add("conflict.currency")
    reasons.update("missing." + kind for kind in REQUIRED - seen)
    if len(packages) > 1:
        reasons.add("conflict.packages")
    if len(grams) > 1:
        reasons.add("conflict.gross_grams")
    if refs != set(shipment["document_refs"]):
        reasons.add("unmatched_reference")
    if (review.get("evidence") not in shipment["evidence_refs"]
            or review["evidence"] in evidence):
        reasons.add("unlinked_review")
    return reasons


def check_estimate(estimate):
    if (not isinstance(estimate, dict)
            or set(estimate) != {*CHARGES, "currency", "deposit"}
            or estimate["currency"] != "XTS"
            or not all(units(estimate[key]) for key in (*CHARGES, "deposit"))):
        return None
    total = sum(estimate[key] for key in CHARGES)
    if estimate["deposit"] > total:
        return None
    return {
        "currency": "XTS",
        "confirmed": {key: estimate[key] for key in CONFIRMED},
        "estimated": {key: estimate[key] for key in ESTIMATES},
        "total": total,
        "deposit_included": estimate["deposit"],
        "balance_after_deposit": total - estimate["deposit"],
    }


def assess(case):
    """Accept one JSON-decoded scenario. Never copy untrusted text to results."""
    result = {
        "version": VERSION, "simulation": True, "release_authorized": False,
        "external_actions": [], "status": "hold", "holds": [], "draft": None,
    }

    def hold(code):
        result["holds"] = [code]
        return result

    if (not isinstance(case, dict)
            or set(case) != {"mode", "shipment", "documents", "review", "estimate", "evidence"}
            or case["mode"] != "synthetic"):
        return hold("invalid_scenario")

    shipment = case["shipment"]
    try:
        validate("shipment", shipment)
    except ContractError:
        return hold("invalid_shipment")
    if (shipment["jurisdiction"] != "GB" or shipment["port"] != "GBTIL"
            or shipment["config_version"] != CONFIG_VERSION or shipment["status"] != "intake"
            or shipment["deadlines"]):
        return hold("unsupported_scope")
    identifiers = [
        shipment["shipment_id"], shipment["customer_ref"],
        *shipment["document_refs"], *shipment["evidence_refs"],
    ]
    if (not all(ref.startswith("syn-") for ref in identifiers)
            or len(identifiers) != len(set(identifiers))):
        return hold("invalid_synthetic_identifiers")

    review = case["review"]
    if (not isinstance(review, dict) or set(review) - (CHECKS | VALUES | {"evidence", "source_ref"})
            or not isinstance(review.get("source_ref"), str)
            or not review["source_ref"].startswith("syn-") or review["source_ref"] in identifiers
            or not units(review.get("goods_units"), 1)):
        return hold("invalid_review")
    reasons = check_documents(shipment, case["documents"], review)
    reasons.update("review." + key for key in CHECKS if review.get(key) != "verified")
    draft = check_estimate(case["estimate"])
    if draft is None:
        reasons.add("invalid_estimate")
    if not reasons and not bound_evidence(case):
        reasons.add("invalid_evidence")
    result["holds"] = sorted(reasons)
    if not reasons:
        result.update(status="synthetic_draft", draft=draft)

    # Bind the decision to the complete scenario without retaining documents.
    result["input_sha256"] = digest(case)
    return result


def replay(cases):
    """One output per input in order. A malformed JSON value stays on hold."""
    for case in cases:
        try:
            yield assess(case)
        except (ValueError, TypeError, RecursionError):
            yield assess(None)


if __name__ == "__main__":
    fixture = Path(__file__).with_name("fixtures") / "rehearsal.json"
    print(json.dumps(assess(json.loads(fixture.read_text(encoding="utf-8"))),
                     indent=2, sort_keys=True))
