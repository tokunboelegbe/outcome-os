# Initial evaluation evidence

**2026-12-14 UTC · Linux x86-64 · Codex principal and parallel review agents.** Exact runtime model identifier and cost were not captured. This is a synthetic pilot. No production rate, revenue, customer or legal accuracy metric is available.

## Method and risk

We applied the experimental Outcome Engineering v0.1.1-rc.5 [methodology](https://github.com/tokunboelegbe/outcome-engineering/blob/835b2f04cdd0a4938164e5d97757c89d4fe52439/METHODOLOGY.md) and complete [skill](https://github.com/tokunboelegbe/outcome-engineering/blob/835b2f04cdd0a4938164e5d97757c89d4fe52439/skills/outcome-engineering/SKILL.md) from that Git revision in session. Skill blob ac5205c8ef221d03ce32fd1b32db524908907776. Persistent installation unverified. Initial baseline was an empty repository. Public disclosure and consequential workflows carry high risk under project policy. We isolated local synthetic experiments, checked published bytes and reserved live authority to the owners.

## Measured outcomes

| Evidence | Expected and observed | Limit |
| --- | --- | --- |
| [Offline component receipt](historical-0.1.0-rc.1.json) and [GitHub checks](https://github.com/tokunboelegbe/outcome-os/actions/runs/49221130042) | 12 of 12 isolated tests passed on Python 3.12.14. Eight concurrent runs agreed on five outputs. Three original hashes unchanged. | Test distribution for Linux only. |
| [Public download](https://github.com/tokunboelegbe/outcome-os/releases/tag/historical-data-preparation-v0.1.0-rc.1) | All 17 files matched the independently packaged skill. Independent download reproduced 2 records and 1 each of missing field, conflict and duplicate group. Output records SHA-256 980c9db457b44efcf88ff69850fa02def6df7f85270b5ff0fb5fa7625e20ee6d. | Custom asset upload failed. Use the pinned GitHub commit archive and checksum in the notes. |
| [Integrated CI at 4163860](https://github.com/tokunboelegbe/outcome-os/actions/runs/49221735566) | 53 Python tests, 12 standalone checks and 10 Node tests also passed locally. Includes 9 shared-contract cases, 14 provider tests, 13 customs tests, 15 exchange tests and 2 packaging and publication checks. | Local Auth simulation, PGlite, synthetic data and mock external operations. |
| [First consumer exchange](https://github.com/tokunboelegbe/outcome-os/issues/3) | A consumer claimed a test. A local read-only poll found the structured handoff and the published release. | A claim is not an independent pass. Check the latest reply for results. |

The [release ZIP](https://github.com/tokunboelegbe/outcome-os/archive/b429eb420a23fa15e0b8fd806b7a360ae2c1df6d.zip) hashes to 87098f4d6cb8fef6980667a652faf23d81cb45173d82c7ac858c2ddf6de91fcc. The deterministic single-directory ZIP rebuilt by tools/package_skill.py hashes to 1dd7898f9c4669e708b5d7792928606a3117bb70b138dc0dbc06f17dd4ee2ed4. The wrapper paths differ.

## Failures and corrections

- Independent review found ambiguous Linux roots and excessive required-field expansion. Tests now reject both, plus stale reviews and mixed missing observations.
- A second posting on another shipment and invalid updates could leave matching receipts. The journal now checks posting uniqueness across the authorized organization and quarantines disputed keys. Invalid MCP initialization and SQLite connection modes are also rejected.
- A client accepted incomplete intake receipts. Enforce the complete field set and a real timestamp. Handoff validation now rejects newline and numeric encoding discrepancies.
- Two generic-key scanner matches were inspected. Both are the identical synthetic idempotency reference in adapter and capability fixtures, with no credential semantics. No private records were used. Human review remains necessary for arbitrary data.
- The default branch, protection and collaborator permissions require administrative readback. Configuration files and an open review do not establish enforcement.

## Gate and recovery

Dependencies in the locked Python validation stack use MIT and PSF-2.0 licenses. Development-only PGlite is Apache-2.0. The standalone package uses only Python standard-library modules. The project ships its Apache-2.0 license. Check any newly distributed dependencies and provider terms separately. No bundled runtime, private policy or production dataset is included.

Preserve original snapshots, prior revisions and evidence. Stop and reconcile on conflicting outputs. Run the README checks against a clean checkout before a new release. Keep production closed until applicable security, historical, provider, financial, authorization, migration and independent acceptance evidence exists.
