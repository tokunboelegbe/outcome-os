"""Fixed-origin read-only collection. Never render titles, names, refs or bodies."""

import re
from urllib.request import HTTPRedirectHandler, Request, build_opener

from . import REPO, VERSION, WEB, decode, merge, require, validate

API = "https://api.github.com/repos/" + REPO
REPO_ID = 1495863706
TASKS = {1: "B02", 2: "C09", 3: "C08", 4: "B01", 5: "B03", 6: "B04", 7: "B01", 8: "B09", 9: "B09"}
HISTORY_PRS = frozenset({7, 9, 11, 13})
# Additional history requires an exact reviewed PR/ref pair. Never follow a prefix.
REVIEW_HISTORY = {
    14: "review/historical-replay",
    15: "review/contract-rehearsal",
    16: "review/reply-discovery",
    17: "review/lovable-time",
}
CONCLUSIONS = {"success", "failure", "neutral", "cancelled", "skipped",
               "timed_out", "action_required", "stale", "startup_failure"}
MAX_RESPONSE = 16 * 1024 * 1024


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def get(route):
    request = Request(API + route, headers={
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
        "User-Agent": "Outcome-OS-Public-Activity/0.1.0",
    })
    with build_opener(NoRedirect()).open(request, timeout=15) as response:
        require(response.status == 200 and response.geturl() == API + route)
        return decode(response.read(MAX_RESPONSE + 1), MAX_RESPONSE)


def number(value):
    require(type(value) is int and 0 < value < 2**53)
    return value


def sha(value):
    require(isinstance(value, str) and re.fullmatch("[a-f0-9]{40}", value))
    return value


def receipt(identifier, at, kind, text, route, task="B01"):
    event = dict(version=VERSION, id="gh-" + identifier, at=at, actor="github",
                 kind=kind, task=task, depends_on=[], to=None, source="verified",
                 summary=text, evidence=[WEB + route])
    validate(event)
    return event


def project(kind, item):
    """Use the very same templates for list and single-item responses."""
    if kind == "issue":
        if "pull_request" in item:
            return
        n = number(item["number"])
        yield receipt(f"issue-{n}-opened", item["created_at"], "collaboration",
                      f"Issue #{n} opened.", f"issues/{n}", TASKS.get(n, "B01"))
    elif kind == "pr":
        n = number(item["number"])
        task = TASKS.get(n, "B01")
        yield receipt(f"pr-{n}-opened", item["created_at"], "collaboration",
                      f"Pull request #{n} opened.", f"pull/{n}", task)
        if item.get("merged_at"):
            yield receipt(f"pr-{n}-merged", item["merged_at"], "outcome",
                          f"Pull request #{n} merged.", f"pull/{n}", task)
    elif kind == "release":
        if item["draft"] is not False or not item["published_at"]:
            return
        n = number(item["id"])
        tag = item["tag_name"]
        task = "B02" if tag.startswith("historical-data-preparation-") else "B01"
        yield receipt(f"release-{n}", item["published_at"], "release",
                      "GitHub published a release.", f"releases/tag/{tag}", task)
    elif kind == "run":
        if item["status"] != "completed":
            return
        n, attempt = number(item["id"]), number(item["run_attempt"])
        conclusion = item["conclusion"]
        require(conclusion in CONCLUSIONS)
        kind = "test" if conclusion == "success" else "failure"
        summary = f"GitHub Actions run #{n}, attempt {attempt} concluded with {conclusion}."
        yield receipt(f"run-{n}-{attempt}-completed", item["updated_at"], kind,
                      summary, f"actions/runs/{n}/attempts/{attempt}")
    elif kind == "commit":
        digest = sha(item["sha"])
        yield receipt("commit-" + digest, item["commit"]["committer"]["date"],
                      "execution", f"Commit {digest[:7]} recorded.", "commit/" + digest)
    else:
        require(False)


def check_repository(fetch):
    repo = fetch("")
    require(repo["private"] is False and repo["full_name"] == REPO and repo["id"] == REPO_ID)


def collect(fetch=get):
    check_repository(fetch)
    events = []

    def read_page(kind, path):
        data = fetch(path)
        if kind == "run":
            data = data["workflow_runs"]
        require(type(data) is list and len(data) <= 100)
        for item in data:
            events.extend(project(kind, item))
        return data

    read_page("issue", "/issues?state=all&per_page=100")
    pulls = read_page("pr", "/pulls?state=all&per_page=100")
    read_page("release", "/releases?per_page=100")
    read_page("run", "/actions/runs?per_page=100")
    read_page("commit", "/commits?per_page=100")
    heads = {}
    for item in pulls:
        n = item["number"]
        head = item.get("head") or {}
        origin = head.get("repo") or {}
        if origin.get("full_name") != REPO or origin.get("id") != REPO_ID or origin.get("private", False) is not False:
            continue
        if n not in HISTORY_PRS:
            if n not in REVIEW_HISTORY or origin.get("private") is not False or head.get("ref") != REVIEW_HISTORY[n]:
                continue
        digest = sha(head["sha"])
        require(heads.setdefault(n, digest) == digest)
    for digest in sorted(set(heads.values())):
        read_page("commit", "/commits?per_page=100&sha=" + digest)
    return merge([], [], events)


MAX_LOOKUPS = 16
# Parse only canonical collector IDs. Never dereference an evidence URL or a
# repository response's pagination links, even when their hosts look valid.
ROUTES = (
    ("issue", r"gh-issue-([1-9][0-9]{0,15})-opened", "/issues/{}"),
    ("pr", r"gh-pr-([1-9][0-9]{0,15})-(?:opened|merged)", "/pulls/{}"),
    ("release", r"gh-release-([1-9][0-9]{0,15})", "/releases/{}"),
    ("run", r"gh-run-([1-9][0-9]{0,15})-([1-9][0-9]{0,8})-completed",
     "/actions/runs/{}/attempts/{}"),
    ("commit", r"gh-commit-([0-9a-f]{40})", "/commits/{}"),
)


def corroborate(events, current, fetch=get):
    """Require a nonempty proof set. Re-fetch only receipts absent from the window."""
    fresh = {row["id"]: row for row in current}
    claimed = [row for row in events if row["source"] == "verified"]
    require(claimed)
    pending = {}
    for row in claimed:
        validate(row)
        identifier = row["id"]
        if identifier in fresh:
            require(fresh[identifier] == row)
            continue
        for kind, pattern, template in ROUTES:
            match = re.fullmatch(pattern, identifier)
            if match:
                route = template.format(*match.groups())
                pending.setdefault((kind, route), []).append(row)
                break
        else:
            require(False)
    require(len(pending) <= MAX_LOOKUPS)
    if pending:
        check_repository(fetch)
    for (kind, route), expected in pending.items():
        observed = list(project(kind, fetch(route)))
        require(all(row in observed for row in expected))
    return len(claimed)
