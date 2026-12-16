"""Local, fail-closed validation of the versioned Outcome OS records."""

import json
from datetime import datetime
from functools import lru_cache
from pathlib import Path

from jsonschema import Draft202012Validator, FormatChecker

VERSION = "0.1.0"
KINDS = ("adapter", "capability", "evidence", "exception", "release", "shipment")
SCHEMAS = Path(__file__).parent / ("v" + VERSION)
_formats = FormatChecker(formats=[])


class ContractError(ValueError):
    """Validation failed. Messages deliberately exclude payloads and paths."""


@_formats.checks("date-time", raises=ValueError)
def _utc(value):
    if not isinstance(value, str):
        return True  # handled by the type assertion
    # A structural pattern additionally requires UTC, seconds and a literal Z.
    datetime.fromisoformat(value)
    return True


@lru_cache(maxsize=len(KINDS))
def _validator(kind):
    schema = json.loads((SCHEMAS / f"{kind}.schema.json").read_text("utf-8"))
    Draft202012Validator.check_schema(schema)
    return Draft202012Validator(schema, format_checker=_formats)


def validate(kind, payload):
    """Check one decoded JSON record without dereferencing any external IDs."""
    if not isinstance(kind, str) or kind not in KINDS:
        raise ContractError("Unsupported contract kind")
    if not _validator(kind).is_valid(payload):
        raise ContractError("Record violates schema")
    if kind == "adapter" and payload["status"] not in ("denied", "failed"):
        if payload["operation"] not in payload["supported_operations"]:
            raise ContractError("Unsupported operation")
    if kind == "shipment":
        for deadline in payload["deadlines"]:
            if deadline["evidence_ref"] not in payload["evidence_refs"]:
                raise ContractError("Deadline lacks linked evidence")


def validate_shipment(shipment, evidence_records):
    """Require exactly the evidence referenced by one shipment, in a single scope."""
    validate("shipment", shipment)
    seen = set()
    scopes = set()
    if not isinstance(evidence_records, list):
        raise ContractError("Expected an evidence list")
    for item in evidence_records:
        validate("evidence", item)
        if item["evidence_id"] in seen:
            raise ContractError("Duplicate evidence")
        seen.add(item["evidence_id"])
        scopes.add(item["scope"])
    if len(scopes) != 1 or seen != set(shipment["evidence_refs"]):
        raise ContractError("Evidence scope or references do not match")
