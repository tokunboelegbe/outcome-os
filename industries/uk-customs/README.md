# Great Britain import rehearsal

**Local synthetic demonstration, v0.1.1.** A reviewer can check normalized sea freight records for inconsistent evidence and rehearse an itemized estimate before any provider integration. This program cannot send, pay, book, declare, determine a commodity code or authorize collection. No actual customs assessment has been performed. See [official sources and unresolved questions](research.md).

## Acceptance criteria

Baseline is the shared intake fixture with an invoice reference only. The synthetic scenario supplies a revised invoice, two other documents and a review under distinct references. Acceptance requires all of the following.

- The unmodified shared fixture alone must fail the document check. Unsupported ports, missing identity or written representation checks and unverified tariff, origin or health assessments must prevent an estimate.
- A disagreement on any required common field or any duplicated, missing, unlinked or malformed document must hold the case. Inputs must be preserved. Unknown instructions cannot add operations.
- A complete synthetic case must return the exact hand-checked itemization in test units. A deposit is part of the total. Never infer a missing charge as zero or accept a negative charge, floating point amount or unsupported currency.
- A recomputed submission hash cannot authorize a different estimate, source, or observation timestamp. Missing and modified originals must hold the case. The packing list must have a distinct evidence ID from both Lovable intake receipts.
- Replaying the same input must give identical output. One invalid case cannot stop valid cases. Every path must deny external action, including when all supplied assertions are marked verified.

## Run from the repository root

With the project's Python dependencies installed, run these commands in a disposable checkout.

```sh
python3 -m industries.uk-customs.replay
python3 -m unittest discover -s tests -p test_customs.py -v
```

The first command reads only the packaged [rehearsal](fixtures/rehearsal.json), [source records](fixtures/sources/) and local schemas. It prints a [decision](decision.schema.json) to standard output. The second runs positive and negative controls. Expect a synthetic draft with 3 confirmed units, 33 estimated units, 36 total, and a deposit of 9 included in that total. The remaining balance would be 27. Every result has `release_authorized: false` and an empty `external_actions` list. XTS denotes test units. No commercial rates, tariff calculations, tax advice or payable amounts are supplied.

## What the checks mean

The reference uses the [shared v0.1.0 shipment and evidence contracts](../../core/contracts/README.md). The fixture models a later snapshot of the shared shipment with a new set of active references. The earlier invoice and evidence stay intact in the shared fixtures. The public framework owns these examples. Private mappings and evidence remain under business control.

1. A case must explicitly declare synthetic mode. Only GB, GBTIL, intake status, configuration 0.1.0 and no pre-existing deadline are supported here. The shared schema supports multiple intake channels. The current reviewed example covers only the web channel. No external connector is called.
2. This sample requires one normalized invoice, packing list and bill of lading. These are scenario requirements. Cross-check references, customer and shipment identifiers, package count and gross grams, then compare invoice value and currency to the review. Do not guess a missing value or silently modify originals.
3. The synthetic review must mark each required check verified. Each document and the review must resolve to distinct verified synthetic evidence records. The [original synthetic files](fixtures/sources/) are canonical JSON. A document source contains one document field. The review source contains the review and a digest of the shipment, documents and estimate together. The evaluator first checks the ordered evidence array against an SHA-256 digest pinned in the reviewed package revision. This binds the observation times, IDs, metadata and source hashes independently of the submitted case. It then recomputes the subject digest and compares the canonical documents and review with the original files, byte for byte. The tests also compute the subject digest separately. Digests use Python JSON with sorted keys, ASCII escapes, compact separators, UTF-8 and no newline. These checks detect changes relative to fixture snapshots. They cannot authenticate a reviewer, validate legal conclusions or verify private source documents.
4. Each charge and deposit must be an explicit integer in 0 to 1,000,000,000 test units. Deposit cannot exceed the total. Base and complexity amounts are fixed within this example. All other lines are estimates. A complete review enables a simulated draft only.
5. `replay(cases)` yields one result in input order per JSON-decoded case. The version and input SHA-256 identify a completed calculation. Early refusals may omit the digest. The caller can retain a result in an authorized local audit log. There are no persistent writes or scheduled retries.

