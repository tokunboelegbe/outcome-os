# Outcome OS

Prepare historical exports, test a workflow with synthetic inputs, and check evidence before extending authority. Outcome OS is a collection of small, independently usable capabilities for business-owned systems.

**Start with the [Historical Data Preparation prerelease](https://github.com/tokunboelegbe/outcome-os/releases/tag/historical-data-preparation-v0.1.0-rc.1).** The pinned archive has no framework or hosted dependency. The rest of this branch is under review. All examples below use synthetic data. No production action is enabled.

## See your first result

Use the [corrected standalone RC1 instructions](tools/HISTORICAL-RC1.md) on an unprivileged Linux account with CPython 3.11+ and libc `renameat2`. The earlier release block could hide a failed test inside a shell conditional. Keep any uncertain results and start in a new private directory. Use only the bundled synthetic files.

The public RC1 commit is immutable. Its 17 skill files include **12 tests**. This branch has a separate development build with **44 skill tests** and additional input and packaging checks. Both report skill version 0.1.0. Identify the build by commit and digest.

**For a trial with a local evidence journal**, review [the checker](tools/rc1_check/README.md) and its source in this trusted checkout. Build the checker in a new, private directory outside the repository. This example uses Bash or Dash.

```sh
trial_dir=$(mktemp -d /tmp/rc1.XXXXXXXX) &&
python3 -I -S -B tools/package_rc1_check.py "$trial_dir" &&
cd -P "$trial_dir" &&
echo '3e6fdbe48ec1c48bc27aa75355796f0474d961f86e8c2cdc71c9f908f522d060  rc1-check.zip' | sha256sum -c -
```

Confirm the checker digest against an independent trusted record. In the same directory, follow [download step 1](tools/HISTORICAL-RC1.md#1-download-the-pinned-archive) to save `component.zip`. Disconnect the network. Run this command instead of step 2.

```sh
python3 -I -S -B rc1-check.zip
```

Require exit zero and **Fresh RC1 synthetic trial passed**. Open `trial/evidence/first/report.md`. Expect 3 files, 2 entities, 1 duplicate group, 1 conflict and 1 missing field. Both unresolved statuses stay null. The checker verifies the archive, runs all 12 tests and compares five output files across two preparations. Run `python3 -I -S -B rc1-check.zip --inspect` in the same directory to recheck the saved evidence. Keep attempts private, including failures. See [skill details](skills/historical-data-preparation/) for the separate development build.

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

## What has been verified

Open [Building Outcome OS — Live](https://tokunboelegbe.com/building-outcome-os) to replay public activity. The [independent audit](evaluations/audit/) distinguishes anonymous visitor results from earlier draft tests and offline simulations. Review the [capability register](governance/capabilities.json), [six-stage verification gate](core/verification/) and [governance checks](governance/architecture.md). A verified GitHub event describes the referenced public fact only.
