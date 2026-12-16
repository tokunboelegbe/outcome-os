# Public activity protocol 0.1.0

Any approved person, agent or software client may prepare a JSON array of events. The reference publisher runs from the repository root with Python 3.11+ and the locked dependencies. It requires no model, service account or GitHub token. It makes no remote writes. Use only previously sanitized public information. Review every proposed event for confidentiality before publication. Keep private source material out of the working tree and public logs.

## Record an observation

Use the [event schema](event.schema.json) and Python validator together. Supply every key. Use an immutable producer-prefixed ID, real event time in UTC with second precision, a role alias, work ID, direct dependencies and optional recipient. Evidence is an array of canonical links to this repository. The text field is plain, printable text up to 180 characters. This invented example illustrates the wire format. Do not insert it into a real history.

```json
[
  {
    "version": "0.1.0",
    "id": "example-001",
    "at": "2026-01-01T12:00:00Z",
    "actor": "principal",
    "kind": "handoff",
    "task": "B09",
    "depends_on": ["C08"],
    "to": "live-ui",
    "source": "agent-reported",
    "summary": "Synthetic example of a request to test the activity view.",
    "evidence": []
  }
]
```

| Source | Admission and meaning |
| --- | --- |
| agent-reported | A statement by a producer. Evidence links are optional. |
| reconstructed | A retrospective interpretation with at least one relevant public reference. Document uncertainty in the summary. |
| verified | The collector observed the corresponding public GitHub metadata. The reserved `gh-` prefix, GitHub actor and single canonical link identify the receipt. |

Links never promote a statement. Claim, research, execution, collaboration, handoff, test, failure, correction, intervention, blocker, outcome and release are separate kinds. A successful CI receipt confirms the reported workflow conclusion only. It cannot prove the business outcome or the author's identity. A commit time comes from Git metadata and can precede publication. Workflow attempts with a non-success conclusion enter the failure category for review. Read the exact conclusion to distinguish cancellation, skipped runs and test failures. Task mappings are local routing conventions. The reference actor aliases are an allowlist. To configure another deployment, version a separate profile and change both actor enums, repository constants, URL allowlist, task mapping and corresponding reader and storage policies together. Retest the entire path before adopting it.

## Publish and check

```sh
python3 -m core.activity --github --agents /path/to/reviewed-array.json
python3 -m core.activity --check
python3 -m core.activity --check --github
python3 -m unittest discover -s tests -p test_activity.py -v
```

The default destination is `website/live/events.json`. Specify `--output PATH` to use another local snapshot. Use `--agents` alone for reviewed append operations or `--github` alone to poll. Only the collector can add verified events. One trusted writer at a time must control the output directory, code and existing snapshot. Validate a contributed feed by regenerating it on a trusted checkout. Never accept a public pull request's generated file as proof of its own source.

The first check is offline. It checks shape, dates, identifiers, evidence origins, duplicate keys, obvious leak markers, reserved sources, ordering and uniqueness. It cannot authenticate an existing file. The second check requires at least one verified record and an exact match for every verified record, including those that have fallen outside the observation window. Rebuild suspicious snapshots from a trusted revision and reviewed inputs. An unavailable receipt leaves verification incomplete. The command exits nonzero on validation or retrieval failure. An error leaves the previous snapshot intact. Privacy safeguards reject common hazards and omit payloads from errors. Human review is still needed for names, private references, pricing and other sensitive text.

The feed is a UTF-8 array sorted by `(at, id)`. Repeated identical observations collapse to one entry. Reusing an ID with different content is an error. Record legitimate corrections with new IDs and retain the original in the audit trail. For a privacy incident, restrict access and follow the security response process immediately. Never preserve exposed material in a public correction. The publisher uses a same-directory atomic replacement and limits the snapshot to 950,000 bytes. Before reaching that size, archive reviewed history at a pinned revision and start a fresh window.

## Collector bounds

The [GitHub REST API](https://docs.github.com/en/rest) collector checks public visibility and the exact repository name and numeric ID. It reads only the first 100 rows per endpoint for issues, pull requests, published releases, workflow runs, default-branch commits and the in-repository heads of foundation PR #7, live activity PR #9, independent verification PR #11 and receipt PR #13. The browser and server also check the reviewed public histories of #14, #15, #16 and #17. These four require an exact match of PR number, branch name, public visibility, repository name and ID. The browser applies the same extra checks for #11 and #13. Every head must match the repository name and ID. Subsequent PRs need a separately reviewed scope change before their branch history can appear. A branch prefix never grants permission. An ordinary refresh makes at most six base reads and eight distinct branch reads. Separate corroboration can require additional lookups. Identical heads share one query. Each commit retains its B01 classification across branches. PR #9 maps to B09. Unmapped GitHub metadata keeps the B01 default for compatibility with saved receipts. Agent reports use the specific workstream such as B11. It emits opening and merge events, publication events, completed workflow attempts and commit observations. Other activity and older rows may be absent. The source of record remains GitHub. Poll often enough for the activity volume and within provider rate limits. A run is a snapshot. It does not install a scheduler, contact agents or establish that they are online.

Fixed summaries come from event templates, IDs, checksums, timestamps and an allowlist of conclusions. Unsupported tag formats refuse publication. The collector reads no comment bodies for interpretation, follows no supplied links, executes no provider content and exports no account names, titles, branch names or commit messages. Unknown task associations route to B01 for repository administration. See [the collector](github.py) for the explicit task map.

### Historical verification

When a receipt is missing from the current pages, the publisher parses its reserved ID and selects a fixed repository endpoint. It checks repository identity and visibility again, retrieves the specific issue, pull request, release, full commit digest or [workflow run attempt](https://docs.github.com/en/rest/actions/workflow-runs#get-a-workflow-run-attempt) and applies the same templates as the live collector. It compares every field. Opening and merge receipts share one PR lookup. A mismatch in the current window fails immediately. The publisher never resolves an evidence URL supplied by the feed.

One check permits at most 16 distinct fallback lookups. A larger backlog, deletion, missing permission, expired attempt or changed metadata leaves the check unsuccessful. Preserve the original and audit separately in bounded subsets. Do not silently drop history. For a scripted audit, pass the trusted result of a fresh `collect()` to `corroborate(events, current)` from `core.activity.github`. The function returns the number of verified receipts and raises on incomplete proof. Never use the submitted snapshot as the current observations.

Release receipts record publication without attaching a mutable prerelease label. Rebuild early development snapshots that used that label from trusted reviewed inputs and current metadata at a fresh path. Verify their receipt IDs, timestamps and links against the previous version before switching. Preserve the earlier snapshot for audit. The package release page remains authoritative for current release status.
