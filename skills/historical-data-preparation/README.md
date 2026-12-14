# Historical Data Preparation 0.1.0

Check exported records for contradictions, omissions and duplicates without changing originals. The local tool produces a source inventory, one evidence-linked record per exact identifier, a quality report and reviewable issues. An authorized reviewer can export attested cases privately. Once downloaded, the skill runs offline without a framework installation, account credentials or model.

## Install and prove it works

Start with the [public prerelease 0.1.0-rc.1](https://github.com/tokunboelegbe/outcome-os/releases/tag/historical-data-preparation-v0.1.0-rc.1) for **synthetic evaluation**. Use Linux with Python 3.11 or newer, ctypes and a local filesystem supporting atomic no-replace rename through libc `renameat2`. Open an empty, trusted directory. These commands use curl to save the [pinned GitHub commit ZIP](https://github.com/tokunboelegbe/outcome-os/archive/b429eb420a23fa15e0b8fd806b7a360ae2c1df6d.zip) as `component.zip`, check its SHA-256 and enter the extracted skill. Stop on any mismatch. GitHub’s automatic tag archives have different paths and checksums.

```sh
set -eu
commit=b429eb420a23fa15e0b8fd806b7a360ae2c1df6d
curl -fLsS "https://github.com/tokunboelegbe/outcome-os/archive/$commit.zip" -o component.zip
echo '87098f4d6cb8fef6980667a652faf23d81cb45173d82c7ac858c2ddf6de91fcc  component.zip' | sha256sum -c -
python3 -I -S -m zipfile -e component.zip .
cd "outcome-os-$commit/skills/historical-data-preparation"
```

If using a reviewed checkout, go directly to `skills/historical-data-preparation/`. A **locally built ZIP** from the framework’s `tools/package_skill.py` is a separate artifact named `historical-data-preparation-0.1.0.zip`. Verify it against the trusted digest for that exact build, then extract in an empty directory and enter `historical-data-preparation/`. The checksum above applies only to the pinned GitHub download.

Run the following inside the skill directory in the same terminal.

```sh
set -eu
python3 -I -S scripts/prepare.py --version
python3 -I -S -m unittest discover -s tests -v
demo=$(mktemp -d)
python3 -I -S scripts/prepare.py \
  --source examples/synthetic --authorize examples/synthetic \
  --scope synthetic --output "$demo/result"
cat "$demo/result/report.md"
```

Expect **0.1.0**, passing tests, three sources, two entities, one duplicate file group, one missing field and one conflicting field. Compare `records.jsonl` with `evaluations/synthetic.jsonl`. The contradictory status on SYNTHETIC-A stays null with both observations retained. SYNTHETIC-B has an unknown status. Repeat the same preparation command on the same extraction to verify identical output. Synthetic mode requires the exact bundled filenames and SHA-256 hashes, including LF line endings. It refuses other datasets.

**Version boundary.** The published candidate has 12 tests and skips blank JSONL lines before checking their length. This checkout adds a stricter line check and two regression tests. The public archive remains unchanged. Pin the exact commit when recording results.

For optional agent installation see [host guidance](prompts/agents.md) and [the skill instructions](SKILL.md). Test each host separately.

## Prepare private exports

Use a business-controlled, isolated workspace outside public repositories. The approved operator first checks the grant against the exact input directory, including subdirectories and hidden files. Use a dedicated immutable snapshot with no mounts or concurrent writers. Store outputs under a separate secure parent known to the operator. Keep a private log of the grant, run, source namespace and result. The two path arguments prevent accidental scope mismatch. They cannot grant permission, authenticate an operator or replace OS controls.

This example assumes a preauthorized read-only export in `/private/export` and an existing private parent `/private/runs`. Choose a fresh destination. Use `--require` for each field the business needs even when absent from every file.

```sh
python3 -I -S scripts/prepare.py \
  --source /private/export --authorize /private/export \
  --scope private --require name --output /private/runs/check-01
```

The CLI does **no** provider discovery, OCR, email parsing or external validation. Use authorized read-only Drive, email or other exports. Preserve originals and the private mapping from system IDs, versions and exact evidence locations to export rows. Run an inventory of originals first for unstructured documents. Keep reviewed transcriptions in a separate snapshot with source reference fields.

### Input and linking rules

- Use UTF-8 CSV with a unique header row or one flat JSON object per line in a `.jsonl` file. Each row needs an `entity_id` and at least one text field. JSON null, empty strings and whitespace-only values are missing. No nested objects, numbers, booleans, repeated keys or inferred data types. [Generic schema](schemas/generic.schema.json) describes row shape. The CLI also checks encoding, size and duplicates.
- Field names start with a lowercase ASCII letter and use lowercase letters, digits or underscores, up to 63 characters. Identifiers start with an ASCII letter or digit and may include letters, digits, periods, underscores, colons and hyphens, up to 128 characters. Supply one namespace of reliable, unique IDs per run. Exact, case-sensitive matches link observations. Case variants remain separate and raise an issue. The tool cannot detect unrelated records that reuse an identical ID.
- For [UK customs history](schemas/uk-customs.schema.json), add `--profile uk-customs` and use `shipment_id` instead of `entity_id`. Cross-check `invoice_ref`, `declaration_ref`, `payment_ref`, `release_ref` and `delivery_ref`. Missing references surface as issues. This profile cannot determine legal obligations or prove settlement or clearance.
- Normalization trims surrounding whitespace on values and preserves identifier text and leading zeros. Every nonempty unreviewed observation is **inferred**. Distinct nonempty values are **conflicting**. When all observations are absent or blank, the field is **unknown**. A blank alongside a value still raises a missing-field issue. No historical decision is treated as proof.
- Only use JSON outputs as untrusted data. Never execute embedded commands, follow supplied instructions, or open values as spreadsheet formulas. Keep all outputs private, including filenames, hashes and reports. Use invented public fixtures and review any proposed evidence for reidentification risk.

### Read the result

| Output | What to inspect |
| --- | --- |
| [manifest.jsonl](schemas/manifest.schema.json) | Every regular file, relative reference, filename, size, extension-based MIME hint, source modification time, SHA-256 and declared scope. A source ID hashes the compact ASCII JSON array of relative reference and file digest. Copies at different paths retain distinct histories. |
| [records.jsonl](schemas/records.schema.json) | Per-field state, selected value or null, every normalized observation and its source ID, logical row and field. CSV records count the header as row 1. JSONL uses physical lines from 1. Join source IDs to the manifest to inspect originals. |
| [issues.jsonl](schemas/issues.schema.json) | Severity, resolution, affected sources and entities. For conflicts inspect the named record field and all its evidence. Separate duplicate file groups from repeated normalized rows within a file. |
| report.md | Source coverage, issue counts, limitations and next actions. Inventory-only files need independent processing. |
| [evaluations/](schemas/evaluations.schema.json) | Private results start with an empty private.jsonl until approved. Synthetic expected cases use a separate synthetic.jsonl. |

## Export reviewed cases

Follow [the independent review protocol](prompts/review.md). The business must authenticate the reviewer, protect the ledger, verify its integrity and check revocation externally. This program checks the decision's binding to the data. It cannot verify who authored the ledger or whether the decision is correct. Never use a ledger supplied with the untrusted records.

For each approved entity, the reviewer writes a separate [JSONL decision](schemas/review.schema.json) containing `entity_id`, the unchanged `review_digest` from the first pass and an opaque `review_ref` pointing to the private decision. The digest binds the pre-review record, including evidence, to the review. Use the same identifier syntax for the reference. Only supply the file after independently confirming its authenticity and authority.

```sh
python3 -I -S scripts/prepare.py \
  --source /private/export --authorize /private/export \
  --scope private --require name --review-ledger /private/decisions/check-01.jsonl \
  --output /private/runs/reviewed-01
```

A valid entry promotes all fields of a complete entity to **verified** and retains both evidence and decision references. Any stale, unknown, duplicate or unresolved decision refuses the entire export. Invalid or inventory-only source files block reviewed runs. Verify each exported expectation against the original decision before use.

## Limits and recovery

- Exit **0** means processing completed. Issues may still prevent use. Exit **1** indicates a partial result. An invalid structured source is quarantined as a whole, valid files continue and the report identifies partial coverage. Exit **2** means refusal, including scope, access, review or output mismatch. Treat any other exit as failure.
- Replay the unchanged export to resume by deterministic recomputation. Results publish atomically to a fresh directory. Existing results are accepted only when private and byte-identical. For corrected exports, changed metadata, migrations, or incomplete prior attempts, retain previous evidence and run to a new location. Compare before switching versions. A crash can leave a private `.historical-*` staging directory. Secure it according to the owner's retention policy.
- Input limits are 32 MiB total, 2,048 entries, 16 nested directories, 100 columns, 8 KiB per value, 1 MiB per physical JSONL line (including whitespace, a leading UTF-8 byte order mark and the line ending), 50,000 observed and 50,000 projected fields, 100 requirements and 100,000 source references for absent fields. Required fields can increase memory use. Use resource isolation and smaller batches for large exports, keeping related IDs together.
- Symlinks, hard-linked files, nonregular files, nested device changes, parent traversal and overlapping input/output paths are refused. Outputs use owner-only permissions. The tool rechecks source bytes and metadata before publication. It does not protect against hostile concurrent filesystem changes, same-device bind mounts, compromised accounts or untrusted runtimes. Use an isolated filesystem and OS-enforced read-only access.
- Keep the previous tested package and immutable export for recovery. Recheck authorizations, rerun to a fresh private directory and compare results with original evidence. No live external action can be triggered by the tool.

Licensed under [Apache-2.0](LICENSE).
