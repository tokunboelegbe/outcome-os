"""Reject common leaks in staged contents before publication. Also review by hand."""
import re
import subprocess
import sys
from pathlib import PurePosixPath

BAD_PATH = re.compile(
    r"(^|/)(?:\.env[^/]*|\.ssh|private|exports|node_modules|__pycache__|credentials[^/]*|"
    r"secrets?\.[^/]+)(?:/|$)|\.(?:key|pem|pfx|eml|mbox|xls[xm]?|sqlite3?|db|pyc|zip|log|pdf)$",
    re.I,
)
BAD_TEXT = re.compile(
    r"-----BEGIN (?:[A-Z0-9 ]+ )?PRIVATE KEY-----|\b(?:gh[pousr]_|github_pat_|sk_(?:test|live)_|"
    r"whsec_|xox[baprs]-)[A-Za-z0-9_-]{12,}|\bAKIA[A-Z0-9]{16}\b|"
    r"\bBearer\s+[A-Za-z0-9_.-]{16,}|docs\.google\.com/document/d/|"
    r"[\w.+-]+@(?![\w.-]*\bexample\.(?:com|net|org)\b)[\w.-]+\.[A-Za-z]{2,}\b",
    re.I,
)


def check(path, data):
    if BAD_PATH.search(path) or len(data) > 1_000_000 or b"\x00" in data:
        return False
    if PurePosixPath(path).name in {"manifest.jsonl", "issues.jsonl", "records.jsonl", "report.md"}:
        return False
    try:
        return not BAD_TEXT.search(data.decode("utf-8"))
    except UnicodeError:
        return False


def scan():
    entries = subprocess.check_output(["git", "ls-files", "-s", "-z"]).split(b"\0")
    checked = 0
    for entry in filter(None, entries):
        info, path = entry.split(b"\t", 1)
        mode, sha, stage = info.split()
        if (mode not in (b"100644", b"100755") or stage != b"0"
                or not check(path.decode(), subprocess.check_output(["git", "cat-file", "blob", sha]))):
            sys.exit("Publication guard failed at index entry %s. Inspect privately." % (checked + 1))
        checked += 1
    if not checked:
        sys.exit("Empty index")
    print(f"Checked {checked} staged paths. Manual publication review remains required.")


if __name__ == "__main__":
    scan()
