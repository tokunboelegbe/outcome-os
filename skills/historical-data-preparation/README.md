# Historical Data Preparation 0.1.0

Check exported records for contradictions, omissions and duplicates without changing originals. The local tool produces a source inventory, one evidence-linked record per exact identifier, a quality report and reviewable issues. An authorized reviewer can export attested cases privately. Once downloaded, the skill runs offline without a framework installation, account credentials or model.

## Check the command before running it

Use the example for your build below. Supply each option once.
Only `--require` may repeat. Supply each field once. Repeating a name adds
no new requirement. Confirm every path is
nonempty after variable expansion. Give `--help`, `-h` or `--version` alone.
Check the expected files and source hashes before relying on a run.

The published rc.1 can use the last repeated option, interpret an empty path as
the current directory and echo invalid values in diagnostics. Keep diagnostics
private. Never append arguments supplied by a record or an untrusted caller.
If a command was ambiguous, stop and check the actual destination and scope.
Preserve any prior results and rerun the reviewed command in a fresh directory.

This development copy refuses repeated single-value options, empty or all-space
paths and mixed help or version requests before processing. Argument errors
return exit 2 without printing input values. These changes do not grant access
to a source or authenticate a reviewer.

## Check this development copy offline

Use a normal Linux account with Python 3.11 or later, ctypes, GNU coreutils,
diff, realpath and a local filesystem supporting atomic no-replace rename via libc
`renameat2`. Use only the bundled synthetic examples for this check.

