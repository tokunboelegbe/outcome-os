"""Fixed-origin read-only collection. Never render titles, names, refs or bodies."""

import re
from urllib.request import HTTPRedirectHandler, Request, build_opener

from . import REPO, VERSION, WEB, decode, merge, require, validate

API = "https://api.github.com/repos/" + REPO
REPO_ID = 1495863706
TASKS = {1: "B02", 2: "C09", 3: "C08", 4: "B01", 5: "B03", 6: "B04", 7: "B01", 8: "B09"}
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


def collect(fetch=get):
    # All request paths are fixed here or derived from validated numeric IDs
    # and commit digests. Never follow Link headers or response URLs.
    repo = fetch("")
    require(repo["private"] is False and repo["full_name"] == REPO and repo["id"] == REPO_ID)

    def page(path):
        data = fetch(path)
        if path.startswith("/actions/"):
            data = data["workflow_runs"]
        require(type(data) is list and len(data) <= 100)
        return data

    events = []
    for item in page("/issues?state=all&per_page=100"):
        if "pull_request" in item:
            continue
        n = number(item["number"])
        events.append(receipt(f"issue-{n}-opened", item["created_at"], "collaboration",
                              f"Issue #{n} opened.", f"issues/{n}", TASKS.get(n, "B01")))

    refs = ["/commits?per_page=100"]
    for item in page("/pulls?state=all&per_page=100"):
        n = number(item["number"])
        task = TASKS.get(n, "B01")
        events.append(receipt(f"pr-{n}-opened", item["created_at"], "collaboration",
                              f"Pull request #{n} opened.", f"pull/{n}", task))
        if item.get("merged_at"):
            events.append(receipt(f"pr-{n}-merged", item["merged_at"], "outcome",
                                  f"Pull request #{n} merged.", f"pull/{n}", task))
        head = item.get("head", {}).get("repo") or {}
        if n == 7 and head.get("full_name") == REPO and head.get("id") == REPO_ID:
            refs.append("/commits?per_page=100&sha=" + sha(item["head"]["sha"]))

    for item in page("/releases?per_page=100"):
        if item["draft"] is not False or not item["published_at"]:
            continue
        n = number(item["id"])
        tag = item["tag_name"]
        require(type(item["prerelease"]) is bool)
        label = "prerelease" if item["prerelease"] else "release"
        task = "B02" if tag.startswith("historical-data-preparation-") else "B01"
        events.append(receipt(f"release-{n}", item["published_at"], "release",
                              f"GitHub published a {label}.", f"releases/tag/{tag}", task))

    for item in page("/actions/runs?per_page=100"):
        if item["status"] != "completed":
            continue
        n, attempt = number(item["id"]), number(item["run_attempt"])
        conclusion = item["conclusion"]
        require(conclusion in CONCLUSIONS)
        kind = "test" if conclusion == "success" else "failure"
        summary = f"GitHub Actions run #{n}, attempt {attempt} concluded with {conclusion}."
        events.append(receipt(f"run-{n}-{attempt}-completed", item["updated_at"], kind,
                              summary, f"actions/runs/{n}/attempts/{attempt}"))

    for route in refs:
        for item in page(route):
            digest = sha(item["sha"])
            events.append(receipt("commit-" + digest, item["commit"]["committer"]["date"],
                                  "execution", f"Commit {digest[:7]} recorded.", "commit/" + digest))
    return merge([], [], events)
