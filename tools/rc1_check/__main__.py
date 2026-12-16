"""Offline Linux diagnostic for the public RC1 archive. Review the ZIP before use."""
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile
import json
import os
import runpy
import sys

# Unmodified E053 components. Check the outer file independently before executing it.
MODULES = {
    "compare_historical_install.py": "383e7d0b640ed5ca809de7912b28e6b8894d0b2fdc4f29dfe0e2ba1aa7064744",
    "read_historical_trial.py": "fa3cc2b93981ee69327737b67b64ee9a5c140829ca3bf152713e99ceeefa4ea4",
    "trace_historical_sample.py": "1fd2b7f08ba4ff64af3e3139c1eec2cdce702cadab44fc55a00036c017887ede",
    "trial_historical_rc1.py": "845c35c10214557ad2eb3d3d10c065420eab5d7da59a0d9e4e9e18f96d8a1f33",
}
ARCHIVE = "component.zip"
ROOT = Path("trial")
RUN = ROOT / "evidence"


def require(ok, message):
    if not ok:
        raise ValueError(message)


def unpack(folder):
    with ZipFile(sys.argv[0]) as app:
        require(sorted(app.namelist()) == sorted([*MODULES, "LICENSE", "README.md", "__main__.py"]),
                "Unexpected companion contents")
        for name, digest in MODULES.items():
            content = app.read(name)
            require(sha256(content).hexdigest() == digest, "Unexpected helper revision")
            with (folder / name).open("xb") as target:
                target.write(content)


def fingerprint(items):
    # Reading may change access time. Only compare identity, content and stable metadata.
    metadata = {
        name: [sha256(data).hexdigest(), st.st_dev, st.st_ino, st.st_size,
               st.st_mode, st.st_mtime_ns, st.st_ctime_ns]
        for name, (data, st) in items.items()
    }
    return (json.dumps(metadata, separators=(",", ":"), sort_keys=True) + "\n").encode("ascii")


def create(writer, install, trace, files):
    current = Path.cwd()
    ROOT.mkdir(mode=0o700)
    RUN.mkdir(mode=0o700)
    read = trace["read_folder"]
    first = None

    def observe(path, names):
        nonlocal first
        items, directory = read(path, names)
        if path == writer["SAMPLE"]:
            stamp = fingerprint(items)
            if first is None:
                first = stamp
                with (current / ROOT / "sources.json").open("xb") as f:
                    f.write(stamp)
                    f.flush()
                    os.fsync(f.fileno())
            require(stamp == first, "The source files changed")
        return items, directory

    try:
        os.chdir(RUN)
        with open("journal.jsonl", "x", encoding="utf-8") as journal:
            try:
                writer["trial"](install, dict(trace, read_folder=observe), files, journal)
                require(first is not None, "Missing source observation")
            except (Exception, KeyboardInterrupt):
                writer["observe"](journal, "trial", "incomplete")
                raise
    finally:
        os.chdir(current)


def check(reader, writer, install, trace):
    with install["directory"](ROOT) as fd:
        require(set(os.listdir(fd)) == {"sources.json", "evidence"}, "Unexpected trial folder")
    reader["inspect"](ARCHIVE, RUN)
    items, _ = trace["read_folder"](RUN / writer["SAMPLE"], trace["SOURCES"])
    stamp = fingerprint(items)
    with install["directory"](ROOT) as fd:
        require(install["read_file"](fd, "sources.json", len(stamp)) == stamp, "Source mismatch")


def main(args):
    phase = "checking the command and environment"
    try:
        require(sys.platform == "linux" and sys.version_info >= (3, 11), "Linux and Python 3.11+ required")
        require(sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode, "Use -I -S -B")
        require(args in ([], ["--inspect"]), "Use no arguments or --inspect")
        os.umask(0o077)
        if not args:
            phase = "reserving a fresh trial folder"
            require(not os.path.lexists(ROOT), "Existing trial")
        phase = "checking companion and component.zip"
        with TemporaryDirectory(prefix=".rc1-tools-", dir=Path.cwd()) as name:
            folder = Path(name).resolve()
            unpack(folder)
            writer = runpy.run_path(str(folder / "trial_historical_rc1.py"))
            reader = runpy.run_path(str(folder / "read_historical_trial.py"))
            install = writer["helper"]("compare_historical_install.py")
            trace = writer["helper"]("trace_historical_sample.py")
            files = install["reference"](Path(ARCHIVE))
            if not args:
                phase = "running tests and both preparations"
                create(writer, install, trace, files)
            phase = "checking the journal, original files and results"
            check(reader, writer, install, trace)
    except (Exception, KeyboardInterrupt):
        print("Unconfirmed while " + phase + ". Preserve the attempt and see README.md.", file=sys.stderr)
        return 2
    if args:
        print("Saved RC1 evidence matches. No new trial ran.")
    else:
        print("Fresh RC1 synthetic trial passed. 12 tests, 3 sources, 5 matching file pairs.")
    print("SYNTHETIC-A has conflicting status. SYNTHETIC-B has missing status. Both values are null.")
    print("Local evidence only. Keep the trial folder private.")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
