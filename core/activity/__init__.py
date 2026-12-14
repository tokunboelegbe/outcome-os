"""Validate and merge public Outcome OS activity feed records."""

import json
import re
from datetime import datetime
from pathlib import Path

from jsonschema import Draft202012Validator

REPO = "tokunboelegbe/outcome-os"
WEB = "https://github.com/" + REPO + "/"
VERSION = "0.1.0"
MAX_BYTES = 950_000
SCHEMA = json.loads(Path(__file__).with_name("event.schema.json").read_text("utf-8"))
VALIDATOR = Draft202012Validator(SCHEMA)
# Deny common leak markers in all user-supplied fields. Never infer that other
# text is safe. A human privacy review of the proposed public feed is required.
LEAK = re.compile(
    r"@|https?://|www\.|[<>]|[\x00-\x1f]|(?:gh[pousr]_|github_pat_|sk_(?:test|live)_|"
    r"whsec_|xox[baprs]-|AKIA[A-Z0-9]{16}|-----BEGIN|Bearer\s+)|(?:password|api[_ -]?key|"
    r"token|secret)\s*[:=]|(?:\+|00)\d(?:[ \d-]{8,})\d|(?:\b\d{1,3}\.){3}\d{1,3}\b",
    re.I,
)


class Invalid(ValueError):
    """Reject records without logging any submitted content."""


def require(ok):
    if not ok:
        raise Invalid("Activity validation failed")


def unique_object(pairs):
    value = dict(pairs)
    require(len(value) == len(pairs))
    return value


def decode(raw, limit=MAX_BYTES):
    require(len(raw) <= limit)
    return json.loads(raw.decode("utf-8"), object_pairs_hook=unique_object)


def validate(event, *, agent=False):
    require(VALIDATOR.is_valid(event))
    datetime.strptime(event["at"], "%Y-%m-%dT%H:%M:%SZ")
    require(event["summary"].isprintable() and event["summary"].strip())
    require(event["task"] not in event["depends_on"])
    # A full Git commit hash can contain long runs of decimal digits.
    # Exempt the strictly typed collector ID alone. Never exempt user text.
    if event["source"] != "verified" or not re.fullmatch(r"gh-commit-[a-f0-9]{40}", event["id"]):
        require(not LEAK.search(event["id"]))
    for value in (event["task"], event["summary"], *event["depends_on"]):
        require(not LEAK.search(value))
    if agent:
        require(event["source"] != "verified")


def ordered(events):
    return sorted(events, key=lambda event: (event["at"], event["id"]))


def merge(previous, agents, collected):
    """The collector is the only source allowed to add verified events."""
    by_id = {}
    for group, agent in ((previous, False), (agents, True), (collected, False)):
        require(isinstance(group, list))
        for event in group:
            validate(event, agent=agent)
            require(by_id.setdefault(event["id"], event) == event)
    return ordered(by_id.values())
