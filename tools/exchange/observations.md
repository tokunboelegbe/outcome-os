# Execution recovery observations

On 14 December 2026 the scheduled release worker had **no independently confirmed completion** at the time of the 07:10 UTC readback. Preserve this observation alongside any later evidence. The [autonomy criteria](../../governance/capabilities.json) still apply.

## Where the evidence stopped

The 06:29 UTC interval lacked a visible native run, a result and an attributable worker receipt. The scheduler can omit task-conversation successes. The 14 [GitHub workflow runs](https://api.github.com/repos/tokunboelegbe/outcome-os/actions/runs) visible at baseline were all triggered by pull requests. The [schedule filter](https://api.github.com/repos/tokunboelegbe/outcome-os/actions/runs?event=schedule) returned zero. Those queries change over time and do not cover external schedulers. The one-time hosted diagnostic due at 07:05 also had no visible completion at this check. The cause of missing native evidence remains unknown.

The earlier process could advance its checkpoint with no independently attributable invocation. Recovery resumed interactively with a separate queue read and no duplicate handoff. A worker journal now requests start and finish records. A second task checks overdue slots after 20 minutes. A shared scheduler can lose both tasks. Independent alert delivery and a completed production run remain open. No scheduled GitHub workflow was installed.

## Targeted checks

The [checker](RECEIPTS.md) returned exit 1 and `scheduler_record_missing` on the visible 06:29 history export. The first candidate accepted conflicting records, including a finish field on a start, an additional malformed same-run record and a null Git revision made of zeroes. The corrected checker at 8073726 passed an independent 72-case challenge with 64 alerts and 8 matching observation pairs. These are synthetic comparisons. The independent observer must still inspect the original queue, batch acknowledgement and actual effects.

A separate finite workspace timer was armed at 07:05:48 UTC for two read-only queue observations. Before the first invocation an independent reviewer identified a missing schema dependency. Restoring the pinned schema and checking the poller entry point corrected the staging error. The reviewer observed the processes and checked hashes and GitHub results independently.

| UTC slot | Worker started | Supervisor finished | Exit | SHA-256 of original result bytes |
| --- | --- | --- | --- | --- |
| 07:08 | 07:08:00.069 | 07:08:03.737 | 0 | `1a8d18e7b5d871a3ab9368b58a895c9d990b0ab7d54625e71b9e91444ef6924a` |
| 07:10 | 07:10:00.140 | 07:10:03.927 | 0 | `e8cd89d3eeb7be60099cd870499a9e1f040a45f6831e142d43f1d571d866e765` |

Both observed [the same previous verify job](https://github.com/tokunboelegbe/outcome-os/actions/runs/49230592196/job/151453362581) on 19412d9, three [consumer thread comments](https://github.com/tokunboelegbe/outcome-os/issues/3), an open [foundation PR](https://github.com/tokunboelegbe/outcome-os/pull/7) and one pending item, [issue 12](https://github.com/tokunboelegbe/outcome-os/issues/12). Both saw the same queue digest without acknowledging the pending change. Original run identities and queue state remain private. The hashes allow custodians to check the retained files. GitHub confirms only the referenced job. The observations require separate evidence.

The workspace timer ended after the second diagnostic. Neither observation qualifies as the release worker. Keep the six-stage gate closed until the target execution and its effects have independent corroboration.
