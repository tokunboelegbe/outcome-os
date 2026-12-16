#!/usr/bin/env python3
"""Match one expected execution to separate scheduler and worker snapshots.

A match describes record consistency only. See RECEIPTS.md for trust boundaries.
"""
import argparse
from datetime import datetime, timezone
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import stat
import sys

MAX_BYTES = 8 * 1024 * 1024
STAMP = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}"
                   r"(?:\.[0-9]{1,6})?(?:Z|\+00:00)")
RUN_KEYS = {"worker", "trigger", "id", "scheduled_for", "started_at", "completed_at",
            "recorded_status"}
START_KEYS = {"v", "kind", "source", "worker", "trigger", "run_ref", "slot", "start", "status"}
FINISH_KEYS = START_KEYS | {"head", "finish", "result", "result_sha256"}
RESULT_KEYS = {"disposition", "changed_count", "acknowledged", "duplicate_effects"}


class Alert(ValueError):
    """Only constant reason codes may cross the alert boundary."""


def require(ok, reason):
    if not ok:
        raise Alert(reason)


def utc(value):
    require(type(value) is str and STAMP.fullmatch(value), "invalid_utc")
    try:
        return datetime.fromisoformat(value)
    except ValueError:
        raise Alert("invalid_utc") from None


def unique(pairs):
    row = dict(pairs)
    require(len(row) == len(pairs), "duplicate_key")
    return row


def invalid_constant(_):
    raise Alert("invalid_number")


def snapshot(path):
    with open(path, "rb", opener=lambda p, f: os.open(p, f | os.O_NOFOLLOW | os.O_NONBLOCK)) as fh:
        info = os.fstat(fh.fileno())
        require(stat.S_ISREG(info.st_mode), "invalid_file")
        raw = fh.read(MAX_BYTES + 1)
    require(len(raw) <= MAX_BYTES, "snapshot_too_large")
    rows = []
    for line in raw.splitlines():
        row = json.loads(line.decode("utf-8"), object_pairs_hook=unique,
                         parse_constant=invalid_constant)
        require(type(row) is dict, "invalid_record")
        rows.append(row)
    return (info.st_dev, info.st_ino), rows


def check_result(done):
    result = done["result"]
    require(type(result) is dict and RESULT_KEYS <= result.keys()
            <= RESULT_KEYS | {"check_id", "issue3_comments"}, "invalid_result")
    disposition, count = result["disposition"], result["changed_count"]
    require(type(disposition) is str and disposition.strip(), "missing_disposition")
    require(type(count) is int and count >= 0, "invalid_change_count")
    require(done["status"] != "idle" or count == 0, "idle_with_changes")
    require(result["acknowledged"] is (count > 0), "acknowledgement_mismatch")
    require(result["duplicate_effects"] is False, "duplicate_effects_or_unknown")
    for key, minimum in (("check_id", 1), ("issue3_comments", 0)):
        if key in result:
            require(type(result[key]) is int and result[key] >= minimum, "invalid_observation")
    encoded = json.dumps(result, sort_keys=True, ensure_ascii=False,
                         separators=(",", ":"), allow_nan=False).encode("utf-8")
    digest = sha256(encoded).hexdigest()
    require(done["result_sha256"] == digest, "result_digest_mismatch")
    return digest


def reconcile(runs, journal, worker, slot, deadline, now):
    due, end = utc(slot), utc(deadline)
    require(worker.strip() and due < end and due <= now, "invalid_window_or_worker")
    require(all(set(r) == RUN_KEYS for r in runs), "invalid_scheduler_export")
    matches = [r for r in runs if r["worker"] == worker and utc(r["scheduled_for"]) == due]
    require(matches, "scheduler_record_missing")
    require(len(matches) == 1, "multiple_invocations")
    run = matches[0]
    require(run["trigger"] == "scheduled", "unexpected_trigger")
    require(run["recorded_status"] == "completed", "scheduler_not_completed")
    identity = run["id"]
    require(type(identity) is str and identity.strip(), "missing_run_id")
    require(sum(r["id"] == identity for r in runs) == 1, "reused_run_id")
    ref = sha256(identity.encode("utf-8")).hexdigest()

    # Retain conflicts under either key. A stale slot with the same reference,
    # or a second attempt with another reference, must never silently disappear.
    rows = [r for r in journal if r.get("run_ref") == ref
            or (r.get("worker") == worker and utc(r.get("slot")) == due)]
    require(len(rows) >= 2, "missing_receipt")
    require(len(rows) == 2, "conflicting_receipts")
    start, done = rows
    require(set(start) == START_KEYS and set(done) == FINISH_KEYS, "invalid_receipt_fields")
    require(start["kind"] == "start" and done["kind"] == "finish", "out_of_order")
    for row in rows:
        require(type(row.get("v")) is int and row["v"] == 1
                and row.get("source") == "agent-reported"
                and row.get("worker") == worker and row.get("trigger") == "scheduled"
                and row.get("run_ref") == ref and utc(row.get("slot")) == due,
                "receipt_identity_mismatch")
    require(start.get("status") == "started", "invalid_start")
    require(done.get("status") in ("ok", "idle"), "worker_not_successful")
    began = utc(start.get("start"))
    require(began == utc(done.get("start")), "inconsistent_start")
    require(due <= utc(run["started_at"]) <= began < utc(done.get("finish"))
            <= utc(run["completed_at"]) <= min(now, end), "outside_window")
    head = done.get("head")
    require(type(head) is str and re.fullmatch("[0-9a-f]{40}", head)
            and head != "0" * 40, "invalid_revision")
    digest = check_result(done)
    return {"v": 1, "status": "matched", "slot": slot, "outcome": done["status"],
            "started_at": run["started_at"], "completed_at": run["completed_at"],
            "head": head, "result_sha256": digest}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--scheduler", required=True, type=Path)
    parser.add_argument("--journal", required=True, type=Path)
    parser.add_argument("--worker", required=True)
    parser.add_argument("--slot", required=True)
    parser.add_argument("--deadline", required=True)
    args = parser.parse_args()
    try:
        scheduler_file, runs = snapshot(args.scheduler)
        journal_file, rows = snapshot(args.journal)
        require(scheduler_file != journal_file, "same_input")
        result = reconcile(runs, rows, args.worker, args.slot, args.deadline,
                           datetime.now(timezone.utc))
    except (OSError, ValueError, RecursionError) as exc:
        reason = str(exc) if isinstance(exc, Alert) else "unreadable_or_invalid_input"
        slot = args.slot if STAMP.fullmatch(args.slot) else None
        print(json.dumps({"v": 1, "status": "alert", "slot": slot, "reason": reason}))
        return 1
    print(json.dumps(result))
    return 0


if __name__ == "__main__":
    sys.exit(main())
