#!/usr/bin/env python3
"""Public GitHub inbox. Only local state changes. No command comes from GitHub."""
import argparse
import fcntl
import hashlib
from http.client import HTTPException
import json
import os
from pathlib import Path
import re
import stat
import sys
import tempfile
from urllib.error import HTTPError
from urllib.request import HTTPRedirectHandler, Request, build_opener

SCHEMA = json.loads(Path(__file__).with_name("handoff-v1.schema.json").read_bytes())
LABELS = {"agent:ready", "agent:claimed", "agent:blocked", "agent:handoff", "contract"}
MAX_PAGES = 20
MAX_HANDOFF_BYTES = 2048
PUBLIC_TAG = re.compile(
    r"(?:(?:historical-data-preparation|contracts|outcome-os)[/-])?"
    r"v?[0-9]{1,4}\.[0-9]{1,4}\.[0-9]{1,4}(?:-(?:alpha|beta|rc)\.[0-9]{1,4})?"
)


def require(condition):
    if not condition:
        raise ValueError("invalid input or state")


def unique(pairs):
    result = dict(pairs)
    require(len(result) == len(pairs))
    return result


def handoff(raw):
    """Closed, version-specific parser. No user-supplied prose, links or extra keys."""
    require(type(raw) in (bytes, str) and len(raw) <= MAX_HANDOFF_BYTES)
    if isinstance(raw, bytes):
        raw = raw.decode("utf-8")
    else:
        require(len(raw.encode("utf-8")) <= MAX_HANDOFF_BYTES)
    msg = json.loads(raw, object_pairs_hook=unique)
    require(isinstance(msg, dict) and set(msg) == set(SCHEMA["required"]))
    for key, rule in SCHEMA["properties"].items():
        value = msg[key]
        if "enum" in rule:
            require(value in rule["enum"])
        elif "pattern" in rule:
            require(type(value) is str and re.fullmatch(rule["pattern"], value))
        elif rule.get("type") == "integer":
            require(type(value) is int and rule["minimum"] <= value <= rule["maximum"])
        else:
            raise ValueError("unknown rule")
    require(msg["from"] != msg["to"])
    return msg


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        # A renamed repository needs an explicit local configuration change.
        return None


def get(url):
    request = Request(url, method="GET", headers={
        "Accept": "application/vnd.github+json", "User-Agent": "outcome-os-inbox/1"
    })
    with build_opener(NoRedirect).open(request, timeout=20) as response:
        require(response.status == 200)
        payload = response.read(16_777_217)
        require(len(payload) <= 16_777_216)
        return json.loads(payload)


def pages(base, endpoint, fetch):
    # Construct URLs locally. Never follow arbitrary links from an API payload.
    separator = "&" if "?" in endpoint else "?"
    for page in range(1, MAX_PAGES + 1):
        rows = fetch(f"{base}/{endpoint}{separator}per_page=100&page={page}")
        require(type(rows) is list and len(rows) <= 100)
        yield from rows
        if len(rows) < 100:
            return
    raise ValueError("page budget exhausted")


def number(value):
    require(type(value) is int and 0 < value < 2**63)
    return value


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()


def discover(repo, fetch=get):
    require(re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9-]{0,38}/[A-Za-z0-9_][A-Za-z0-9_.-]{0,99}", repo))
    base = f"https://api.github.com/repos/{repo}"
    info = fetch(base)
    require(info["private"] is False and info["full_name"].lower() == repo.lower())
    repo_id = number(info["id"])
    inbox = {}
    for row in pages(base, "issues?state=open&sort=created&direction=asc", fetch):
        n = number(row["number"])
        kind = "pull" if "pull_request" in row else "issue"
        url = f"https://github.com/{repo}/{'pull' if kind == 'pull' else 'issues'}/{n}"
        labels = sorted(LABELS.intersection(label["name"] for label in row["labels"]))
        inbox[f"{kind}/{n}"] = {
            "url": url, "labels": labels, "revision": digest([row["updated_at"], row.get("comments")])
        }
    for row in pages(base, "issues/comments", fetch):
        try:
            msg = handoff(row["body"])
        except (TypeError, ValueError, RecursionError):
            continue  # Ordinary prose, malformed or unsupported versions are never relayed.
        n = msg["issue"]
        if row["issue_url"].lower() != f"{base}/issues/{n}".lower():
            continue
        cid = number(row["id"])
        inbox[f"handoff/{cid}"] = {
            "url": f"https://github.com/{repo}/issues/{n}#issuecomment-{cid}",
            "sender_id": number(row["user"]["id"]), "untrusted": msg,
        }
    for row in pages(base, "releases", fetch):
        if row["draft"] or not row["published_at"]:
            continue
        rid = number(row["id"])
        tag = row["tag_name"]
        inbox[f"release/{rid}"] = {
            "url": f"{base}/releases/{rid}", "prerelease": row["prerelease"] is True,
            "tag": tag if PUBLIC_TAG.fullmatch(tag) else None,
            "revision": digest([row["tag_name"], row["published_at"], row["body"],
                                [(asset["id"], asset["updated_at"]) for asset in row["assets"]]])
        }
    return repo_id, inbox


