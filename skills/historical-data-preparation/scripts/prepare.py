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
ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:-]{0,127}")
FIELD = re.compile(r"[a-z][a-z0-9_]{0,62}")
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


def open_dir(path):
    """Walk from the filesystem root, refusing links in all components."""
    fd = os.open("/", os.O_RDONLY | os.O_DIRECTORY)
    try:
        for name in path.parts[1:]:
            child = os.open(name, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=fd)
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
        data = stream.read(limit + 1)
        after = os.fstat(fd)
        check(len(data) == before.st_size and before.st_ctime_ns == after.st_ctime_ns)
        return data, after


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
                mime = {".csv": "text/csv", ".jsonl": "application/x-ndjson",
                        ".pdf": "application/pdf", ".eml": "message/rfc822"}.get(
                            Path(name).suffix.lower(), "application/octet-stream")
                item = dict(schema_version=VERSION, scope=scope, access="read-only",
                            source_id=digest(encode([path, sha])), reference=path, filename=name,
                            modified_utc=datetime.fromtimestamp(info.st_mtime, timezone.utc).isoformat(),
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


def rows(data, mime):
    if mime == "text/csv":
        text = data.decode("utf-8-sig")
        table = csv.reader(io.StringIO(text, newline=""), strict=True)
        headers = next(table, [])
        check(len(headers) == len(set(headers)) and 1 < len(headers) <= 100)
        for i, row in enumerate(table, 2):
            yield i, dict(zip(headers, row, strict=True))
    else:
        # Count all bytes on disk before dropping a BOM or skipping blank lines.
        for i, raw in enumerate(io.BytesIO(data), 1):
            check(len(raw) <= 1024 * 1024)
            line = raw.decode("utf-8-sig" if i == 1 else "utf-8")
            if line.strip():
                yield i, json.loads(line, object_pairs_hook=unique)


def parse(data, mime, key, budget):
    result = []
    for i, row in rows(data, mime):
        check(isinstance(row, dict) and 1 < len(row) <= 100 and key in row)
        check(all(FIELD.fullmatch(k) for k in row))
        entity = row.pop(key)
        check(isinstance(entity, str) and ID.fullmatch(entity))
        for field, value in row.items():
            check(value is None or isinstance(value, str) and len(value.encode()) <= 8192)
            row[field] = (value or "").strip() or None
        budget -= len(row)
        check(budget >= 0)
        result.append((entity, i, row))
    check(result)
    return result, budget


def aggregate(entries, key, required, scope):
    issues = []
    facts = defaultdict(lambda: defaultdict(list))
    identifiers = defaultdict(set)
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
            batch, budget = parse(data, item["mime_type"], key, budget)
        except (ValueError, csv.Error, RecursionError):
            partial = True
            issue("invalid_source", "Check the whole file, identifiers, encoding and size limits.",
                  [source], severity="error")
            continue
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
        ambiguous = len(identifiers[entity.lower()]) > 1
        if ambiguous:
            issue("ambiguous_join", "Confirm identifier case independently before linking.", sources, [entity])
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
    parent = open_dir(path.parent)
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
        created = True
        stage = os.open(tmp, os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=fd)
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


def main():
    p = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    p.add_argument("--version", action="version", version=VERSION)
    for option in ("source", "authorize", "output"):
        p.add_argument("--" + option, required=True, type=Path)
    p.add_argument("--scope", required=True, choices=("private", "synthetic"))
    p.add_argument("--profile", default="generic", choices=("generic", "uk-customs"))
    p.add_argument("--require", action="append", default=[], metavar="FIELD")
    p.add_argument("--review-ledger", type=Path, help="authorize a separate read-only private review file")
    opts = p.parse_args()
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
    except (OSError, ValueError, TypeError, KeyError, RecursionError, OverflowError, AttributeError):
        print("Refused. Check access scope, source limits, review ledger and fresh output path.", file=sys.stderr)
        return 2
    print("Partial result. Inspect report.md." if partial else "Prepared. Inspect report.md and issues.jsonl.")
    return int(partial)


if __name__ == "__main__":
    sys.exit(main())
