# Rehearse an inbox upgrade before activation

The consumer operator can use [inbox_recovery.py](inbox_recovery.py) alongside
the [v2 reader](queue.py) and [upgrade guide](UPGRADE.md). This optional
offline helper stages files and compares snapshots. It cannot poll, acknowledge,
activate a worker, establish approval or prove that an item was handled.

A pending issue may close between the last v1 poll and the first v2 poll.
If the issue was never acknowledged, the latter poll may report idle. Keep
the original snapshot so this outstanding work still reaches the reviewer.

## Prepare

Obtain operator approval and stop every reader and worker for this consumer.
Keep them stopped throughout. Retain the original state, prior private
effects log, exact old reader, and independent evidence of the repository
name, numeric ID and SHA-256 of the frozen v1 file. Verify the reviewed
tooling separately. A digest calculated after a discrepancy cannot resolve it.

Use Linux with Python 3.11+ and a trusted local filesystem supporting flock,
hard links, and file and directory fsync. Use absolute paths without symlinks
under trusted parents outside exports and checkouts. Allocate four distinct
owner-only directories. Leave the three destinations empty. The original must
be a private, single-link UTF-8 state file up to 4 MiB. Preserve all reports
privately. Set the variables below from reviewed local records. The examples
use a Bash array to keep the same inputs across calls.

```bash
umask 077
common=("$repo" --repo-id "$repo_id" --source-sha256 "$source_sha256"
        --original "$original" --backup "$backup" --trial "$trial")
python3 -I -S tools/exchange/inbox_recovery.py stage "${common[@]}"
```

For every helper call, inspect the exit status and the complete JSON report.

| Exit | Meaning |
| --- | --- |
| 0 | Files verified and no pending difference in the snapshots checked. Manual review still applies. |
| 10 | Files verified and work remains for reconciliation in at least one snapshot. |
| 1 or 2 | Failure or invalid arguments. Keep every artifact, stop and investigate. |

Any other outcome, interruption, absent report or digest mismatch also stops
the rehearsal. Never link this helper to the scheduled worker. Stage creates
a byte-identical private backup and a separate v1 trial copy. A failure may
leave partial work in a destination directory. Preserve it and repeat only
in fresh directories after resolving the cause. The file mode on the backup
discourages edits but its owner can still replace it.

## Review one trial poll

Use the separately reviewed [poll procedure](../../governance/coordination.md)
once on **the trial path only**, within the approved access scope. Save the
result privately. Never run an acknowledgement during rehearsal. On failure
inspect the original sources and reconcile earlier attempts before retrying.

```bash
python3 -I -S tools/exchange/inbox_recovery.py review "${common[@]}"
```

Verify the name and numeric ID against the original repository and check
both v1 digests against the independent record. Review every changed and
removed key in both lists. A key under `superseded` was outstanding in v1
and has since changed, disappeared or returned. Check its source history,
effects and follow-up even when v2 is idle. A changed fingerprint may also
reflect v2 reply detection. Save the reviewed `trial_sha256` independently.
If the acknowledged snapshot changed, this helper refuses recovery. Escalate
to the consumer owner with both histories and original effects evidence.

## Verify a rollback copy

For a pre-activation rollback rehearsal only, supply that reviewed trial
digest and a fresh restore destination. Keep the original and backup separate.

```bash
python3 -I -S tools/exchange/inbox_recovery.py rollback "${common[@]}" \
  --trial-sha256 "$trial_sha256" --restore "$restore"
```

Compare `restore_sha256` with the independent v1 digest. The helper leaves
the original, backup and trial in place. The restored bytes include the old
pending state. Never reuse a saved v1 receipt, even if the item recurs.
Before any authorized resumption, use the matching old reader to poll the
separate restore copy, reconcile all intervening effects, claims and reviews
against the originals, then obtain the operator's decision. Keep only one
active copy per consumer.

These snapshots cannot attest to a writer's identity, a completed review,
an authentic poll, unobserved intervening activity, or events between
checks. Directory locks coordinate cooperating processes only. The helper
cannot recover a lost original or reconcile post-activation effects.

Run the synthetic regression checks from the checkout root with
`python3 -B -m unittest discover -s tests -p test_inbox_recovery.py -v`.
