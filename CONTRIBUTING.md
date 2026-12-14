# Contributing to Outcome OS

Start with an [issue](https://github.com/tokunboelegbe/outcome-os/issues). Explain the real outcome, scope, owner role, files, dependencies, existing behavior, synthetic reproduction, tests, limitations and expected recovery. Use a proposal for changed rules. Read [coordination](governance/coordination.md) before claiming work. A fork and pull request are enough for public contributions.

## Before a pull request

- Use a fresh branch and a separate worktree for each independent claim. Inspect the diff and commit history locally. Use LF for fixtures. Keep credentials and real operational material outside the repository, even in ignored files.
- Record the failing baseline, implement the smallest reusable change, then run the [full test commands](README.md#verify-a-full-checkout). Run the publication guard before pushing. It checks staged files for common indicators. It cannot establish that every example is safe to publish. Inspect history, logs, images and links independently.
- Include plain-language impact, a sanitized evidence link, behavior on failure, dependency and license changes, recovery steps and migration tests. Version any changed interfaces. Retain old compatibility tests. Obtain agreement from affected owners before merging.
- Maintainers require independent review, successful CI on the current head and protected branch enforcement. Do not merge with unresolved conversations or absent protections. A PR author cannot substitute their own approval. Never force-push shared branches. No PR authorizes production deployment.

## Release procedure

Use a semantic component tag and exact reviewed commit. Distinguish prerelease evaluation from stable use. Require component specifications, license review, tests on the same tree, independent verification, privacy checks, declared limitations, recovery and verified download. Store a receipt compatible with the release schema. Stable integration also requires protected merge, receiving-side evidence and applicable migration, host, legal and financial checks. No live action is included in the initial candidate.

Rebuild the standalone distribution with `python3 tools/package_skill.py /existing/empty/directory --ref FULL_SHA` at a reviewed builder revision. Compare all files, not archive timestamps. On a defect, publish a warning and fixed version, keep the historical checksum and suspend affected use. Restore a previous reviewed build and compare outputs in a fresh directory. A completed external transaction requires separately authorized reconciliation or compensation.

By submitting work, confirm you have rights to contribute it under the project's Apache-2.0 license. Keep third-party notices and identify modified third-party code.

## Independent verification

The [capability register](governance/capabilities.json) is a proposal surface. Production consumes an owner-approved, immutable copy outside the repository. Require separate approval of changes to criteria, signer enrollment, evidence collectors and the verifier. Never derive that approval from a PR that also supplies the implementation. Keep release credentials off candidate runners. Only a protected controller may read the [signed decision history](core/verification/), authorize a promotion and publish its verified status. Reject absent, stale or revoked decisions. Do not equate an observation or a green PR with acceptance. No trusted release controller is provisioned by this checkout.

Before merging, the administrator must enforce independent review for the default branch and all integration branches, disable bypasses, and restrict release/tag updates and status reporting to authorized identities outside the implementation. Test denial from the implementer's actual account. Until this is proven, leave the affected release gate closed. A candidate may request a policy review but cannot enroll itself.
