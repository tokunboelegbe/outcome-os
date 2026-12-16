"""Check consumer replies using synthetic public feeds and a disposable inbox."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from tools.exchange import queue

REPO = "demo/public"
API = f"https://api.github.com/repos/{REPO}"
LEAK = "UNTRUSTED_free_text"
SAMPLE = json.loads(Path(queue.__file__).with_name("example.json").read_bytes())


class ReplyDiscovery(unittest.TestCase):
    def setUp(self):
        private = TemporaryDirectory()
        self.addCleanup(private.cleanup)
        self.path = Path(private.name).resolve() / "queue.json"
        self.issues = [dict(number=n, labels=[], updated_at="2026-12-14T10:00:00Z", comments=1)
                       for n in (2, 3, 7)]
        self.issues[-1]["pull_request"] = {}
        self.comments = [dict(id=n + 20, body=LEAK, user={"id": 12},
                              issue_url=f"{API}/issues/{n}") for n in (2, 3, 7)]

    def fetch(self, url):
        return {
            API: dict(private=False, id=41, full_name=REPO),
            API + "/issues?state=open&sort=created&direction=asc&per_page=100&page=1": self.issues,
            API + "/issues/comments?per_page=100&page=1": self.comments,
            API + "/releases?per_page=100&page=1": [],
        }[url]

    def poll(self, receipt=None):
        result = queue.update(self.path, REPO, receipt, self.fetch)
        self.assertNotIn(LEAK, json.dumps(result) + self.path.read_text())
        return result

    def settle(self):
        current = self.poll()
        self.assertIsNotNone(current["receipt"])
        self.poll(current["receipt"])
        self.assertIsNone(self.poll()["receipt"])

    def test_replies_at_constant_parent_count_and_time(self):
        self.settle()
        for index, key in enumerate(("issue/2", "issue/3", "pull/7")):
            with self.subTest(parent=key):
                self.comments[index]["body"] += " ✓" * 3000
                batch = self.poll()
                self.assertEqual(list(batch["changes"]), [key])
                self.assertEqual(set(batch["changes"][key]), {"labels", "revision", "url"})
                self.assertEqual(self.poll(), batch)
                self.settle()

    def test_replacement_and_attribution(self):
        self.settle()
        for change in (dict(id=31), dict(user={"id": 13}), dict(user=None)):
            self.comments[1].update(change)
            self.assertEqual(list(self.poll()["changes"]), ["issue/3"])
            self.settle()

    def test_closed_discussion_reactions_and_order_do_not_reopen_work(self):
        self.comments.append(dict(self.comments[0], id=42, issue_url=API + "/issues/42"))
        self.comments.append(dict(self.comments[0], id=98))
        self.issues[0]["comments"] += 1
        self.settle()
        self.comments[3]["body"] += " edited"
        self.comments[0].update(reactions={"total_count": 1}, user={"id": 12, "login": LEAK})
        self.comments.reverse()
        self.assertIsNone(self.poll()["receipt"])

    def test_structured_edits_keep_their_own_item(self):
        handoff = dict(SAMPLE, issue=3, next="review")
        self.comments[1]["body"] = json.dumps(handoff)
        self.settle()
        self.comments[1]["body"] = json.dumps(dict(handoff, next="reproduce"))
        self.assertEqual(list(self.poll()["changes"]), ["handoff/23"])
        self.settle()
        self.comments[1]["body"] = LEAK
        batch = self.poll()
        self.assertEqual(list(batch["changes"]), ["issue/3"])
        self.assertEqual(batch["removed"], ["handoff/23"])

    def test_inconsistent_feeds_preserve_prior_state(self):
        self.settle()
        prior = self.path.read_bytes()
        for change in (dict(id=22), dict(user={"id": True}), dict(body=None),
                       dict(issue_url=API + "/issues/8")):
            old = self.comments[1]
            self.comments[1] = dict(old, **change)
            with self.subTest(fields=list(change)), self.assertRaises(ValueError):
                self.poll()
            self.assertEqual(self.path.read_bytes(), prior)
            self.comments[1] = old
        self.comments.pop()
        with self.assertRaises(ValueError):
            self.poll()
        self.assertEqual(self.path.read_bytes(), prior)

    def test_missing_fields_cannot_change_receipts(self):
        self.settle()
        prior = self.path.read_bytes()
        for obj, key in ((self.issues[0], "comments"), (self.comments[1], "user")):
            original = obj.pop(key)
            with self.subTest(missing=key), self.assertRaises((KeyError, ValueError)):
                self.poll()
            self.assertEqual(self.path.read_bytes(), prior)
            obj[key] = original

    def test_pending_reply_invalidates_earlier_receipt(self):
        self.settle()
        self.comments[1]["body"] += " revised"
        first = self.poll()
        self.comments[0]["body"] += " revised"
        updated = self.poll()
        self.assertEqual(set(updated["changes"]), {"issue/2", "issue/3"})
        prior = self.path.read_bytes()
        with self.assertRaises(ValueError):
            self.poll(first["receipt"])
        self.assertEqual(self.path.read_bytes(), prior)
        self.assertEqual(self.poll(), updated)
