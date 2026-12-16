"""Local rehearsal of the synthetic public contracts supplied in issue 2."""
from hashlib import sha256
from importlib import metadata
import json
import os
from pathlib import Path
import re
import stat
import sys
import tempfile
import unittest


REFERENCE = "41638601be18850ea3e2586748295484a33febde"
INPUTS = "a54bf2de78debfb7493fbcae77576f395d4c97127db02765b048916be48d9391"
KINDS = ("adapter", "capability", "evidence", "exception", "release", "shipment")
BASE = "core/contracts/v0.1.0"
FILES = (
    "requirements.txt", "tests/test_contracts.py", "core/contracts/README.md",
    "core/contracts/__init__.py", "core/contracts/__main__.py",
    f"{BASE}/fixtures/syn-invoice-001.txt",
    *(f"{BASE}/{kind}.schema.json" for kind in KINDS),
    *(f"{BASE}/fixtures/{kind}.json" for kind in KINDS),
)
CASES = {
    "test_contracts.ContractTests.test_" + name for name in (
        "pinned_contracts", "all_schemas_and_fixtures", "evidence_matches_source_and_shipment",
        "broken_evidence_graph", "evidenced_deadline_and_calendar",
        "capability_limits_and_exception", "adapter_reconciliation",
        "release_identity_and_versions", "cli_rejects_ambiguous_or_malformed_json_privately",
    )
}


def require(ok):
    if not ok:
        raise ValueError


def read_file(path):
    # Only the fixed reference paths, never a recursive scan of the source project.
    require(path.is_absolute() and path.anchor == "/" and ".." not in path.parts)
    flags = os.O_RDONLY | os.O_NOFOLLOW
    parent = os.open("/", flags | os.O_DIRECTORY)
    try:
        for part in path.parts[1:-1]:
            child = os.open(part, flags | os.O_DIRECTORY, dir_fd=parent)
            os.close(parent)
            parent = child
        info = os.stat(path.name, dir_fd=parent, follow_symlinks=False)
        require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1 and info.st_size <= 1048576)
        fd = os.open(path.name, flags | os.O_NONBLOCK, dir_fd=parent)
        with os.fdopen(fd, "rb") as f:
            require(os.path.samestat(info, os.fstat(fd)))
            data = f.read(info.st_size + 1)
            require(len(data) == info.st_size and os.fstat(fd).st_ctime_ns == info.st_ctime_ns)
            return data
    finally:
        os.close(parent)


def snapshot(root):
    files = {name: read_file(root / name) for name in FILES}
    hashes = {name: sha256(data).hexdigest() for name, data in files.items()}
    encoded = json.dumps(hashes, sort_keys=True, separators=(",", ":")).encode("ascii")
    require(sha256(encoded).hexdigest() == INPUTS)
    return files


class Results(unittest.TestResult):
    def __init__(self):
        super().__init__()
        self.passed = []

    def addSuccess(self, test):
        super().addSuccess(test)
        self.passed.append(test.id())

    def complete(self):
        require(self.wasSuccessful() and not self.skipped and not self.expectedFailures
                and not self.unexpectedSuccesses and not self.shouldStop)
        require(self.testsRun == len(CASES) and sorted(self.passed) == sorted(CASES))
        return sorted(self.passed)


def rehearse(source):
    # The lock and test runner are part of the same authenticated byte snapshot.
    require(source not in (Path("/"), Path("/tmp")))
    files = snapshot(source)
    pins = re.findall(r"^([a-z0-9-]+)==([^\s]+)", files["requirements.txt"].decode(), re.M)
    require(len(pins) == 6 and all(metadata.version(k) == v for k, v in pins))
    with tempfile.TemporaryDirectory(dir="/tmp") as tmp:
        root = Path(tmp)
        for name, data in files.items():
            dest = root / name
            dest.parent.mkdir(parents=True, exist_ok=True)
            with dest.open("xb") as out:
                out.write(data)
        require(snapshot(root) == files)
        # Use a fresh isolated interpreter. Never put the supplied project on sys.path.
        # The pinned CLI test creates temporary files. Ignore even a source
        # directory supplied as TMPDIR, TEMP or TMP by the invoking shell.
        previous = tempfile.tempdir
        tempfile.tempdir = tmp
        sys.path.insert(0, tmp)
        try:
            loader = unittest.TestLoader()
            suite = loader.discover(str(root / "tests"), pattern="test_contracts.py")
            require(not loader.errors and suite.countTestCases() == len(CASES))
            for module, path in (("test_contracts", "tests/test_contracts.py"),
                                 ("core.contracts", "core/contracts/__init__.py"),
                                 ("core.contracts.__main__", "core/contracts/__main__.py")):
                require(Path(sys.modules[module].__file__) == root / path)
            result = Results()
            suite.run(result)
            passed = result.complete()
        finally:
            tempfile.tempdir = previous
            sys.path[:] = [s for s in sys.path if s not in (tmp, str(root / "tests"))]
        require(snapshot(root) == files and snapshot(source) == files)
    return {"v": 1, "kind": "synthetic-contract-rehearsal", "version": "0.1.0",
            "reference": REFERENCE, "inputs": len(files), "inputs_sha256": INPUTS,
            "python": sys.version.split()[0], "passed": passed}


def main(args):
    try:
        require(sys.platform == "linux" and sys.version_info >= (3, 11))
        require(sys.flags.isolated and sys.dont_write_bytecode)
        require(len(args) == 1 and args[0].strip())
        data = rehearse(Path(args[0]).absolute())
    except (ValueError, OSError, ImportError, KeyError, TypeError, AttributeError):
        print("Unconfirmed. Check the contract files, isolated environment and pinned dependencies.",
              file=sys.stderr)
        return 1
    print(json.dumps(data, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