def update(path, repo, receipt=None, fetch=get):
    """One state file per consumer. Lock covers discovery, compare and atomic replace."""
    require(path.is_absolute() and path.parent == path.parent.resolve())
    parent = path.parent.stat()
    require(parent.st_uid == os.getuid() and not parent.st_mode & 0o077)
    # Lock the dedicated directory, avoiding lock-file symlinks and lost updates.
    fd = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        state = {"version": 1, "repo": repo, "acked": {}}
        if path.exists() or path.is_symlink():
            mode = path.lstat()
            require(stat.S_ISREG(mode.st_mode) and mode.st_uid == os.getuid()
                    and not mode.st_mode & 0o077)
            state = json.loads(path.read_bytes(), object_pairs_hook=unique)
            require(state["version"] == 1 and state["repo"] == repo)
        if receipt is None:
            repo_id, inbox = discover(repo, fetch)
            require(state.get("repo_id", repo_id) == repo_id)
            state["repo_id"] = repo_id
            current = {key: digest(item) for key, item in inbox.items()}
            changes = {k: v for k, v in inbox.items() if state["acked"].get(k) != current[k]}
            removed = sorted(set(state["acked"]) - set(current))
            batch = digest([repo, repo_id, current]) if changes or removed else None
            state["pending"] = {"receipt": batch, "snapshot": current}
            result = {"repo": repo, "receipt": batch, "changes": changes, "removed": removed}
        else:
            pending = state["pending"]
            require(re.fullmatch("[0-9a-f]{64}", receipt) and receipt == pending["receipt"])
            state["acked"] = pending["snapshot"]
            del state["pending"]
            result = {"repo": repo, "acknowledged": receipt}
        with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as tmp:
            tmp.write(json.dumps(state, sort_keys=True).encode())
            tmp.flush()
            os.fsync(tmp.fileno())
        try:
            os.replace(tmp.name, path)
            os.fsync(fd)
        finally:
            Path(tmp.name).unlink(missing_ok=True)
        return result
    finally:
        os.close(fd)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("validate").add_argument("file", type=Path)
    for name in ("poll", "ack"):
        command = commands.add_parser(name)
        command.add_argument("repo", help="OWNER/REPO")
        command.add_argument("--state", type=Path, required=True)
        if name == "ack":
            command.add_argument("receipt")
        else:
            command.add_argument("--signal", action="store_true",
                                 help="exit 10 on pending work, 0 if idle")
    args = parser.parse_args()
    try:
        if args.command == "validate":
            with args.file.open("rb") as f:
                result = handoff(f.read(MAX_HANDOFF_BYTES + 1))
        else:
            result = update(args.state, args.repo, getattr(args, "receipt", None))
        print(json.dumps(result, sort_keys=True))
        if getattr(args, "signal", False) and result["receipt"]:
            return 10
        return 0
    except HTTPError as error:
        print(f"GitHub HTTP {error.code}. Check access, rate limit and repository.", file=sys.stderr)
    except BlockingIOError:
        print("Inbox already in use. Retry later.", file=sys.stderr)
    except (HTTPException, OSError, TypeError, KeyError, AttributeError, ValueError, RecursionError):
        print("Check JSON, receipt, private directory, repository identity and API availability.",
              file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main())
