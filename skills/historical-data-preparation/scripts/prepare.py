#!/usr/bin/env python3
"""Local export preparation. No network, shell commands or model calls."""
import argparse
import csv
import ctypes
import errno
import hashlib
import io
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import stat
import sys
from collections import defaultdict
from datetime import datetime, timezone
from itertools import islice

VERSION = "0.1.0"
MAX_BYTES = 32 * 1024 * 1024
MAX_ENTRIES = 2048
MAX_CELLS = 50000
MAX_COLUMNS = 100
MAX_VALUE_BYTES = 8192
MAX_JSON_LINE = 1024 * 1024
ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:-]{0,127}")
FIELD = re.compile(r"[a-z][a-z0-9_]{0,62}")
# Unicode 17.0 PropList.txt, White_Space. Python's default strip() also
# removes U+001C through U+001F, which can hide distinct field values.
VALUE_PADDING = ("\t\n\v\f\r \x85\xa0\u1680\u2000\u2001\u2002\u2003\u2004\u2005\u2006"
                 "\u2007\u2008\u2009\u200a\u2028\u2029\u202f\u205f\u3000")
EMPTY_CELL = VALUE_PADDING + "\x1c\x1d\x1e\x1f"
UK_FIELDS = {"invoice_ref", "declaration_ref", "payment_ref", "release_ref", "delivery_ref"}
CSV_SHA = "8c094a053ec261a62e6218f5a757c95d638b1315421927fba6015f8461c84c3a"
SAMPLE = {
    "copy.csv": CSV_SHA, "intake.csv": CSV_SHA,
    "update.jsonl": "2f883dd30b4c523b6388319f55f20a8260a1f59cfe4860d7006bc4557db22eef",
}


def check(condition):
    if not condition:
        raise ValueError("invalid or unauthorized input")


def encode(data):
    return json.dumps(data, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("ascii")


def digest(data):
    return hashlib.sha256(data).hexdigest()


def jsonl(rows):
    return b"".join(encode(row) + b"\n" for row in rows)


def absolute(path):
    check(".." not in Path(path).parts)
    result = Path(os.path.abspath(path))
    check(result.anchor == "/")
    return result


def open_dir(path, *, listing=True):
    """Keep ancestors as path handles. Only the selected directory needs a listing."""
    check(path.anchor == "/" and ".." not in path.parts)
    flags = os.O_DIRECTORY | os.O_NOFOLLOW
    fd = os.open("/", flags | os.O_PATH)
    try:
        # Each subsequent lookup still requires search permission on the parent.
        # O_DIRECTORY with O_NOFOLLOW rejects a link even with O_PATH.
        for name in path.parts[1:]:
            child = os.open(name, flags | os.O_PATH, dir_fd=fd)
            os.close(fd)
            fd = child
        if listing:
            child = os.open(".", flags | os.O_RDONLY, dir_fd=fd)
            os.close(fd)
            fd = child
        return fd
    except BaseException:
        os.close(fd)
        raise


def read_file(parent, name, limit, private=False):
    before = os.stat(name, dir_fd=parent, follow_symlinks=False)
    check(stat.S_ISREG(before.st_mode) and before.st_nlink == 1 and before.st_size <= limit)
    if private:
        check(before.st_uid == os.getuid() and not before.st_mode & 0o077)
    fd = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=parent)
    with os.fdopen(fd, "rb") as stream:
        check(os.path.samestat(before, os.fstat(fd)))
        # Probe one byte past this file, without allocating the entire batch budget.
        data = stream.read(before.st_size + 1)
        after = os.fstat(fd)
        check(len(data) == before.st_size and before.st_ctime_ns == after.st_ctime_ns)
        return data, after