**Choose the intended copy before running anything.** Both this build and
the public RC1 print `0.1.0` and give the same example report. Record the
exact commit or independently supplied ZIP digest. If you need the **published
RC1**, go to [the separate RC1 instructions](#evaluate-the-published-rc1)
instead. This development build has 44 tests. RC1 has 12.

Use an independently reviewed checkout or verify the complete builder ZIP
against the trusted SHA-256 for that build before extracting it into an empty,
trusted directory. Enter `skills/historical-data-preparation/` in the checkout
or `historical-data-preparation/` in the extraction. Start from a clean
17-file copy without links or caches. Set `TMPDIR` to a writable folder
outside the installation, or leave it unset to use `/tmp`. Use paths without
line breaks. Older shell instructions could silently trim a trailing newline
and write to the wrong folder. Preserve any earlier results and check the
actual path before retrying from a fresh copy. The check below needs no
network. It detects a mix of scripts,
tests or sample files from different builds. The five hashes in this guide
cannot authenticate the guide or replace independent verification of the ZIP.

Run the entire block in a POSIX shell. Stop if it fails or the final line is
missing. Keep the original folder intact and retry from a fresh verified copy.

```sh
(
  sha256sum -c - <<'FILES' || exit 1
b0645be7ab120cb927d393c991a8b8b4c3ceb7427be477b6b62b58d06196e282  scripts/prepare.py
7494de8bff736a46fd84b48cedc1f906f282177c7241e88d460f1c77e45aed21  tests/test_prepare.py
8c094a053ec261a62e6218f5a757c95d638b1315421927fba6015f8461c84c3a  examples/synthetic/copy.csv
8c094a053ec261a62e6218f5a757c95d638b1315421927fba6015f8461c84c3a  examples/synthetic/intake.csv
2f883dd30b4c523b6388319f55f20a8260a1f59cfe4860d7006bc4557db22eef  examples/synthetic/update.jsonl
FILES
  temp=$(python3 -I -S -B - "${TMPDIR:-/tmp}" <<'SCRATCH'
from pathlib import Path
import sys
root = Path.cwd()
temp = Path(sys.argv[1]).resolve(strict=True)
if not temp.is_dir() or root == temp or root in temp.parents:
    sys.exit("Choose temporary storage outside the working directory.")
if any(c in str(p) for p in (root, temp) for c in "\r\n"):
    sys.exit("Use paths without line breaks.")
print(temp)
SCRATCH
) || exit 1
  demo=$(mktemp -d -- "$temp/historical.XXXXXXXX") || exit 1
  export TMPDIR="$demo"
  python3 -I -S -B scripts/prepare.py --version || exit 1
  python3 -I -S -B tests/test_prepare.py -v || exit 1
  for run in first second; do
    python3 -I -S -B scripts/prepare.py \
      --source examples/synthetic --authorize examples/synthetic \
      --scope synthetic --output "$demo/$run" || exit 1
  done
  diff -r "$demo/first" "$demo/second" || exit 1
  cat "$demo/first/report.md" || exit 1
  printf 'Development sample matched twice. Results in %s\n' "$demo"
)
```

Require all five hash checks, **44 passing tests**, two matching results and
five files per result. The report should show three sources, two entities,
one duplicate group, one missing field and one conflicting field. Compare
`records.jsonl` and `evaluations/synthetic.jsonl`. The contradictory status
on SYNTHETIC-A stays null with both observations retained. SYNTHETIC-B has an
unknown status. Synthetic mode checks the exact filenames and bytes, including
LF line endings. The `-B` option prevents new bytecode files. It cannot remove
stale ones. Recheck the installation against the original archive afterward.

## Evaluate the published RC1

The [public prerelease](https://github.com/tokunboelegbe/outcome-os/releases/tag/historical-data-preparation-v0.1.0-rc.1)
is for synthetic evaluation only. In a separate empty directory download the
[pinned GitHub commit ZIP](https://github.com/tokunboelegbe/outcome-os/archive/b429eb420a23fa15e0b8fd806b7a360ae2c1df6d.zip)
as `component.zip`. Use the exact commit archive. Tag archives and locally
built ZIPs have different checksums. Run this separate block from the folder
containing only that download. Use temporary storage outside that directory
and paths without line breaks.

```sh
(
  echo '87098f4d6cb8fef6980667a652faf23d81cb45173d82c7ac858c2ddf6de91fcc  component.zip' | sha256sum -c - || exit 1
  temp=$(python3 -I -S -B - "${TMPDIR:-/tmp}" <<'SCRATCH'
from pathlib import Path
import sys
root = Path.cwd()
temp = Path(sys.argv[1]).resolve(strict=True)
if not temp.is_dir() or root == temp or root in temp.parents:
    sys.exit("Choose temporary storage outside the working directory.")
if any(c in str(p) for p in (root, temp) for c in "\r\n"):
    sys.exit("Use paths without line breaks.")
print(temp)
SCRATCH
) || exit 1
  workspace=$(mktemp -d -- "$temp/historical.XXXXXXXX") || exit 1
  export TMPDIR="$workspace"
  python3 -I -S -B -m zipfile -e component.zip "$workspace" || exit 1
  cd "$workspace/outcome-os-b429eb420a23fa15e0b8fd806b7a360ae2c1df6d/skills/historical-data-preparation" || exit 1
  python3 -I -S -B scripts/prepare.py --version || exit 1
  python3 -I -S -B tests/test_prepare.py -v || exit 1
  python3 -I -S -B scripts/prepare.py \
    --source examples/synthetic --authorize examples/synthetic \
    --scope synthetic --output "$workspace/result" || exit 1
  cat "$workspace/result/report.md" || exit 1
  printf 'RC1 sample completed. Results in %s/result\n' "$workspace"
)
```

Expect **12 passing tests** and the same sample counts. RC1 skips blank JSONL
lines before checking their length. This development copy checks the byte
limit first. Keep the two sets of evidence separate.

For optional agent installation see [host guidance](prompts/agents.md) and
[the skill instructions](SKILL.md). Test each host separately.

## Linux access for a specific export

Use a normal, unprivileged Linux account. Run the development copy’s 44 tests
under that account. One test checks that Linux actually denies reads and
directory lookups on disposable fixtures. An account with privileges that
override those denials cannot establish the result.

An operator may have permission to reach an approved folder by name without
permission to list its parent. For example, the operator may be able to open
`/exports/approved` without seeing the other names in `/exports`. The published
RC1 can refuse this layout because it requests read access to every parent.
Keep restrictions in place. For the RC1 trial, use the bundled sample in a
new workspace the operator controls.

This development copy uses search permission to walk the exact directory
path. The selected source and all its subdirectories must still allow listing
and traversal. Every input file must be readable. A separately authorized
ledger needs a readable file at its exact path. Its siblings need no listing.
Use a separate, trusted, readable and writable output parent. Links and
parent traversal remain prohibited.

If access fails, stop. Check the approved path and the account’s actual
permissions. Keep prior outputs and retry with a fresh destination only
after correcting the cause. Do not expand the grant or run as administrator
to make an access check pass.

If the account's file creation mask prevents it from opening its own
staging directory, preparation stops. This build removes the new empty
directory on that failure. Earlier builds can leave an empty folder after
each attempt. Preserve prior folders for the owner to inspect. Do not
relax permissions or retry until the owner has checked the workspace.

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

### Check for repeated CSV headers

Joining exports can put a second header among the data rows. The public RC1
can count that header as another entity and report no issue. In this example,
two data rows and the second header produce three distinct identifiers.

```csv
entity_id,status
SYNTHETIC-A,pending
entity_id,status
SYNTHETIC-B,complete
```

This development build keeps row 3 and marks the identifier `entity_id`
as ambiguous. Look for `ambiguous_join` in `issues.jsonl` and check the
source and logical row in `records.jsonl`. An ambiguous identifier cannot
be exported as a reviewed case. The distinct count includes it.

The check compares each complete CSV record with the column labels,
including `entity_id` or `shipment_id`. Identifier text must match exactly.
The other fields use normal value trimming. Quoted multiline text counts
as part of one record. A real row could match all labels. Check the original
record independently before deciding what the row means.

**If the same labels appear in a different order**, values that follow can
land in the wrong fields. For example, after `status,entity_id`, the row
`open,SYNTHETIC-B` could give a record the identifier `open`. This build
quarantines the whole affected file. Check the `invalid_source` issue for
the logical record number, counting the initial header as record 1.
Other valid sources still contribute to the partial report (exit 1).
Reviewed export is blocked for the batch. Renamed or incomplete headers
and shifts without a header can escape detection. Inspect each boundary.

Preserve originals, earlier reports and decisions. Check prior counts and
withhold affected cases. Ask the source owner for separate corrected exports
if necessary, run in a fresh folder and obtain a new independent review.

### Keep CSV values in their original fields

Use commas between fields. Start a quoted field immediately after a comma
or at the start of a record. Inside a quoted field, double each literal
double quote. Quote any value that contains a comma, double quote or line
break. Put any spaces you need inside the quotes. These rules follow
[the quoting rules in RFC 4180 section 2](https://www.rfc-editor.org/rfc/rfc4180#section-2).
The reader also accepts LF and CR record endings.

For a file with header `entity_id,note,status,tail`, the valid row
`A,"note,ready,end",,` keeps the whole note and leaves both other fields
unknown. In RC1 a space before the opening quote in
`A, "note,ready,end"` can produce a status of `ready` from the note alone.

This build quarantines the entire malformed source. Keep the original and
any earlier reports. Check suspect statuses against the original rows,
including any decisions based on those values. Ask the source owner for a
correctly escaped export. Repeat in a new directory and obtain fresh review
before using corrected results.

### Check hidden source files

Check every approved file against the manifest, including hidden files.
With RC1, a file named `..csv` can contribute a conflicting value on Python
3.11–3.13 and appear as inventory only on 3.14–3.15. The remaining value
can then look undisputed. A malformed hidden export can also lose its
invalid-source warning. An inventory-only file blocks a reviewed export.

This development build uses the final dot in the filename when at least
one character precedes it. That character can itself be a dot. Names
such as `..csv`, `...JSONL` and `.old.csv` identify structured sources.
Names such as `.csv`, `notes.csv.` and `notes.csv.txt` remain inventory
only. The same extension rule identifies PDF and EML files for inventory.

Keep the original filenames, earlier results and review decisions. Compare
the manifest's file types, source counts, field evidence and issues in a
fresh run. Obtain independent review of any changed result before reuse.

### Compare values with invisible characters

The public RC1 can treat two distinct observations as identical. For example,
a CSV value of `complete` and a JSON value of `"complete\u001f"` can look
the same after the old reader trims the last character. A missing conflict
can then affect a review decision. In one file this can also look like a
repeated row.

This development build trims surrounding characters from the
[Unicode 17 White_Space list](https://www.unicode.org/Public/17.0.0/ucd/PropList.txt).
It retains information separators U+001C through U+001F when they accompany
text in CSV or JSON strings. The example now has two observations, a
conflict and a null selected status. A cell made entirely of whitespace
and these separators still counts as missing. Identifier rules are unchanged.

Inspect the escaped values and both source rows in a private text viewer.
Set affected results aside. Preserve the original exports and decisions.
Run a fresh comparison in a new folder and obtain independent review of
any changed evidence before reusing a case. Do not edit the old digest.

### Check apparently blank JSONL lines

For exports and decision ledgers, a blank physical line may contain only
spaces, horizontal tabs, carriage returns and line feeds. These are the
[JSON whitespace characters](https://www.rfc-editor.org/rfc/rfc8259#section-2).
The first line can start with a UTF-8 byte order mark. Each line still counts
toward physical row numbers and the byte limit. This rule applies outside
quoted values. See the field comparison rules above for text inside strings.

The public RC1 can silently ignore other separators on an otherwise empty
line, including a record separator or a nonbreaking space. A malformed file
can then appear complete. This development build quarantines the entire
affected source and marks the batch partial. It refuses a malformed decision
ledger without creating a reviewed export. Preserve earlier inputs and
results. Ask the source owner to check the original and supply a corrected
export or a newly authorized decision file. Never strip characters from a
signed or reviewed file to make it pass. Use a fresh destination.

### Read the result

| Output | What to inspect |
| --- | --- |
| [manifest.jsonl](schemas/manifest.schema.json) | Every regular file, relative reference, filename, size, extension-based MIME hint, source modification time, SHA-256 and declared scope. A source ID hashes the compact ASCII JSON array of relative reference and file digest. Copies at different paths retain distinct histories. |
| [records.jsonl](schemas/records.schema.json) | Per-field state, selected value or null, every normalized observation and its source ID, logical row and field. CSV records count the header as row 1. JSONL uses physical lines from 1. Join source IDs to the manifest to inspect originals. |
| [issues.jsonl](schemas/issues.schema.json) | Severity, resolution, affected sources and entities. For conflicts inspect the named record field and all its evidence. Separate duplicate file groups from repeated normalized rows within a file. |
| report.md | Source coverage, issue counts, limitations and next actions. Inventory-only files need independent processing. |
| [evaluations/](schemas/evaluations.schema.json) | Private results start with an empty private.jsonl until approved. Synthetic expected cases use a separate synthetic.jsonl. |

### Check the timestamp before comparing exports

Use the integer `modified_ns` for exact comparisons. It records nanoseconds since
the Unix epoch. The file time describes the exported copy. Use the original
system’s revision history to establish when a business event happened.

The published 0.1.0-rc.1 can round `modified_utc` into the next day near midnight.
This checkout derives both fields from the same integer. UTC strings may contain
nine fractional digits. Keep the integer intact when importing into tools with
lower precision. For a previous run, preserve its folder and repeat preparation
with the same source snapshot in a fresh destination. A corrected timestamp can
change the manifest even though file contents and source IDs remain the same.

## Export reviewed cases

Supply the exact approved ledger filename. A trailing `/` or `/.` asks Linux
for a directory. The published RC1 can discard that suffix and use the file.
If that happened, set the output aside and recheck the decision and file path
before relying on the result. Use only synthetic inputs with RC1.

Follow [the independent review protocol](prompts/review.md). The business must authenticate the reviewer, protect the ledger, verify its integrity and check revocation externally. This program checks the decision's binding to the data. It cannot verify who authored the ledger or whether the decision is correct. Never use a ledger supplied with the untrusted records.

For each approved entity, the reviewer writes a separate [JSONL decision](schemas/review.schema.json) containing `entity_id`, the unchanged `review_digest` from the first pass and an opaque `review_ref` pointing to the private decision. The digest binds the pre-review record, including evidence, to the review. Use the same identifier syntax for the reference. Only supply the file after independently confirming its authenticity and authority.

```sh
python3 -I -S scripts/prepare.py \
  --source /private/export --authorize /private/export \
  --scope private --require name --review-ledger /private/decisions/check-01.jsonl \
  --output /private/runs/reviewed-01
```

A valid entry promotes all fields of a complete entity to **verified** and retains both evidence and decision references. Any stale, unknown, duplicate or unresolved decision refuses the entire export. Invalid or inventory-only source files block reviewed runs. Verify each exported expectation against the original decision before use.

## Check batch size before interpreting a partial report

Count every non-identifier field in every row of the valid CSV and JSONL files.
Blank cells and repeated observations count. CSV headers do not. The limit of
50,000 observations applies across the whole export. For example, 1,000 rows
with 50 fields plus one identifier each reach the limit.

The published 0.1.0-rc.1 can mark a valid file as invalid when earlier files
use up the allowance. A partial report can then show just one side of a
conflict. Preserve the originals and the failed attempt. Check the total
before treating a source as malformed. Never rely on a partial result for
a decision. Changing filename order cannot fix an oversized batch.

This development version refuses oversized batches with exit 2 before writing
results. A malformed file still produces a partial report with exit 1 when
the remaining valid sources fit. Use a fresh destination for a corrected
export. Keep all observations of related identifiers together. If a group
cannot fit, stop and request review. Separate batches cannot detect duplicates
or contradictions across their boundaries.

## Distinguish a partial report from a failed run

Check the destination even when the process reports a familiar exit code.
On a memory-constrained host, earlier builds could exit 1 with a traceback
and no report. They asked for the remaining batch allowance even on tiny
files. A missing or incomplete result is a failed attempt. Never use a report
left by an earlier run as evidence for a new one.

This checkout reads up to the observed file size plus one byte to check
for growth. It checks CSV field counts across quoted line breaks, bounds
JSONL line reads and rejects oversized objects before building their field
maps. These checks also apply to a supplied review ledger. The 32 MiB input
limit is a file budget. Python, decoded fields, evidence and outputs need
additional memory. No minimum host memory is guaranteed.

If the process catches a memory failure during preparation it refuses with
exit 2. An operating system kill or interpreter startup failure can produce
a different result. Keep the diagnostics private. Preserve the inputs and
any existing outputs. Retry with enough memory in a fresh directory. For a
partial result, require an explicit partial report, the full file inventory,
records, issues and the evaluation file. Trace each invalid source to its
manifest entry. A partial batch cannot produce reviewed cases.

## Limits and recovery

- Exit **0** means processing completed. Issues may still prevent use. Exit **1** indicates a partial result. An invalid structured source is quarantined as a whole, valid files continue and the report identifies partial coverage. Exit **2** means refusal, including scope, access, review or output mismatch. Treat any other exit as failure.
- Replay the unchanged export to resume by deterministic recomputation. Results publish atomically to a fresh directory. Existing results are accepted only when private and byte-identical. For corrected exports, changed metadata, migrations, or incomplete prior attempts, retain previous evidence and run to a new location. Compare before switching versions. A crash can leave a private `.historical-*` staging directory. Secure it according to the owner's retention policy.
- Input limits are 32 MiB total, 2,048 entries, 16 nested directories, 100 columns, 8 KiB per value, 1 MiB per physical JSONL line (including whitespace, a leading UTF-8 byte order mark and the line ending), 50,000 observed and 50,000 projected fields, 100 distinct required fields and 100,000 source references for absent fields. Required fields can increase memory use. Use resource isolation and smaller batches for large exports, keeping related IDs together.
- Symlinks, hard-linked files, nonregular files, nested device changes, parent traversal and overlapping input/output paths are refused. Outputs use owner-only permissions. The tool rechecks source bytes and metadata before publication. It does not protect against hostile concurrent filesystem changes, same-device bind mounts, compromised accounts or untrusted runtimes. Use an isolated filesystem and OS-enforced read-only access.
- Keep the previous tested package and immutable export for recovery. Recheck authorizations, rerun to a fresh private directory and compare results with original evidence. No live external action can be triggered by the tool.

Licensed under [Apache-2.0](LICENSE).
