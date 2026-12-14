# Great Britain import rehearsal

**Local synthetic demonstration, v0.1.0.** A reviewer can check normalized sea freight records for inconsistent evidence and rehearse an itemized estimate before any provider integration. This program cannot send, pay, book, declare, determine a commodity code or authorize collection. No actual customs assessment has been performed. See [official sources and unresolved questions](research.md).

## Acceptance criteria

Baseline is the shared intake fixture with an invoice reference only. The synthetic scenario supplies a revised invoice, two other documents and a review under distinct references. Acceptance requires all of the following.

- The unmodified shared fixture alone must fail the document check. Unsupported ports, missing identity or written representation checks and unverified tariff, origin or health assessments must prevent an estimate.
- A disagreement on any required common field or any duplicated, missing, unlinked or malformed document must hold the case. Inputs must be preserved. Unknown instructions cannot add operations.
- A complete synthetic case must return the exact hand-checked itemization in test units. A deposit is part of the total. Never infer a missing charge as zero or accept a negative charge, floating point amount or unsupported currency.
- Replaying the same input must give identical output. One invalid case cannot stop valid cases. Every path must deny external action, including when all supplied assertions are marked verified.

## Run from the repository root

With the project's Python dependencies installed, run these commands in a disposable checkout.

```sh
python3 -m industries.uk-customs.replay
python3 -m unittest discover -s tests -p test_customs.py -v
```

The first command reads only the packaged [rehearsal](fixtures/rehearsal.json) and local schemas. It prints a [decision](decision.schema.json) to standard output. The second runs positive and negative controls. Expect a synthetic draft with 3 confirmed units, 33 estimated units, 36 total, and a deposit of 9 included in that total. The remaining balance would be 27. Every result has `release_authorized: false` and an empty `external_actions` list. XTS denotes test units. No commercial rates, tariff calculations, tax advice or payable amounts are supplied.

## What the checks mean

The reference uses the [shared v0.1.0 shipment and evidence contracts](../../core/contracts/README.md). The fixture models a later snapshot of the shared shipment with a new set of active references. The earlier invoice and evidence stay intact in the shared fixtures. The public framework owns these examples. Private mappings and evidence remain under business control.

1. A case must explicitly declare synthetic mode. Only GB, GBTIL, intake status, configuration 0.1.0 and no pre-existing deadline are supported here. Input may use any shared intake channel once normalized. No external connector is called.
2. This sample requires one normalized invoice, packing list and bill of lading. These are scenario requirements. Cross-check references, customer and shipment identifiers, package count and gross grams, then compare invoice value and currency to the review. Do not guess a missing value or silently modify originals.
3. The synthetic review must mark each required check verified. Each document and the review must resolve to distinct verified synthetic evidence records. The [original synthetic files](fixtures/sources/) are canonical JSON. A document source contains one document field. The review source contains the review and a digest of the shipment, documents and estimate together. The test suite checks the original bytes independently. Digests use Python JSON with sorted keys, ASCII escapes, compact separators, UTF-8 and no newline. These checks detect changes relative to fixture snapshots. They cannot authenticate a reviewer, validate legal conclusions or verify private source documents.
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

## Verification record

On 14 December 2026 at 05:37 UTC, a local Linux run with Python 3.12.14, jsonschema 4.26.0 and the shared v0.1.0 validators passed all 13 tests above. The command used the contracts worktree on the import path before integration. The fixture input digest was `490fa1f08fecb6920f5dc98cc5d9dcd31652a73228f833d3eb24730c183d9d6c`. The hand-calculated total and deposit matched, the original source hashes matched, and all 652 malformed field substitutions were held. These checks cover only this synthetic fixture and its mutations. Independent real-world verification remains open.