def modified_utc(timestamp_ns):
    """Preserve the filesystem timestamp even within one nanosecond of midnight."""
    seconds, fraction = divmod(timestamp_ns, 1_000_000_000)
    utc = datetime.fromtimestamp(seconds, timezone.utc)
    if fraction % 1_000 == 0:
        # Keep the existing spelling for exact seconds and microseconds.
        return utc.replace(microsecond=fraction // 1_000).isoformat()
    return f"{utc:%Y-%m-%dT%H:%M:%S}.{fraction:09d}+00:00"


def inventory(root, scope):
    entries = []
    remaining = MAX_BYTES
    budget = MAX_ENTRIES

    def walk(fd, prefix, depth):
        nonlocal remaining, budget
        try:
            check(depth <= 16)
            device = os.fstat(fd).st_dev
            with os.scandir(fd) as listing:
                names = [entry.name for entry in islice(listing, budget + 1)]
            budget -= len(names)
            check(budget >= 0)
            for name in sorted(names):
                path = prefix + name
                path.encode("utf-8")
                info = os.stat(name, dir_fd=fd, follow_symlinks=False)
                check(info.st_dev == device)
                if stat.S_ISDIR(info.st_mode):
                    child = os.open(name, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=fd)
                    walk(child, path + "/", depth + 1)
                    continue
                data, info = read_file(fd, name, remaining)
                remaining -= len(data)
                sha = digest(data)
                # Path.suffix changed for leading dots in Python 3.14. Keep
                # '..csv' parseable and '.csv' inventory-only on every host.
                stem, _, extension = name.rpartition(".")
                mime = {"csv": "text/csv", "jsonl": "application/x-ndjson",
                        "pdf": "application/pdf", "eml": "message/rfc822"}.get(
                            extension.lower() if stem else "", "application/octet-stream")
                item = dict(schema_version=VERSION, scope=scope, access="read-only",
                            source_id=digest(encode([path, sha])), reference=path, filename=name,
                            modified_utc=modified_utc(info.st_mtime_ns),
                            modified_ns=info.st_mtime_ns, mime_type=mime, sha256=sha, size=len(data))
                entries.append((item, data))
        finally:
            os.close(fd)

    walk(open_dir(root), "", 0)
    check(entries)
    if scope == "synthetic":
        check({m["reference"]: m["sha256"] for m, _ in entries} == SAMPLE)
    return entries


def unique(pairs):
    obj = dict(pairs)
    check(len(obj) == len(pairs))
    return obj


def csv_lines(stream):
    """Bound each logical record before csv.reader builds its field list."""
    columns = 1
    quoted = False
    # At worst each value byte is a doubled quote. Allow two wrapping
    # quotes and a delimiter per field, plus CRLF. A physical line is no
    # longer than the record containing it. The BOM is already decoded.
    max_line = MAX_COLUMNS * (2 * MAX_VALUE_BYTES + 3) + 2
    while line := stream.readline(max_line + 1):
        check(len(line) <= max_line)
        for run in re.finditer(r'"+|,', line):
            start, end = run.span()
            if line[start] == ",":
                if not quoted:
                    columns += 1
                    check(columns <= MAX_COLUMNS)
                continue
            # csv.reader(strict=True) accepts quotes in unquoted fields.
            if not quoted:
                check(start == 0 or line[start - 1] == ",")
            # Paired quotes encode literal quotes. Only odd runs change state.
            if (end - start) % 2:
                quoted = not quoted
            if not quoted:
                check(end == len(line) or line[end] in ",\r\n")
        yield line
        if not quoted:
            columns = 1
    check(not quoted)


def check_json_shape(line):
    """Only flat objects are supported. Leave string and syntax checks to json."""
    if line.count(",") < MAX_COLUMNS and "[" not in line and line.count("{") <= 1:
        return
    quoted = opened = False
    columns = 1
    # Skip escaped pairs as units, including escaped backslashes and quotes.
    for token in re.finditer(r'\\.|["[{,]', line):
        char = line[token.start()]
        if char == '"':
            quoted = not quoted
        elif not quoted:
            if char == ",":
                columns += 1
                check(columns <= MAX_COLUMNS)
            else:
                check(char == "{" and not opened)
                opened = True


def rows(data, mime):
    if mime == "text/csv":
        with io.TextIOWrapper(io.BytesIO(data), encoding="utf-8-sig", newline="") as stream:
            table = csv.reader(csv_lines(stream), strict=True)
            headers = next(table, [])
            check(len(headers) == len(set(headers)) and 1 < len(headers) <= MAX_COLUMNS)
            for i, row in enumerate(table, 2):
                yield i, dict(zip(headers, row, strict=True))
    else:
        # Count all bytes on disk before dropping a BOM or skipping blank lines.
        stream = io.BytesIO(data)
        lines = iter(lambda: stream.readline(MAX_JSON_LINE + 1), b"")
        for i, raw in enumerate(lines, 1):
            check(len(raw) <= MAX_JSON_LINE)
            line = raw.decode("utf-8-sig" if i == 1 else "utf-8")
            # Only JSON whitespace may form a blank line (RFC 8259 §2).
            # str.strip() also removes invalid separators from a ledger.
            if line.strip(" \t\r\n"):
                check_json_shape(line)
                yield i, json.loads(line, object_pairs_hook=unique)


class ObservationLimit(Exception):
    """The batch of valid sources exceeds the supported observation count."""


class ColumnOrderChange(ValueError):
    """The complete set of CSV column labels appeared in a different order."""


def normalize_value(value):
    # An empty cell or a separator without any content remains missing.
    if value is None or not value.strip(EMPTY_CELL):
        return None
    return value.strip(VALUE_PADDING)


def parse(data, mime, key, budget):
    result = []
    repeated_header = False
    for i, row in rows(data, mime):
        check(isinstance(row, dict) and 1 < len(row) <= MAX_COLUMNS and key in row)
        check(all(FIELD.fullmatch(k) for k in row))
        entity = row.pop(key)
        check(isinstance(entity, str) and ID.fullmatch(entity))
        for field, value in row.items():
            check(value is None or isinstance(value, str) and len(value.encode()) <= MAX_VALUE_BYTES)
            row[field] = normalize_value(value)
        # Compare decoded logical records, never the physical lines inside a
        # quoted field. A permutation makes subsequent field assignments unsafe.
        if mime == "text/csv" and (entity == key or entity in row):
            if {entity, *row.values()} == {key, *row}:
                if entity != key or any(name != value for name, value in row.items()):
                    raise ColumnOrderChange(i)
                repeated_header = True
        budget -= len(row)
        # Validate the entire file before charging it to the batch. A malformed
        # suffix must still quarantine this source regardless of filename order.
        if budget >= 0:
            result.append((entity, i, row))
    if budget < 0:
        raise ObservationLimit
    check(result)
    return result, budget, repeated_header


def aggregate(entries, key, required, scope):
    issues = []
    facts = defaultdict(lambda: defaultdict(list))
    identifiers = defaultdict(set)
    header_sources = set()
    groups = defaultdict(list)
    duplicate_rows = defaultdict(set)
    budget = MAX_CELLS
    partial = False

    def issue(code, resolution, sources, entities=(), field=None, severity="review"):
        obj = dict(schema_version=VERSION, scope=scope, code=code, severity=severity,
                   source_ids=sorted(set(sources)), entity_ids=sorted(entities),
                   field=field, resolution=resolution)
        obj["issue_id"] = digest(encode(obj))
        issues.append(obj)

    for item, data in entries:
        source = item["source_id"]
        groups[item["sha256"]].append(source)
        if item["mime_type"] not in {"text/csv", "application/x-ndjson"}:
            issue("inventory_only", "Supply a reviewed CSV or JSONL transcription with references.", [source])
            continue
        try:
            batch, budget, repeated_header = parse(data, item["mime_type"], key, budget)
        except ColumnOrderChange as error:
            partial = True
            issue("invalid_source", f"Check for a reordered CSV header at logical record {error.args[0]}. "
                  "Confirm column order with the source owner and obtain separate exports.",
                  [source], severity="error")
            continue
        except (ValueError, csv.Error, RecursionError):
            partial = True
            issue("invalid_source", "Check the whole file, identifiers, encoding and size limits.",
                  [source], severity="error")
            continue
        # Only a fully parsed file may affect the ambiguity of another source.
        if repeated_header:
            header_sources.add(source)
        seen = set()
        for entity, index, row in batch:
            fingerprint = digest(encode([entity, row]))
            if fingerprint in seen:
                duplicate_rows[entity].add(source)
            seen.add(fingerprint)
            identifiers[entity.lower()].add(entity)
            for field, value in row.items():
                facts[entity][field].append(dict(source_id=source, row=index, field=field, value=value))

    for sources in groups.values():
        if len(sources) > 1:
            issue("duplicate", "Preserve all source paths. Count each entity once.", sources)
    # Include absent required fields before materializing records or issues.
    check(sum(len(required | set(col)) for col in facts.values()) <= MAX_CELLS)
    records = []
    missing_budget = MAX_CELLS * 2
    for entity, columns in sorted(facts.items()):
        fields = {}
        sources = sorted({ev["source_id"] for col in columns.values() for ev in col})
        missing_budget -= len(sources) * len(required - set(columns))
        check(missing_budget >= 0)
        if entity in duplicate_rows:
            issue("duplicate_row", "Confirm whether repeated rows refer to separate events.",
                  duplicate_rows[entity], [entity])
        case_collision = len(identifiers[entity.lower()]) > 1
        possible_header = entity == key and bool(header_sources)
        ambiguous = case_collision or possible_header
        if ambiguous:
            reason = "Confirm identifier case independently before linking." if case_collision else ""
            if possible_header:
                reason = ("Check for a repeated CSV header before linking. " + reason).rstrip()
            issue("ambiguous_join", reason, sources if case_collision else header_sources, [entity])
        for field in sorted(required | set(columns)):
            evidence = columns[field]
            values = {ev["value"] for ev in evidence} - {None}
            value = next(iter(values)) if len(values) == 1 else None
            state = "conflicting" if len(values) > 1 else "inferred" if values else "unknown"
            if state == "conflicting":
                issue("conflict", "Resolve observations against independent evidence.",
                      [ev["source_id"] for ev in evidence], [entity], field)
            if not values or any(ev["value"] is None for ev in evidence):
                issue("missing", "Obtain original evidence or leave the gap explicit.",
                      [ev["source_id"] for ev in evidence if ev["value"] is None] or sources,
                      [entity], field)
            fields[field] = dict(value=value, state=state, evidence=evidence)
        record = dict(schema_version=VERSION, scope=scope, entity_id=entity,
                      identifier_field=key, ambiguous=ambiguous, fields=fields)
        record["review_digest"] = digest(encode(record))
        records.append(record)
    return records, issues, partial


def apply_reviews(path, records, issues):
    """Only a separately authorized review ledger can promote an observation."""
    parent = open_dir(path.parent, listing=False)
    try:
        data, _ = read_file(parent, path.name, MAX_BYTES)
    finally:
        os.close(parent)
    lookup = {r["entity_id"]: r for r in records}
    unresolved = {key for issue in issues for key in issue["entity_ids"]}
    cases = []
    for _, review in rows(data, "application/x-ndjson"):
        check(isinstance(review, dict) and set(review) == {"entity_id", "review_digest", "review_ref"})
        ref = review["review_ref"]
        check(isinstance(ref, str) and ID.fullmatch(ref))
        record = lookup.pop(review["entity_id"])
        check(record["entity_id"] not in unresolved)
        check(record["review_digest"] == review["review_digest"] and not record["ambiguous"])
        check(all(field["state"] == "inferred" and field["evidence"]
                  for field in record["fields"].values()))
        for field in record["fields"].values():
            field.update(state="verified", review_ref=ref)
        cases.append(dict(schema_version=VERSION, scope="private", entity_id=record["entity_id"],
                          expected={k: v["value"] for k, v in record["fields"].items()},
                          review_ref=ref, review_digest=review["review_digest"]))
    check(cases)
    return sorted(cases, key=lambda r: r["entity_id"])


def build(entries, opts, ledger):
    key = "shipment_id" if opts.profile == "uk-customs" else "entity_id"
    required = set(opts.require) | (UK_FIELDS if opts.profile == "uk-customs" else set())
    check(len(required) <= 100 and key not in required and all(FIELD.fullmatch(f) for f in required))
    records, issues, partial = aggregate(entries, key, required, opts.scope)
    cases = []
    if ledger:
        check(not partial and all(i["code"] != "inventory_only" for i in issues))
        cases = apply_reviews(ledger, records, issues)
    if opts.scope == "synthetic":
        cases = [dict(schema_version=VERSION, scope="synthetic", entity_id="SYNTHETIC-A",
                      expected={"name": "Synthetic sample A", "status": None}),
                 dict(schema_version=VERSION, scope="synthetic", entity_id="SYNTHETIC-B",
                      expected={"name": "Synthetic sample B", "status": None})]
    counts = {code: sum(i["code"] == code for i in issues) for code in
              ("missing", "conflict", "duplicate", "duplicate_row", "ambiguous_join", "invalid_source", "inventory_only")}
    summary = f"""# Historical preparation {VERSION}

Scope **{opts.scope}** | Profile **{opts.profile}** | {'PARTIAL' if partial else 'Processed'}

- Sources inventoried: {len(entries)}
- Sources parsed: {len(entries) - counts['invalid_source'] - counts['inventory_only']}
- Distinct entities: {len(records)}
- Missing fields (including blanks): {counts['missing']}
- Conflicting fields: {counts['conflict']}
- Duplicate file groups: {counts['duplicate']}
- Entities with repeated rows in a file: {counts['duplicate_row']}
- Ambiguous identifiers: {counts['ambiguous_join']}
- Invalid sources: {counts['invalid_source']}
- Inventory only: {counts['inventory_only']}
- Independently reviewed entities declared by operator: {len(cases) if ledger else 0}

Inspect issues.jsonl before use. Review each assertion against original evidence.
A hash proves byte identity only. No legal, financial or operational decision is authorized.
Keep all private outputs in the approved workspace. Rerun changed inputs to a new location.
"""
    files = {"manifest.jsonl": jsonl(m for m, _ in entries), "records.jsonl": jsonl(records),
             "issues.jsonl": jsonl(issues), "report.md": summary.encode(),
             f"evaluations/{opts.scope}.jsonl": jsonl(cases)}
    return files, partial


def verify_existing(path, files):
    for directory in ("", "evaluations/"):
        fd = open_dir(path / directory)
        try:
            info = os.fstat(fd)
            check(info.st_uid == os.getuid() and not info.st_mode & 0o077)
            expected = {k[len(directory):].split("/")[0] for k in files if k.startswith(directory)}
            check(set(os.listdir(fd)) == expected)
            for name in expected:
                if directory + name in files:
                    data = files[directory + name]
                    check(read_file(fd, name, len(data), private=True)[0] == data)
        finally:
            os.close(fd)


def publish(path, files):
    """Atomic, no-replace publication to a fresh private Linux directory."""
    fd = open_dir(path.parent)
    tmp = ".historical-" + secrets.token_hex(12)
    created = False
    try:
        os.mkdir(tmp, mode=0o700, dir_fd=fd)
        try:
            stage = os.open(tmp, os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=fd)
        except OSError:
            # A restrictive umask may prevent even listing the new directory.
            # Nothing was written. Remove only this empty directory.
            os.rmdir(tmp, dir_fd=fd)
            raise
        created = True
        try:
            os.mkdir("evaluations", mode=0o700, dir_fd=stage)
            for name, data in files.items():
                out = os.open(name, os.O_CREAT | os.O_EXCL | os.O_WRONLY | os.O_NOFOLLOW,
                              0o600, dir_fd=stage)
                with os.fdopen(out, "wb") as stream:
                    stream.write(data)
        finally:
            os.close(stage)
        rename = ctypes.CDLL(None, use_errno=True).renameat2
        if rename(fd, os.fsencode(tmp), fd, os.fsencode(path.name), 1) != 0:
            check(ctypes.get_errno() == errno.EEXIST)
            verify_existing(path, files)
        else:
            created = False
    finally:
        try:
            if created:
                shutil.rmtree(tmp, dir_fd=fd)
        finally:
            os.close(fd)


class CommandLine(argparse.ArgumentParser):
    def error(self, message):
        # argparse diagnostics may include supplied paths or other input values.
        self.exit(2, "Refused. Check the arguments with --help.\n")


class Once(argparse.Action):
    def __call__(self, parser, namespace, values, option_string=None):
        if getattr(namespace, self.dest, None) is not None:
            parser.error("repeated option")
        setattr(namespace, self.dest, values)


def input_path(value):
    # Empty shell expansions otherwise become Path(".").
    if not value.strip():
        raise argparse.ArgumentTypeError("empty path")
    return Path(value)


def ledger_path(value):
    # Path would silently discard trailing directory syntax on a file.
    if os.path.basename(value) in ("", ".", ".."):
        raise argparse.ArgumentTypeError("expected ledger file")
    return input_path(value)


def main():
    # Help and version must never short-circuit a requested preparation.
    info = sys.argv[1:] in (["-h"], ["--help"], ["--version"])
    p = CommandLine(prog="prepare.py", description=__doc__, allow_abbrev=False, add_help=info)
    if info:
        p.add_argument("--version", action="version", version=VERSION)
    for option in ("source", "authorize", "output"):
        p.add_argument("--" + option, required=True, type=input_path, action=Once)
    p.add_argument("--scope", required=True, choices=("private", "synthetic"), action=Once)
    p.add_argument("--profile", choices=("generic", "uk-customs"), action=Once)
    p.add_argument("--require", action="append", default=[], metavar="FIELD",
                   help="repeat for each required field")
    p.add_argument("--review-ledger", type=ledger_path, action=Once,
                   help="authorize a separate read-only private review file")
    opts = p.parse_args()
    if opts.profile is None:
        opts.profile = "generic"
    try:
        check(sys.platform == "linux" and sys.version_info >= (3, 11))
        root, out = absolute(opts.source), absolute(opts.output)
        check(root == absolute(opts.authorize) and root != Path("/"))
        check(not out.is_relative_to(root) and not root.is_relative_to(out))
        ledger = absolute(opts.review_ledger) if opts.review_ledger else None
        if ledger:
            check(not ledger.is_relative_to(root) and not ledger.is_relative_to(out))
        if opts.scope == "synthetic":
            check(not ledger and opts.profile == "generic" and not opts.require)
        entries = inventory(root, opts.scope)
        files, partial = build(entries, opts, ledger)
        # Re-read to catch changes during extraction. Work on quiescent exports.
        del entries
        check(jsonl(m for m, _ in inventory(root, opts.scope)) == files["manifest.jsonl"])
        publish(out, files)
    except MemoryError:
        print("Refused. Insufficient memory. Inspect the destination before retrying.", file=sys.stderr)
        return 2
    except ObservationLimit:
        print(f"Refused. Valid sources exceed {MAX_CELLS:,} observed fields. "
              "Reduce the batch and keep related identifiers together.", file=sys.stderr)
        return 2
    except (OSError, ValueError, TypeError, KeyError, RecursionError, OverflowError, AttributeError):
        print("Refused. Check access scope, source limits, review ledger and fresh output path.", file=sys.stderr)
        return 2
    print("Partial result. Inspect report.md." if partial else "Prepared. Inspect report.md and issues.jsonl.")
    return int(partial)


if __name__ == "__main__":
    sys.exit(main())