## Recovery and limitations

| Result | Next action |
| --- | --- |
| Invalid or unsupported input | Check contract and version. Isolate unsupported routes and movement types. |
| Missing, conflicting or ambiguous evidence | Obtain independently verified corrections from the authorized source. Preserve old versions and repeat the review. |
| Invalid estimate or changed digest | Check every line against the approved snapshot. Rerun from an intact versioned fixture. |
| Synthetic draft | Check the itemization against the expected totals. External execution remains disabled. |

The fixture is a single controlled example. This slice does not extract original documents, determine the truth of review assertions, access any port or regulatory systems, calculate deadlines, or verify real historical outcomes. No live connection or regulatory accuracy is claimed. The synthetic flag and ID prefix help prevent accidental misuse but cannot sanitize a record. Never use customer data in public fixtures or tests.

## Upgrade from v0.1.0

Use the complete v0.1.1 rehearsal with its matching sources, evaluator and [decision schema](decision.schema.json). The shared shipment, evidence and configuration versions remain 0.1.0. Preserve prior decisions under the [v0.1.0 receipt schema](decision.v0.1.0.schema.json). The [earlier fixture](https://github.com/tokunboelegbe/outcome-os/tree/8b1776b5f93b7fae40263a58386c374edc018fb5/industries/uk-customs/fixtures) stays in Git history for reproduction. Never relabel an earlier receipt. The new packing list and its dependent review have revised source and evidence IDs. The missing-intake ID stays with the Lovable example. Rerun the revised example to produce a new receipt.

The original trust boundary is the reviewed, pinned code and fixture package. No submission can select a source directory or supply a new trusted digest. An independently approved new scenario requires a separately reviewed version of the source set, evidence pin and expected results. The arithmetic helper alone has no authority to issue a draft. This example has no signing infrastructure and cannot protect against someone changing the trusted evaluator. If provenance is uncertain, stop and restore an intact reviewed package.

## Verification record

On 14 December 2026 at 05:37 UTC, a local Linux run with Python 3.12.14, jsonschema 4.26.0 and the shared v0.1.0 validators passed all 13 tests above. The command used the contracts worktree on the import path before integration. The fixture input digest was `490fa1f08fecb6920f5dc98cc5d9dcd31652a73228f833d3eb24730c183d9d6c`. The hand-calculated total and deposit matched, the original source hashes matched, and all 652 malformed field substitutions were held. These checks cover only this synthetic fixture and its mutations. Independent real-world verification remains open.

### v0.1.1 follow-up

Before this correction the evaluator accepted an increase to the base item of 100 test units when the sender also recomputed the review hash. The calculator returned 136 and the case produced a draft. Altered observation times were also accepted. The Lovable missing-intake receipt shared an ID with the packing evidence.

On 14 December 2026 at 06:50 UTC the corrected local run passed 18 customs tests, 9 shared contract tests and 11 Lovable tests using simulated Auth and PGlite. Reproduce the latter checks with `python3 -m unittest discover -s tests -p test_contracts.py`, `npm ci --ignore-scripts --prefix templates/lovable` and `npm test --prefix templates/lovable`. The clean case produced 36 total and 27 remaining. Rehashed changes to the estimate and matching document weights, altered timestamps and missing or modified originals produced holds. The calculation function still returned 136 for the changed lines in isolation. Live actions remained disabled.

| Reviewed synthetic material | SHA-256 |
| --- | --- |
| Shipment, documents and estimate | `580583d6259de430753c3528a271d0029598dda17a79b4504e160958d8eef7a5` |
| Ordered evidence records | `43849b046841107e2fc8cc495294f0a93196f3f2a18e242d616cc685b8081bfc` |
| Complete input | `7aae26a551803a4b0c31a713787b24869b80864273aae60fddbd439c06ffcd56` |

These are local regression observations. Independent review, private historical validation and regulatory authority remain open.
