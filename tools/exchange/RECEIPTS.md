# Reconcile scheduled executions

Use this read-only check to answer one question. Does a completed invocation in the scheduler's history match a start and finish in the worker journal for **this worker and this expected slot**? A saved schedule, an interactive recovery, a diagnostic and a pull request check cannot answer it.

## Independent observer

1. Use a reviewed copy of this tool on a separate Linux host with Python 3.11 or later. Protect its code, UTC clock, inputs, schedule and alert destination from the worker. Compute every due slot from the owner's schedule, including any missed while the observer was offline. Pin the worker to its actual service and task identity. Set each deadline from the approved execution window. Never derive the slot or deadline from worker output.
2. Read the scheduler directly with an independent identity. Preserve a private copy of its original records and their coverage. Obtain the journal separately from durable storage with revision history. Use a private directory outside all checkouts. Export stable regular files as UTF-8 JSON Lines, one object per line, up to 8 MiB per file. Keep all attempts and any conflicting or failed rows. An incomplete export, missing trigger attribution or a failed read is an incident. Never manufacture a success from a missing record.
3. Invoke the checker for each slot. The paths and UTC times below illustrate a synthetic example with a 20-minute execution window.

```sh
python3 -I -S tools/exchange/receipts.py \
  --scheduler /private/scheduler.jsonl --journal /private/worker.jsonl \
  --worker demo/worker --slot 2026-01-01T12:29:00Z --deadline 2026-01-01T12:49:00Z
```

4. Record the outcome in an observer-owned durable store. A zero exit with `status=matched` means that the two inputs agree. Recheck the actual revision, queue disposition and retry effects against the original targets before reporting success. Match the exact handled batch digest to its acknowledgement and inspect the destination history for duplicate effects. A reported boolean cannot establish either fact. Only the separate [verification gate](../../core/verification/) can advance a capability. Matching does not authenticate the exports, establish the truth of worker claims, prove notification delivery or grant authority.
5. Route **every nonzero exit**, timeout or missing observer heartbeat to an approved alert channel. A data alert exits 1 and supplies a sanitized reason and slot. Include the last corroborated completion and incident link. Record delivery evidence. Suppress identical repeats by worker, slot and reason while retaining incidents until resolved. Escalate persistent gaps and report recovery once. Test delivery independently. An observer using the same scheduler shares its outage risk.

## Inputs

The scheduler adapter emits exactly seven fields. Bind `worker` and `trigger` from trusted scheduler metadata. Preserve the original string `id`, `scheduled_for`, `started_at`, `completed_at` and `recorded_status`. Only `trigger=scheduled` and `recorded_status=completed` qualify. Use UTC timestamps with seconds, optional microseconds and `Z` or `+00:00`. The scheduler must start at or after the slot, enclose the full worker interval, and complete by both observation time and deadline.

Export worker records in original order. Keep observer reports in a separate file. Audit observations and diagnostics cannot satisfy a run. Keep all rows with the same worker and slot or run reference, including malformed attempts. A third matching record triggers an alert. Each attempt appends two rows with these common fields.

| Field | Meaning |
| --- | --- |
| `v`, `source` | Integer 1 and `agent-reported` |
| `worker`, `trigger`, `slot` | Exact target, actual trigger and scheduled UTC slot |
| `run_ref` | Lowercase SHA-256 hex over the original scheduler run ID encoded as UTF-8 |
| `start` | Actual UTC start of worker activity |

Append and read back a `kind=start`, `status=started` row before work. Use only those two fields and the common fields. Append a `kind=finish` row with the same identity and start, a later `finish`, and `status` of `ok`, `idle` or `failed`. Include `head` as the full lowercase Git commit, a `result` object and `result_sha256`. Version 1 rejects additional fields.

| Result field | Required for a match |
| --- | --- |
| `disposition` | Nonblank description. The observer must verify its meaning. |
| `changed_count` | Nonnegative integer, zero when idle |
| `acknowledged` | Boolean, true only for a positive count and required in that case |
| `duplicate_effects` | Boolean false |
| `check_id`, `issue3_comments` | Optional. If present, a positive integer check ID and a nonnegative integer comment count |

Hash the actual result bytes using this encoding.

```python
import hashlib
import json

payload = json.dumps(result, sort_keys=True, separators=(",", ":"),
                     ensure_ascii=False, allow_nan=False).encode("utf-8")
result_sha256 = hashlib.sha256(payload).hexdigest()
```

Read back the finish. Unknown values stay null. A failed attempt or absent evidence cannot qualify. Keep raw scheduler IDs, sensitive data and the original snapshots out of public records.

## Incident handling

| Signal | Next action |
| --- | --- |
| Missing receipt, missing scheduler record or incomplete run | Inspect scheduler history, coverage, clock and journal revision. Distinguish absence of evidence from an observed failure. |
| Duplicate, replay, mismatch or timing violation | Preserve every attempt. Reconcile the authoritative queue and any side effects before deciding whether to retry. |
| Malformed export or unavailable source | Alert, preserve the affected inputs privately and obtain fresh independent snapshots. |
| Worker failure | Resume from the last reconciled checkpoint only within existing authority. Keep recovery separate from the original slot. |

Never acknowledge an unhandled batch. Follow the [queue protocol](../../governance/coordination.md) on recovery. Rechecking the same inputs has no side effects. This tool installs no scheduler, notifier or service account. To roll back, restore the last reviewed observer and retain all original records. Exercise the isolated CLI and failure cases with `python3 -m unittest discover -s tests -p test_receipts.py -v`.
