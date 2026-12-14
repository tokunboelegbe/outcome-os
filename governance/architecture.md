# Architecture and decisions

## 001 · Business-owned state

A business retains originals, authorizations, private configuration and expected outcomes. An authorized operator creates a bounded snapshot. The offline skill produces a manifest, records, issues and a report. A separate authorized review binds expectations to evidence. Unknown or conflicting facts remain visible. Evaluate synthetic fixtures separately. GitHub contains reusable rules and publishable evidence only.

## 002 · Deterministic execution

The first application platform is Lovable. A thin client submits a fixed synthetic case to a scoped Postgres function. The local test harness compares its receipt with a pinned shipment contract. Offline provider simulations preserve idempotency and reconcile observations. UK logic holds uncertain shipments and calculates estimates in test units. These are independent rehearsals. They do not constitute a connected operational system.

Software enforces exact validation, monetary limits and access checks. A model can propose improvements or explain a discrepancy without gaining new permissions. The read-only MCP interface projects selected synthetic fields. Audit failed work separately. An external write with an uncertain result must be reconciled before retry.

## 003 · Delivery and recovery

Public contracts are versioned in Git and private mappings pin a reviewed revision. A proposal becomes a PR with impact, a migration plan, tests, reviewer evidence and rollback. Preserve previous rules and snapshots. Deploy only authorized slices and independently check the observed result. Never roll back an irreversible transaction by blindly replaying it.

A small public GitHub inbox with private receipts supports asynchronous handoffs. GitHub issues provide ownership, PRs record proposed changes, and tags pin testable capability versions. Polling needs an approved scheduler. A future signed webhook can replace transport without changing the public handoff.

## 004 · Governance configuration

The [ruleset](default-ruleset.json) targets both the default branch and main, requires the GitHub Actions verify check, an independent approving reviewer, resolution of conversations and up-to-date branches, and blocks deletion and non-fast-forward updates. No bypass actors are configured. [Classic protection](main-protection.json) is a fallback for repositories without rulesets. These files describe intended controls. Verify actual enforcement through GitHub before merging.

For a new repository, an authorized administrator sets main as default under Settings, General and imports the ruleset under Settings, Rules, Rulesets. Keep any existing protections intact during the transition. Never disable protection to change the default. Confirm the default ref, protection, review requirements and latest check. For a personal public repository, use issues and fork PRs first. A collaborator invitation grants substantially more access than public read. Require the owner's authorization and protected integration branches.


### Read-only settings check

Use a trusted checkout with GitHub CLI configured for read access. Supply the independently verified read-only participant login in PARTICIPANT. Keep the output private.

```sh
git ls-remote --symref https://github.com/tokunboelegbe/outcome-os.git HEAD
python3 -I tools/check_governance.py tokunboelegbe/outcome-os 1495863706 "$PARTICIPANT"
```

Require refs/heads/main, the correct public repository ID, verified effective controls and the expected read-only role. A nonzero exit requires investigation. The check reads the named branch separately when another branch is the default. It compares active applicable rules with their ruleset details, including an explicit empty bypass list. It also recognizes classic protection with administrator enforcement and the GitHub Actions app pinned. Hidden settings, custom branch patterns, exclusions or incomplete data may require separate administrator inspection. Read permission alone cannot establish invitation status or consumer success. This is a point-in-time observation. Verify the actual PR, latest SHA, approvals, checks and protected merge separately. Never run with administrative credentials from a candidate checkout.

#### Reading a partial result

`main_protected` is GitHub's branch-level signal. `main_rulesets` lists observed controls by numeric ruleset ID. The checker compares effective rules to active no-bypass details and emits only matched fields. Unknown or uncorroborated values stay null or absent. An incomplete rules page suppresses the ruleset summary. A classic-only protection may have an empty list. A passing `verify` job, a protected branch and permission to review are distinct observations.

The original `passed` decision is deliberately stricter. It still requires the complete branch policy and a **read-only** participant. For an invited reviewer with write access, use the observed permission separately and check collaborator membership, role flags and the requested review on GitHub. Do not treat a nonzero exit for that role as proof of a failed invitation or absent branch protection. The read-only audit grants no permission to downgrade an invited reviewer or bypass policy. Never infer an approved review from a requested one.

Confirm the pull request targets the protected branch. Compare its current head with the exact GitHub Actions check and verify what actually blocks integration. A stacked request targeting another branch may have different controls. Preserve the evidence for each revision and require independent review after any new push.
