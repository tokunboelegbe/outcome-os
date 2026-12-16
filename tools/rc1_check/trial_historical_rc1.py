"""Run only the public synthetic RC1 sample in a new, private Linux directory."""
import ast
from datetime import datetime, timezone
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import runpy
import stat
import subprocess
import sys
import time


HELPERS = {
    "compare_historical_install.py": "383e7d0b640ed5ca809de7912b28e6b8894d0b2fdc4f29dfe0e2ba1aa7064744",
    "trace_historical_sample.py": "1fd2b7f08ba4ff64af3e3139c1eec2cdce702cadab44fc55a00036c017887ede",
}
SKILL = Path("skill")
SAMPLE = SKILL / "examples/synthetic"


def require(condition):
    if not condition:
        raise ValueError("unconfirmed")


def digest(data):
    return sha256(data).hexdigest()


def helper(name):
    # Treat the entire companion directory as trusted, reviewed and quiescent.
    path = Path(__file__).resolve().with_name(name)
    require(stat.S_ISREG(path.lstat().st_mode) and digest(path.read_bytes()) == HELPERS[name])
    return runpy.run_path(str(path))


def check_tests(log, original):
    classes = [n for n in ast.parse(original).body if isinstance(n, ast.ClassDef)
               and n.name == "Preparation"]
    require(len(classes) == 1)
    names = [f.name for f in classes[0].body
             if isinstance(f, ast.FunctionDef) and f.name.startswith("test_")]
    require(len(names) == len(set(names)) == 12)
    expected = [f"{name} (test_prepare.Preparation.{name}) ... ok" for name in names]
    lines = log.decode("utf-8").splitlines()
    require(sorted(lines[:12]) == sorted(expected))
    require(len(lines) == 17 and lines[12:14] == ["", "-" * 70])
    require(re.fullmatch(r"Ran 12 tests in [0-9]+(?:[.][0-9]+)?s", lines[14]))
    require(lines[15:] == ["", "OK"])
    return sorted(names)


def persist(stream, record):
    stream.write(json.dumps(record, sort_keys=True, separators=(",", ":")) + "\n")
    stream.flush()
    os.fsync(stream.fileno())


def observe(journal, phase, status, **details):
    now = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
    persist(journal, dict(at=now, phase=phase, status=status, **details))


def launch(journal, phase, cwd, args):
    log = Path(phase + ".log")
    env = dict(HOME=str(Path.cwd()), TMPDIR=str(Path.cwd() / "tmp"),
               PATH=os.defpath, LC_ALL="C.UTF-8", NO_COLOR="1")
    with log.open("xb") as output:
        observe(journal, phase, "start", cwd=str(cwd), args=args)
        start = time.monotonic_ns()
        result = subprocess.run([sys.executable, "-I", "-S", "-B", *args],
                                env=env, cwd=cwd, stdin=subprocess.DEVNULL,
                                stdout=output, stderr=subprocess.STDOUT, timeout=180)
        elapsed = time.monotonic_ns() - start
    content = log.read_bytes()
    observe(journal, phase, "exit", returncode=result.returncode,
            elapsed_ns=elapsed, log_sha256=digest(content))
    require(result.returncode == 0)
    return content


def inputs(files):
    return {name: (digest(data), info.st_mtime_ns)
            for name, (data, info) in sorted(files.items())}


def capture(trace, folder):
    data, _ = trace["results"](folder)
    return {k: digest(v) for k, v in sorted(data.items())}


def trial(install, trace, files, journal):
    SKILL.mkdir(mode=0o700)
    Path("tmp").mkdir(mode=0o700)
    for name, content in files.items():
        require(not Path(name).is_absolute() and ".." not in Path(name).parts)
        target = SKILL / name
        target.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        with target.open("xb") as stream:
            stream.write(content)

    def snapshot():
        install["compare"](SKILL, files)
        return inputs(trace["read_folder"](SAMPLE, trace["SOURCES"])[0])

    initial = snapshot()
    observe(journal, "install", "matched", files=len(files), archive=install["ARCHIVE"],
            inputs=initial, python=sys.version.split()[0])
    log = launch(journal, "tests", SKILL, ["-m", "unittest", "discover", "-s", "tests", "-v"])
    methods = check_tests(log, files["tests/test_prepare.py"])
    require(snapshot() == initial)
    observe(journal, "tests", "checked", methods=methods)
    outputs = {}
    for phase in ("first", "replay"):
        folder = Path(phase)
        require(not os.path.lexists(folder))
        launch(journal, phase, Path("."), [
            "skill/scripts/prepare.py", "--source", str(SAMPLE), "--authorize", str(SAMPLE),
            "--scope", "synthetic", "--output", phase])
        require(snapshot() == initial)
        outputs[phase] = capture(trace, folder)
        observe(journal, phase, "captured", inputs=initial, outputs=outputs[phase])

    proof = trace["explain"](SAMPLE, Path("first"), Path("replay"))
    require(outputs["first"] == outputs["replay"] and proof["matching_files"] == 5)
    for phase, hashes in outputs.items():
        require(capture(trace, Path(phase)) == hashes)
    require(snapshot() == initial)
    report = dict(scope="synthetic", commit=install["COMMIT"], archive_sha256=install["ARCHIVE"],
                  files_matched=len(files), tests=methods, runs=outputs, sources=initial,
                  comparison=proof, evidence="local-observation-only")
    with Path("result.json").open("x", encoding="utf-8") as stream:
        persist(stream, report)
    observe(journal, "trial", "complete", result_sha256=digest(Path("result.json").read_bytes()))


def main(args):
    try:
        require(sys.platform == "linux" and sys.version_info >= (3, 11))
        require(sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode)
        require(len(args) == 2 and args[0].strip())
        require(re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,79}", args[1]))
        install, trace = (helper(name) for name in HELPERS)
        files = install["reference"](install["archive_path"](args[0]))
        os.umask(0o077)
        os.mkdir(args[1], mode=0o700)
        os.chdir(args[1])
        with Path("journal.jsonl").open("x", encoding="utf-8") as journal:
            try:
                trial(install, trace, files, journal)
            except (Exception, KeyboardInterrupt):
                observe(journal, "trial", "incomplete")
                raise
    except (Exception, KeyboardInterrupt):
        print("Unconfirmed. Check the trusted kit, pinned RC1 ZIP and fresh folder. "
              "Keep failed attempts private.", file=sys.stderr)
        return 2
    print("Local synthetic trial completed. Inspect the private journal and result before use.")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
