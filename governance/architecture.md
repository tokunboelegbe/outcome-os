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

An authorized repository administrator can import the ruleset under Settings, Rules, Rulesets. Confirm active enforcement and set main as the default branch in Settings, General. Confirm the default ref, protection, review requirements and latest check. For a personal public repository, use issues and fork PRs first. A collaborator invitation grants substantially more access than public read. Require the owner's authorization and protected integration branches.
