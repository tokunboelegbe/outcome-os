# Rebuild the historical preparation ZIP

The [public prerelease](https://github.com/tokunboelegbe/outcome-os/releases/tag/historical-data-preparation-v0.1.0-rc.1)
offers two installation paths. The pinned GitHub commit archive and the locally
built ZIP contain the same 17 skill files under different directories. The two
archives have different checksums. Use the [corrected RC1 guide](HISTORICAL-RC1.md)
for the commit archive. Use the instructions below only to reproduce the separate builder ZIP.

## Choose the source before building

Use a trusted, complete Linux checkout with Git 2.29 or newer. Check the
builder and the intended source separately. Obtain the full commit ID from
the review record. Compare it to the intended checkout or release before
building. Neither the ZIP nor its companion checksum identifies the person
who approved the source.

An older builder could follow a Git directory inherited from a different
checkout. A tag could also take precedence over a branch of the same name.
In both cases the resulting ZIP could pass its own checksum. This revision
reads the repository beside the builder and resolves one exact selector
before reading the skill. It does not fetch missing objects.

| Intended source | Value for `--ref` |
| --- | --- |
| Reviewed release | Complete commit ID, 40 hexadecimal characters for SHA-1 or 64 for SHA-256 |
| Current checkout | `HEAD` or omit the option |
| Named local branch | `refs/heads/NAME` |
| Named local tag | `refs/tags/NAME`, including annotated tags |

Use a full commit ID for reproducible release work. Names can move. Replace
short names, abbreviated hashes and expressions such as `HEAD~1` with the
reviewed commit ID. An annotated tag's object ID differs from its commit ID.
Build from a regular clone or a registered linked worktree. A separate Git
directory without a worktree backlink requires a full commit ID. A copied
builder inside another checkout does not establish the source.

Start a fresh shell outside Git hooks and use the intended checkout.
The builder refuses inherited `GIT_DIR`, `GIT_COMMON_DIR`, `GIT_WORK_TREE`,
`GIT_IMPLICIT_WORK_TREE`, `GIT_OBJECT_DIRECTORY` and
`GIT_ALTERNATE_OBJECT_DIRECTORIES`, even when empty. On a refusal, retain
prior evidence. Check the selected revision, checkout and local objects
before trying a new destination. If an earlier build used an uncertain
source, set it aside. Compare a fresh build with independently trusted
bytes before installation. These checks assume trusted local Git metadata,
configuration and tools, with no concurrent changes. They do not establish
that the checkout belongs to a particular GitHub owner.

## Reproduce the published builder output

Use a full checkout containing the pinned source revision. Inspect the builder
revision separately. Use a trusted Linux directory on a local filesystem with
advisory locks, hard links and directory synchronization. Run from the repository
root with Python 3.11 or later, a POSIX shell and GNU coreutils. Use a
trusted, writable TMPDIR outside the checkout, or leave it unset for /tmp.
Use paths without line breaks. Run the complete block in a fresh shell.
Keep the output private because it includes local paths.

An earlier example could verify both checksums and then run 12 tests from a
different installation selected through CDPATH. This example ignores that
search path and names the extracted test file directly. If an earlier test
ran in an uncertain directory, keep its evidence and repeat from scratch.

```sh
sh <<'REBUILD'
set -eu
unset CDPATH
umask 077
revision=3db8e7dd99df629b0280e51c956289077e098de8
parent=$(python3 -I -S -B - "${TMPDIR:-/tmp}" <<'CHECK'
from pathlib import Path
import sys
try:
    root, parent = Path.cwd(), Path(sys.argv[1]).resolve(strict=True)
    valid = parent.is_dir() and parent != root and root not in parent.parents
except (OSError, RuntimeError):
    valid = False
if not valid:
    sys.exit("Choose a temporary directory outside the repository.")
if any(c in str(p) for p in (root, parent) for c in "\r\n"):
    sys.exit("Use paths without line breaks.")
print(parent)
CHECK
)
build_dir=$(mktemp -d -- "$parent/rebuild.XXXXXXXX")
printf 'Inspect this directory after the run %s\n' "$build_dir"
python3 -I -S -B tools/package_skill.py "$build_dir" --ref "$revision"
cd -P -- "$build_dir"
sha256sum -c SHA256SUMS
echo '1dd7898f9c4669e708b5d7792928606a3117bb70b138dc0dbc06f17dd4ee2ed4  historical-data-preparation-0.1.0.zip' | sha256sum -c -
python3 -I -S -B -m zipfile -e historical-data-preparation-0.1.0.zip .
export TMPDIR="$build_dir"
python3 -I -S -B ./historical-data-preparation/tests/test_prepare.py -v
REBUILD
```

Require exit 0, both checksum checks, all 12 passing tests and an unchanged
17-file installation. Use only the bundled synthetic inputs. Keep any failure
for inspection and retry in a new directory. Compare the printed path and
extracted files with the intended copy before continuing. The expected
digest above applies only to this builder output for the reviewed skill tree
`581034cd1a1a9b667be81535d64593e35eb019f9`. The release commit and both CI
heads share that tree. They are separate commits. A passing trial of this
builder cannot prove that a new candidate passed hosted checks.

## Publish and recover local files safely

This checkout stages the ZIP and checksum privately. It reads each staged file
back and checks its Git blob ID against the selected tree. A Git blob ID is used
for content comparison. The SHA-256 of the distribution still needs comparison
with an independently trusted digest.

Use a fresh empty destination and one explicit revision. The command rejects
nonempty directories. Library callers using `build()` can retain unrelated
entries for compatibility. Neither mode replaces an existing archive or checksum.
The final archive appears only after the checksum is in place. A hard stop can
leave a staging directory, a checksum without an archive, or a completed pair
without a success message. The two filenames do not form an atomic transaction.

Treat any failed or interrupted run as unconfirmed. Preserve the directory,
check the intended source and rerun in a different empty directory. Inspect the
exit status, digest, contents and test results together. The original builder
can leave a readable partial ZIP even when the command fails. Never install a
leftover ZIP or rely on a checksum alone. This tool does not upload files,
authenticate approvals or protect against a hostile writer in the destination.

## Check the default build against the tested checkout

The installation test uses the committed skill at HEAD. Running tests on edited
files can therefore exercise a different skill from the one in the ZIP. Before
reviewing a candidate, record its full commit and use a clean, trusted checkout
of that exact revision. Keep older outputs separate.

Run from the checkout root on Linux with Python 3.11 or newer.

```sh
git rev-parse --verify HEAD
python3 -I -S -B -m unittest discover -s tests -p test_archive_identity.py -v
```

The check compares the builder and skill inputs in the index and working
directory with the commit, then compares the default ZIP with every committed
skill file and checks the checksum. It ignores untracked files excluded by Git.
It assumes a trusted Git configuration and no concurrent writers. Do not use
this check to authenticate an installed project or approve a release.

If the inputs differ, preserve the attempted build and changes. Use a separate
clean checkout of the intended commit and a new empty output folder. Repeat
the build and run the extracted tests. Check the installed files and synthetic
results independently. A matching version string alone cannot identify a build.
For deliberate rebuilds from a different revision, compare with that explicit
source and its trusted release digest separately.
