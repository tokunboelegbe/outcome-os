"""Explain two saved RC1 synthetic results without running either installation."""
import csv
from datetime import datetime, timezone
from hashlib import sha256
from io import StringIO
from itertools import islice
import json
import os
from pathlib import Path
import stat
import sys


CSV = "8c094a053ec261a62e6218f5a757c95d638b1315421927fba6015f8461c84c3a"
SOURCES = {
    "copy.csv": CSV, "intake.csv": CSV,
    "update.jsonl": "2f883dd30b4c523b6388319f55f20a8260a1f59cfe4860d7006bc4557db22eef",
}
# These bytes are invariant in the public RC1 example. The manifest depends on
# this extraction and must be compared separately with the actual files.
FIXED = {
    "records.jsonl": "980c9db457b44efcf88ff69850fa02def6df7f85270b5ff0fb5fa7625e20ee6d",
    "issues.jsonl": "61986d1cbec85eb9219de35f712ece747ec55ae820d884e07f5df5b7a580e95b",
    "evaluations/synthetic.jsonl": "ae461e457fce9b720c811c3726fd4223ee2190393587889c0203fecff6cfa299",
    "report.md": "06a2b045e1fda66a907008ea1dba1bfb827863d94413b15e1d3dae425cdf1129",
}


def require(condition):
    if not condition:
        raise ValueError("unconfirmed")


def encode(item):
    return json.dumps(item, sort_keys=True, separators=(",", ":")).encode("ascii")


def read_folder(path, expected):
    """Use known relative names only, never paths from a result."""
    require(".." not in path.parts and path.anchor in ("", "/"))
    flags = os.O_DIRECTORY | os.O_NOFOLLOW | os.O_RDONLY
    fd = os.open(path.anchor or ".", flags)
    try:
        for part in (path.parts[1:] if path.anchor else path.parts):
            child = os.open(part, flags, dir_fd=fd)
            os.close(fd)
            fd = child
        with os.scandir(fd) as entries:
            names = {entry.name for entry in islice(entries, len(expected) + 1)}
        require(names == set(expected))
        files = {}
        for name in sorted(names):
            if name == "evaluations":
                continue
            info = os.stat(name, dir_fd=fd, follow_symlinks=False)
            require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1 and info.st_size <= 8192)
            handle = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=fd)
            with os.fdopen(handle, "rb") as stream:
                data = stream.read(8193)
                after = os.fstat(handle)
                require(os.path.samestat(info, after) and after.st_ctime_ns == info.st_ctime_ns
                        and len(data) == info.st_size)
                files[name] = data, info
        return files, os.fstat(fd)
    finally:
        os.close(fd)


def results(root):
    files, directory = read_folder(root, {"manifest.jsonl", "issues.jsonl", "report.md",
                                          "records.jsonl", "evaluations"})
    extra, _ = read_folder(root / "evaluations", {"synthetic.jsonl"})
    files["evaluations/synthetic.jsonl"] = extra["synthetic.jsonl"]
    return {name: data for name, (data, _) in files.items()}, directory


def source_rows(source, manifest):
    """Rebuild RC1's exact manifest from disk and index the original status cells."""
    files, _ = read_folder(source, SOURCES)
    raw = b""
    by_id, cells = {}, {}
    for name, (data, info) in files.items():
        checksum = sha256(data).hexdigest()
        require(checksum == SOURCES[name])
        source_id = sha256(encode([name, checksum])).hexdigest()
        by_id[source_id] = name
        is_csv = name.endswith(".csv")
        # Match the public writer's UTC spelling. Only modified_ns is exact.
        row = dict(access="read-only", filename=name, reference=name, scope="synthetic",
                   schema_version="0.1.0", sha256=checksum, source_id=source_id, size=len(data),
                   modified_ns=info.st_mtime_ns,
                   modified_utc=datetime.fromtimestamp(info.st_mtime, timezone.utc).isoformat(),
                   mime_type="text/csv" if is_csv else "application/x-ndjson")
        raw += encode(row) + b"\n"
        rows = csv.DictReader(StringIO(data.decode("ascii"))) if is_csv else map(json.loads, data.splitlines())
        for number, original in enumerate(rows, 2 if is_csv else 1):
            cells[source_id, number] = (original["entity_id"], original["status"] or None)
    require(raw == manifest)
    return by_id, cells


def explain(source, first, second):
    data, left = results(first)
    other, right = results(second)
    require(not os.path.samestat(left, right) and other == data)
    require(all(sha256(data[name]).hexdigest() == digest for name, digest in FIXED.items()))
    names, cells = source_rows(source, data["manifest.jsonl"])
    issues = {i["code"]: i for i in map(json.loads, data["issues.jsonl"].splitlines())}
    duplicates = sorted(names[s] for s in issues["duplicate"]["source_ids"])
    require(duplicates == ["copy.csv", "intake.csv"])
    expected = {e["entity_id"]: e["expected"] for e in
                map(json.loads, data["evaluations/synthetic.jsonl"].splitlines())}
    traces = []
    for record in map(json.loads, data["records.jsonl"].splitlines()):
        entity = record["entity_id"]
        field = record["fields"]["status"]
        rows, ids = [], []
        for observation in field["evidence"]:
            key, number = observation["source_id"], observation["row"]
            owner, value = cells.pop((key, number))
            require(owner == entity and observation["field"] == "status" and observation["value"] == value)
            rows.append(dict(file=names[key], row=number, value=value))
            ids.append(key)
        values = {row["value"] for row in rows} - {None}
        require(len(values) > 1 or not values)
        state, code = ("conflicting", "conflict") if values else ("unknown", "missing")
        issue = issues[code]
        require(issue["entity_ids"] == [entity] and issue["field"] == "status"
                and issue["source_ids"] == sorted(ids))
        require(field["state"] == state and field["value"] is None
                and expected.pop(entity)["status"] is None)
        traces.append(dict(entity_id=entity, field="status", state=state, value=None, issue=code, rows=rows))
    require(not cells and not expected)
    return dict(scope="synthetic", comparison="saved-files-only", matching_files=len(data),
                duplicate_sources=duplicates, traces=traces)


def main(args):
    try:
        require(sys.platform == "linux" and sys.version_info >= (3, 11))
        require(len(args) == 3 and all(arg.strip() for arg in args))
        report = explain(*map(Path, args))
    except (OSError, ValueError, TypeError, KeyError, OverflowError):
        print("Unconfirmed. Check the original sample and both result folders.", file=sys.stderr)
        return 2
    print(json.dumps(report, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
