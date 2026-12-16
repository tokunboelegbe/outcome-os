# Try Historical Data Preparation RC1 offline

Use only the bundled synthetic example. RC1 can count a repeated CSV header as an entity without warning. Keep private records out of this trial.

**Correction to the earlier instructions.** If a shell conditional wrapped the old block, it could hide a failed checksum or test. A report alone cannot establish a pass. Keep the old result and repeat any uncertain trial in a fresh folder. The earlier command ran the sample once. This one runs it twice against the same three files.

## 1. Download the pinned archive

Use an unprivileged Linux account with trusted tools, CPython 3.11 or later, the standard library including ctypes, and libc with `renameat2`. Use a new, private, empty directory on a local filesystem. Allow no concurrent writers. Review the [source](https://github.com/tokunboelegbe/outcome-os/tree/b429eb420a23fa15e0b8fd806b7a360ae2c1df6d/skills/historical-data-preparation) first.

Save [the standalone commit ZIP](https://github.com/tokunboelegbe/outcome-os/archive/b429eb420a23fa15e0b8fd806b7a360ae2c1df6d.zip) as `component.zip` in that directory. The GitHub tag downloads and locally built packages have different checksums. Alternatively, run this download command once in the empty directory. Stop on any error.

```sh
(set -C && curl -q -fLsS --proto '=https' --max-filesize 1048576 'https://github.com/tokunboelegbe/outcome-os/archive/b429eb420a23fa15e0b8fd806b7a360ae2c1df6d.zip' > component.zip)
```

## 2. Test and compare two fresh outputs

Disconnect from the network. In the directory with `component.zip`, run this whole block in Bash or Dash, including the final `PY`. It checks the ZIP before extraction and refuses to reuse `trial`. Keep that folder for review even on failure.

```sh
python3 -I -S -B - <<'PY'
from hashlib import sha256
from io import BytesIO
from pathlib import Path
import ast, os, re, subprocess, sys, zipfile

def require(ok, reason):
    if not ok:
        raise SystemExit(reason)

os.umask(0o077)
archive = Path("component.zip")
require(archive.is_file() and not archive.is_symlink(), "Expected a regular component.zip")
with archive.open("rb") as stream:
    blob = stream.read(1048577)
require(sha256(blob).hexdigest() == "87098f4d6cb8fef6980667a652faf23d81cb45173d82c7ac858c2ddf6de91fcc", "Wrong ZIP")
trial = Path("trial")
trial.mkdir()
skill = trial / "outcome-os-b429eb420a23fa15e0b8fd806b7a360ae2c1df6d/skills/historical-data-preparation"
sample = skill / "examples/synthetic"
with zipfile.ZipFile(BytesIO(blob)) as bundle:
    bundle.extractall(trial)
    originals = {p.name: bundle.read(p.relative_to(trial).as_posix()) for p in sample.iterdir()}
def snapshot(folder):
    return {p.relative_to(folder).as_posix(): p.read_bytes() for p in folder.rglob("*") if p.is_file()}

require(len(originals) == 3 and snapshot(sample) == originals, "Unexpected sources")
python = [sys.executable, "-I", "-S", "-B"]
suite = skill / "tests/test_prepare.py"
classes = [node for node in ast.parse(suite.read_bytes()).body
           if isinstance(node, ast.ClassDef) and node.name == "Preparation"]
require(len(classes) == 1, "Unexpected suite")
names = [node.name for node in classes[0].body
         if isinstance(node, ast.FunctionDef) and node.name.startswith("test_")]
require(len(names) == len(set(names)) == 12, "Expected 12 distinct tests")
tests = subprocess.run(python + [suite, "-v"],
                       stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
print(tests.stdout, flush=True)
tests.check_returncode()
expected = [f"{name} (__main__.Preparation.{name}) ... ok" for name in names]
lines = tests.stdout.splitlines()
require(len(lines) == 17 and sorted(lines[:12]) == sorted(expected), "Expected all 12 tests to pass")
require(lines[12:14] == ["", "-" * 70] and lines[15:] == ["", "OK"]
        and re.fullmatch(r"Ran 12 tests in [0-9]+(?:[.][0-9]+)?s", lines[14]), "Unexpected test log")
for name in ("first", "second"):
    subprocess.run(python + [skill / "scripts/prepare.py", "--scope", "synthetic",
                   "--source", sample, "--authorize", sample, "--output", trial / name], check=True)
    require(snapshot(sample) == originals, "Source changed")
files = snapshot(trial / "first")
require(set(files) == {"manifest.jsonl", "records.jsonl", "issues.jsonl", "report.md", "evaluations/synthetic.jsonl"},
        "Unexpected output files")
require(files == snapshot(trial / "second"), "Outputs differ")
require(sha256(files["records.jsonl"]).hexdigest() == "980c9db457b44efcf88ff69850fa02def6df7f85270b5ff0fb5fa7625e20ee6d", "Unexpected records")
print(files["report.md"].decode("utf-8"))
print("RC1 synthetic replay passed. 12 tests, 3 matching source contents, 5 matching file pairs.")
PY
```

Require exit code zero and the final **RC1 synthetic replay passed** line. If GitHub regenerates the ZIP or a check fails, stop. Preserve the files, have a maintainer check the archive against the commit and use a fresh directory for any retry. Never substitute a new checksum to clear an error.

This short check compares source contents at checkpoints. For file identity, timestamps and an on-disk journal, use the [separate offline checker](rc1_check/README.md) on a fresh trial.

## 3. Verify the result against the sources

Open `trial/first/records.jsonl` and `trial/first/issues.jsonl`. Both CSV files have identical contents. Row 2 gives SYNTHETIC-A a pending status, while the first JSONL line gives it complete. SYNTHETIC-B has no status in row 3 of either CSV. Expect two entities, one duplicate group, one conflict and one missing field. Both unresolved status values must be null. The manifest records modification times, so compare the two runs from the same extraction.

Report only a sanitized synthetic outcome on [issue 3](https://github.com/tokunboelegbe/outcome-os/issues/3). Keep logs and paths private. Record contract feedback separately on [issue 2](https://github.com/tokunboelegbe/outcome-os/issues/2). This check covers an offline example. It cannot establish consumer acceptance, live integration or authorization to process business data.

## Evidence and limits

- Skill version 0.1.0 at commit `b429eb420a23fa15e0b8fd806b7a360ae2c1df6d`, skill tree `581034cd1a1a9b667be81535d64593e35eb019f9`. The [original pull request checks](https://github.com/tokunboelegbe/outcome-os/actions/runs/49221130042) cover the skill. This procedure uses the existing 17 files and changes no skill code.
- Only CSV and JSONL are parsed. Other files are inventoried. See [input limits and recovery](https://github.com/tokunboelegbe/outcome-os/blob/b429eb420a23fa15e0b8fd806b7a360ae2c1df6d/skills/historical-data-preparation/README.md) for background. Use the instructions above for this archive. The separate [package builder](https://github.com/tokunboelegbe/outcome-os/blob/3db8e7dd99df629b0280e51c956289077e098de8/tools/package_skill.py) creates a different ZIP.
- No migration or live operations. Keep previous outputs and all originals. Independent review, authorization and isolation remain the operator’s responsibility.
