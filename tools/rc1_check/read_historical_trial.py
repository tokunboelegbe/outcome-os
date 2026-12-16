"""Read back a retained RC1 synthetic trial. Never run the installation or its logs."""
from datetime import datetime
from hashlib import sha256
from itertools import islice
import json
import os
from pathlib import Path
import re
import runpy
import stat
import sys


WRITER = "845c35c10214557ad2eb3d3d10c065420eab5d7da59a0d9e4e9e18f96d8a1f33"
LOGS = ("tests.log", "first.log", "replay.log", "result.json", "journal.jsonl")
ROOT = set(LOGS) | {"first", "replay", "skill", "tmp"}
SAMPLE = "skill/examples/synthetic"


def require(condition):
    if not condition:
        raise ValueError("unconfirmed")


def digest(data):
    return sha256(data).hexdigest()


def line(record):
    return json.dumps(record, sort_keys=True, separators=(",", ":")).encode("ascii") + b"\n"


def read_logs(root, install):
    with install["directory"](root) as fd:
        with os.scandir(fd) as entries:
            require({e.name for e in islice(entries, len(ROOT) + 1)} == ROOT)
        logs = {}
        for name in LOGS:
            size = os.stat(name, dir_fd=fd, follow_symlinks=False).st_size
            require(0 < size <= 8192)
            logs[name] = install["read_file"](fd, name, size)
    with install["directory"](root / "tmp") as fd:
        with os.scandir(fd) as entries:
            require(next(entries, None) is None)
    return logs


def check_journal(data, report, logs):
    # Recreate every expected record. Only the recorded clock, duration and
    # interpreter version lack independent counterparts among the saved files.
    rows = data.splitlines(keepends=True)
    require(len(rows) == 11)
    previous = None

    def expect(phase, status, **fields):
        nonlocal previous
        raw = rows.pop(0)
        observed = json.loads(raw)
        at = observed["at"]
        require(re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(?:\.[0-9]{6})?Z", at))
        stamp = datetime.fromisoformat(at)
        require(stamp.isoformat().replace("+00:00", "Z") == at)
        require(previous is None or previous <= stamp)
        if status == "exit":
            duration = observed["elapsed_ns"]
            require(type(duration) is int and 0 < duration < 2**63 and previous < stamp)
            # UTC is sampled outside the monotonic interval, at microsecond
            # resolution. Stop on inconsistent clocks, even after a clock step.
            gap = stamp - previous
            outer_us = (gap.days * 86400 + gap.seconds) * 1_000_000 + gap.microseconds
            require(duration <= outer_us * 1000 + 999)
            if phase == "tests":
                # The CPython runner shows seconds rounded to milliseconds.
                match = re.fullmatch(rb"Ran 12 tests in (0|[1-9][0-9]*)[.]([0-9]{3})s",
                                     logs["tests.log"].splitlines()[14])
                require(match)
                milliseconds = int(match[1]) * 1000 + int(match[2])
                require(milliseconds * 1_000_000 <= duration + 500_000)
            fields["elapsed_ns"] = duration
        if phase == "install":
            version = observed["python"]
            require(re.fullmatch(r"3\.(?:1[1-9]|[2-9][0-9])\.(?:0|[1-9][0-9]*)", version))
            fields["python"] = version
        previous = stamp
        # Exact bytes also reject duplicate keys, floats, booleans in place
        # of integers and loss of precision in nanosecond timestamps.
        require(raw == line(dict(at=at, phase=phase, status=status, **fields)))

    def command(phase, cwd, args):
        expect(phase, "start", cwd=cwd, args=args)
        expect(phase, "exit", returncode=0, log_sha256=digest(logs[phase + ".log"]))

    expect("install", "matched", archive=report["archive_sha256"],
           files=report["files_matched"], inputs=report["sources"])
    command("tests", "skill", ["-m", "unittest", "discover", "-s", "tests", "-v"])
    expect("tests", "checked", methods=report["tests"])
    for phase in ("first", "replay"):
        command(phase, ".", ["skill/scripts/prepare.py", "--source", SAMPLE, "--authorize",
                             SAMPLE, "--scope", "synthetic", "--output", phase])
        expect(phase, "captured", inputs=report["sources"], outputs=report["runs"][phase])
    expect("trial", "complete", result_sha256=digest(logs["result.json"]))
    require(not rows)


def check_test_log(tests):
    # str.splitlines accepts extra Unicode and ASCII control separators.
    # The pinned Linux suite emits only printable ASCII and LF.
    require(re.fullmatch(rb"[\x20-\x7e\n]*\n", tests))


def inspect(archive, root):
    # Load reviewed companions only from the trusted kit, never the trial folder.
    script = Path(__file__).resolve().with_name("trial_historical_rc1.py")
    require(stat.S_ISREG(script.lstat().st_mode) and digest(script.read_bytes()) == WRITER)
    writer = runpy.run_path(str(script))
    install = writer["helper"]("compare_historical_install.py")
    trace = writer["helper"]("trace_historical_sample.py")
    files = install["reference"](install["archive_path"](archive))
    logs = read_logs(root, install)
    install["compare"](root / "skill", files)
    source = root / SAMPLE
    inputs = writer["inputs"](trace["read_folder"](source, trace["SOURCES"])[0])
    tests = logs["tests.log"]
    check_test_log(tests)
    methods = writer["check_tests"](tests, files["tests/test_prepare.py"])
    require(logs["first.log"] == logs["replay.log"] == b"Prepared. Inspect report.md and issues.jsonl.\n")
    proof = trace["explain"](source, root / "first", root / "replay")
    runs = {phase: writer["capture"](trace, root / phase) for phase in ("first", "replay")}
    require(runs["first"] == runs["replay"] and proof["matching_files"] == 5)
    report = dict(scope="synthetic", commit=install["COMMIT"], archive_sha256=install["ARCHIVE"],
                  files_matched=len(files), tests=methods, runs=runs, sources=inputs,
                  comparison=proof, evidence="local-observation-only")
    require(logs["result.json"] == line(report))
    check_journal(logs["journal.jsonl"], report, logs)


def main(args):
    try:
        require(sys.platform == "linux" and sys.version_info >= (3, 11))
        require(sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode)
        require(len(args) == 2 and all(arg.strip() for arg in args))
        inspect(args[0], Path(args[1]))
    except (Exception, KeyboardInterrupt):
        print("Unconfirmed. Preserve the original trial and inspect it privately.", file=sys.stderr)
        return 2
    print("Saved RC1 files agree across 11 records, 17 installed files, 12 test entries "
          "and 5 output pairs. Execution, identity and acceptance remain unverified.")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
