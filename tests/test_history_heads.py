"""Prove exactly which public branch histories can add commit receipts."""
import json
import unittest

from core.activity import REPO, Invalid
from core.activity.github import REPO_ID, collect


class HistoryHeads(unittest.TestCase):
    def setUp(self):
        self.calls = []
        self.repo = dict(id=REPO_ID, full_name=REPO, private=False)
        self.at = "2026-01-01T01:01:01Z"
        self.pulls = [
            dict(number=n, created_at=self.at, title="DO-NOT-SHOW",
                 head=dict(repo=self.repo, ref=ref, sha=f"{n:040x}"))
            for n, ref in [(7, "build/foundation"), (9, "build/live"),
                           (11, "build/verification"), (13, "build/execution-receipts"),
                           (14, "review/historical-replay"), (15, "review/contract-rehearsal"),
                           (16, "review/reply-discovery"), (17, "review/lovable-time")]
        ]

    def fetch(self, path):
        self.calls.append(path)
        if path.startswith("/commits?per_page=100&sha="):
            return [dict(sha=path.split("=")[-1],
                         commit=dict(committer=dict(date=self.at), message="DO-NOT-SHOW"))]
        return {"": self.repo, "/issues?state=all&per_page=100": [],
                "/pulls?state=all&per_page=100": self.pulls,
                "/releases?per_page=100": [], "/actions/runs?per_page=100": {"workflow_runs": []},
                "/commits?per_page=100": []}[path]

    def test_history_bound_and_public_fields(self):
        events = collect(self.fetch)
        self.assertEqual(len(self.calls), 14)
        self.assertEqual({e["id"] for e in events if e["kind"] == "execution"},
                         {"gh-commit-" + p["head"]["sha"] for p in self.pulls})
        self.assertNotRegex(json.dumps(events), "DO-NOT-SHOW|review/")

    def test_reject_unreviewed_or_conflicting_heads(self):
        for number, head in [(14, {"ref": "review/other"}), (15, {"ref": None}),
                             (16, {"repo": dict(self.repo, id=2)}),
                             (17, {"repo": dict(self.repo, private=True)})]:
            item = next(p for p in self.pulls if p["number"] == number)
            item["head"].update(head)
        self.pulls.append(dict(self.pulls[4], number=77))
        self.pulls[0]["head"]["sha"] = self.pulls[1]["head"]["sha"]
        self.assertEqual(sum(e["kind"] == "execution" for e in collect(self.fetch)), 3)
        self.assertEqual(len(self.calls), 9)
        self.pulls.append(dict(self.pulls[0], head=dict(self.pulls[0]["head"], sha="d" * 40)))
        with self.assertRaises(Invalid):
            collect(self.fetch)
