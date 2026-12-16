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
        return json.loads(payload, object_pairs_hook=unique)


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
    parents = {}
    counts = {}
    replies = {}
    for row in pages(base, "issues?state=open&sort=created&direction=asc", fetch):
        n = number(row["number"])
        kind = "pull" if "pull_request" in row else "issue"
        url = f"https://github.com/{repo}/{'pull' if kind == 'pull' else 'issues'}/{n}"
        labels = sorted(LABELS.intersection(label["name"] for label in row["labels"]))
        key = f"{kind}/{n}"
        parent = f"{base}/issues/{n}".lower()
        require(parent not in parents)
        parents[parent] = key
        replies[key] = []
        count = row["comments"]
        require(type(count) is int and count >= 0)
        counts[key] = count
        inbox[key] = {
            "url": url, "labels": labels, "revision": digest([row["updated_at"], count])
        }
    issue_url = re.compile(re.escape(base.lower()) + r"/issues/([1-9][0-9]{0,18})")
    seen = set()
    for row in pages(base, "issues/comments", fetch):
        cid = number(row["id"])
        require(cid not in seen and type(row["body"]) is str)
        seen.add(cid)
        parent = row["issue_url"].lower()
        match = issue_url.fullmatch(parent)
        require(match is not None)
        n = number(int(match[1]))
        author = row["user"]
        sender = None if author is None else number(author["id"])
        key = parents.get(parent)
        if key in counts:
            counts[key] -= 1
        try:
            msg = handoff(row["body"])
        except (TypeError, ValueError, RecursionError):
            msg = None
        if msg and msg["issue"] == n:
            require(sender is not None)
            inbox[f"handoff/{cid}"] = {
                "url": f"https://github.com/{repo}/issues/{n}#issuecomment-{cid}",
                "sender_id": sender, "untrusted": msg,
            }
        elif key:
            # An edit can leave both parent timestamp and comment count unchanged.
            # Fold opaque reply fingerprints into the parent, never relay prose.
            body_hash = hashlib.sha256(row["body"].encode("utf-8")).hexdigest()
            replies[key].append([cid, sender, body_hash])
    require(not any(counts.values()))  # The feeds may have changed between requests.
    for key, items in replies.items():
        if items:
            inbox[key]["revision"] = digest([inbox[key]["revision"], sorted(items)])
    release_ids, asset_ids = set(), set()
    for row in pages(base, "releases", fetch):
        # A changing feed can repeat a row across pages, even across publication
        # states. Refuse the entire poll before a later row can mask an edit.
        rid = number(row["id"])
        require(rid not in release_ids)
        release_ids.add(rid)
        if row["draft"] or not row["published_at"]:
            continue
        assets = []
        for asset in row["assets"]:
            aid = number(asset["id"])
            require(aid not in asset_ids)
            asset_ids.add(aid)
            assets.append((aid, asset["updated_at"]))
        tag = row["tag_name"]
        inbox[f"release/{rid}"] = {
            "url": f"{base}/releases/{rid}", "prerelease": row["prerelease"] is True,
            "tag": tag if PUBLIC_TAG.fullmatch(tag) else None,
            "revision": digest([row["tag_name"], row["published_at"], row["body"], assets])
        }
    return repo_id, inbox


def check_snapshot(snapshot):
    require(type(snapshot) is dict)
    for key, value in snapshot.items():
        item = re.fullmatch(r"(?:issue|pull|release|handoff)/([1-9][0-9]{0,18})", key)
        require(item is not None)
        number(int(item[1]))
        require(type(value) is str and re.fullmatch("[0-9a-f]{64}", value))


def batch_digest(state, snapshot, nonce):
    # Identify one uninterrupted transition. Reappearing work needs a new receipt.
    return digest(["outcome-os/inbox/2", state["repo"], state["repo_id"],
                   state["acked"], snapshot, nonce])


def check_state(state, repo):
    require(type(state) is dict and set(state) - {"pending"} ==
            {"version", "repo", "repo_id", "acked"})
    version = state["version"]
    require(type(version) is int and version in (1, 2) and state["repo"] == repo)
    number(state["repo_id"])
    check_snapshot(state["acked"])
    if "pending" not in state:
        return
    pending = state["pending"]
    fields = {"receipt", "snapshot"} if version == 1 else {"receipt", "snapshot", "nonce"}
    require(type(pending) is dict and set(pending) == fields)
    current = pending["snapshot"]
    check_snapshot(current)
    if state["acked"] == current:
        require(pending["receipt"] is None and pending.get("nonce") is None)
    elif version == 1:
        # Old digests do not identify a unique delivery. Only a poll can migrate them.
        require(pending["receipt"] == digest([repo, state["repo_id"], current]))
    else:
        nonce = pending["nonce"]
        require(type(nonce) is str and re.fullmatch("[0-9a-f]{32}", nonce))
        require(pending["receipt"] == batch_digest(state, current, nonce))


def next_pending(state, current):
    if state["acked"] == current:
        return {"receipt": None, "snapshot": current, "nonce": None}
    previous = state.get("pending")
    if state["version"] == 2 and previous and previous["snapshot"] == current:
        return previous
    nonce = os.urandom(16).hex()
    return {"receipt": batch_digest(state, current, nonce), "snapshot": current, "nonce": nonce}


def update(path, repo, receipt=None, fetch=get):
    """One state file per consumer. Lock covers discovery, compare and atomic replace."""
    require(path.is_absolute() and path.parent == path.parent.resolve())
    parent = path.parent.stat()
    require(parent.st_uid == os.getuid() and not parent.st_mode & 0o077)
    # Lock the dedicated directory, avoiding lock-file symlinks and lost updates.
    fd = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        state = {"version": 2, "repo": repo, "acked": {}}
        if path.exists() or path.is_symlink():
            mode = path.lstat()
            require(stat.S_ISREG(mode.st_mode) and mode.st_uid == os.getuid()
                    and not mode.st_mode & 0o077)
            state = json.loads(path.read_bytes(), object_pairs_hook=unique)
            check_state(state, repo)
        if receipt is None:
            repo_id, inbox = discover(repo, fetch)
            require(state.get("repo_id", repo_id) == repo_id)
            state["repo_id"] = repo_id
            current = {key: digest(item) for key, item in inbox.items()}
            changes = {k: v for k, v in inbox.items() if state["acked"].get(k) != current[k]}
            removed = sorted(set(state["acked"]) - set(current))
            state["pending"] = next_pending(state, current)
            state["version"] = 2
            result = {"repo": repo, "receipt": state["pending"]["receipt"],
                      "changes": changes, "removed": removed}
        else:
            require(state["version"] == 2 and "pending" in state)
            pending = state["pending"]
            require(type(receipt) is str and re.fullmatch("[0-9a-f]{64}", receipt)
                    and receipt == pending["receipt"])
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
