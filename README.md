# Outcome OS

Prepare historical exports, test a workflow with synthetic inputs, and check evidence before extending authority. Outcome OS is a collection of small, independently usable capabilities for business-owned systems.

**Start with the [Historical Data Preparation prerelease](https://github.com/tokunboelegbe/outcome-os/releases/tag/historical-data-preparation-v0.1.0-rc.1).** The pinned archive has no framework or hosted dependency. The rest of this branch is under review. All examples below use synthetic data. No production action is enabled.

## See your first result

On Linux with Python 3.11+ and libc renameat2, open a fresh, trusted directory. These commands download the exact 17-file component, check its digest, then run it without site packages. Stop if the checksum differs.

```sh
set -eu
commit=b429eb420a23fa15e0b8fd806b7a360ae2c1df6d
curl -fLsS "https://github.com/tokunboelegbe/outcome-os/archive/$commit.zip" -o component.zip
echo '87098f4d6cb8fef6980667a652faf23d81cb45173d82c7ac858c2ddf6de91fcc  component.zip' | sha256sum -c -
python3 -I -S -m zipfile -e component.zip .
cd "outcome-os-$commit/skills/historical-data-preparation"
python3 -I -S -m unittest discover -s tests -v
demo=$(mktemp -d)
python3 -I -S scripts/prepare.py --source examples/synthetic --authorize examples/synthetic --scope synthetic --output "$demo/result"
cat "$demo/result/report.md"
```

Expect **3 files, 2 entities, 1 duplicate group, 1 conflict and 1 missing field**. Repeat the last preparation command to check equality. Both unresolved statuses stay null. GitHub can regenerate archives. Investigate any digest change before running. See [skill details](skills/historical-data-preparation/) for alternative packaging, evidence, limits, review and recovery.

## Select a capability

| Outcome | Try it | Boundary |
| --- | --- | --- |
| Map one synthetic shipment to evidence | [Contracts 0.1.0](core/contracts/) | Proposed interfaces. Agreement tracked in [issue 2](https://github.com/tokunboelegbe/outcome-os/issues/2). |
| Add isolated intake to a Lovable sandbox | [Lovable template](templates/lovable/) | Local PostgreSQL-compatible tests with simulated identities. |
| Check shipping documents and a draft estimate | [UK rehearsal](industries/uk-customs/) | Fictional test units. Never authorizes release. |
| Reconcile a simulated settlement and inspect it via MCP | [Provider simulations](integrations/) | Offline, scoped synthetic observations. |
| Exchange work without forwarding messages | [Agent protocol](governance/coordination.md) | Reviewed handoffs, read-only polling and an opt-in local worker. |
| Follow a guided installation | [Offline guide](website/) | Static documentation and a simulator. |

## Verify a full checkout

Use a trusted checkout with Git history, Python 3.12, Node 24 and npm. Keep all business data out of this directory. Installation downloads pinned dependencies. The tests run locally.

```sh
python3 -m venv .venv
. .venv/bin/activate
python3 -m pip install --only-binary=:all: --require-hashes -r requirements.txt
python3 tools/check_public.py
python3 -m unittest discover -s tests -v
(cd skills/historical-data-preparation && python3 -I -S -m unittest discover -s tests -v)
(cd templates/lovable && npm ci --ignore-scripts --no-fund && npm test)
python3 -m integrations.sandbox
python3 -m industries.uk-customs.replay
```

Read the [architecture](governance/architecture.md), [security policy](SECURITY.md), [evidence ledger](evaluations/initial.md), [contribution guide](CONTRIBUTING.md) and [agent instructions](AGENTS.md). Project license is [Apache-2.0](LICENSE). Provider services and accounts remain subject to their own terms.

## Building Outcome OS — Live

[Run the viewer](website/live/) to see the agent network, task dependencies, timeline and replay controls. Its [event protocol and collector](core/activity/) work without a model provider. The [optional Supabase template](templates/live-supabase/) adds an append-only store for an enrolled audience. GitHub receipts, agent reports and retrospective reconstructions are distinct. The saved snapshot covers the evidence available to the publisher, including references to earlier commits. No agent presence is simulated.

Before publishing new public history, review each event and corroborate the GitHub records from a trusted checkout. The offline CI test checks structure only.

```sh
python3 -m core.activity --check --github
node --test website/live/test_source.mjs
node --test templates/live-supabase/tests/*.test.mjs
python3 tools/live_preview.py
```

The local server exposes only the viewer at `/building-outcome-os/` on port 4173 by default. It reads reviewed snapshots on each refresh. No upload or database path is exposed.
