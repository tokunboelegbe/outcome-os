import contextlib
import fcntl
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from tools.exchange import queue

TOOL = Path(queue.__file__).parent
EXAMPLE = json.loads((TOOL / "example.json").read_bytes())
REPO = "demo/public"
BASE = f"https://api.github.com/repos/{REPO}"


class ExchangeTest(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.state = Path(d.name).resolve() / "inbox.json"
        self.repo = {"id": 12, "full_name": REPO, "private": False}
        self.issues = [
            {"number": 42, "labels": [{"name": "agent:ready"}, {"name": "LEAK"}],
             "updated_at": "yesterday", "title": "LEAK", "body": "$(LEAK)"},
            {"number": 43, "pull_request": {}, "labels": [], "updated_at": "today"}
        ]
        self.comments = [
            {"id": 7, "user": {"id": 123}, "issue_url": BASE + "/issues/42", "body": json.dumps(EXAMPLE)},
            {"id": 8, "user": {"id": 123}, "issue_url": BASE + "/issues/43", "body": json.dumps(EXAMPLE)},
            {"id": 9, "user": {"id": 456}, "issue_url": BASE + "/issues/42", "body": "LEAK"},
        ]
        self.releases = [
            {"id": 4, "draft": True},
            {"id": 5, "draft": False, "prerelease": True, "published_at": "today",
             "tag_name": "LEAK", "body": "LEAK", "assets": []},
        ]

    def fetch(self, url):
        for parent in self.issues:
            link = f"{BASE}/issues/{parent['number']}"
            parent["comments"] = sum(row["issue_url"] == link for row in self.comments)
        return {
            BASE: self.repo,
            BASE + "/issues?state=open&sort=created&direction=asc&per_page=100&page=1": self.issues,
            BASE + "/issues/comments?per_page=100&page=1": self.comments,
            BASE + "/releases?per_page=100&page=1": self.releases,
        }[url]

    def poll(self, receipt=None):
        return queue.update(self.state, REPO, receipt, self.fetch)

    def test_public_inbox_omits_untrusted_text_and_drafts(self):
        result = self.poll()
        self.assertEqual(set(result["changes"]), {"issue/42", "pull/43", "release/5", "handoff/7"})
        self.assertEqual(result["changes"]["issue/42"]["labels"], ["agent:ready"])
        self.assertNotIn("LEAK", json.dumps(result))
        self.assertNotIn("LEAK", self.state.read_text())
        self.assertEqual(self.state.stat().st_mode & 0o777, 0o600)

    def test_release_and_handoff_metadata_are_narrow(self):
        self.releases[1]["tag_name"] = "historical-data-preparation-v0.1.0"
        result = self.poll()["changes"]
        self.assertEqual(result["release/5"]["tag"], self.releases[1]["tag_name"])
        self.assertEqual(result["handoff/7"]["sender_id"], 123)
        self.assertEqual(result["handoff/7"]["untrusted"], EXAMPLE)

    def test_skill_release_candidate_discovery(self):
        tag = "historical-data-preparation-v0.1.0-rc.1"
        self.releases[1]["tag_name"] = tag
        item = self.poll()["changes"]["release/5"]
        self.assertEqual(item["tag"], tag)
        self.assertTrue(item["prerelease"])

    def test_schema_and_wire_parser_agree_on_field_constraints(self):
        from jsonschema import Draft202012Validator

        Draft202012Validator.check_schema(queue.SCHEMA)
        validator = Draft202012Validator(queue.SCHEMA)
        for good in (EXAMPLE, dict(EXAMPLE, issue=1, evidence="issue/1"),
                     dict(EXAMPLE, issue=2147483647, evidence="actions-run/123")):
            validator.validate(good)
            self.assertEqual(queue.handoff(json.dumps(good)), good)
        for change in ({"contract": "0.1.0\n"}, {"evidence": "issue/7\n"},
                       {"contract": "0.1.0\r\n"}, {"evidence": "pending\n"},
                       {"issue": 0}, {"issue": 2147483648}, {"issue": True},
                       {"issue": "42"}, {"issue": 42.1}, {"to": "framework"}):
            bad = dict(EXAMPLE, **change)
            with self.subTest(change=change):
                self.assertFalse(validator.is_valid(bad))
                with self.assertRaises(ValueError):
                    queue.handoff(json.dumps(bad))

    def test_wire_constraints_before_lossy_json_decoding(self):
        from jsonschema import Draft202012Validator

        validator = Draft202012Validator(queue.SCHEMA)
        text = json.dumps(EXAMPLE)
        # Schema validation sees the numeric value, not its original token.
        for token in ("42.0", "42e0", "4.2e1"):
            raw = text.replace('"issue": 42', '"issue": ' + token)
            validator.validate(json.loads(raw))
            with self.assertRaises(ValueError):
                queue.handoff(raw)
        for raw in (text.ljust(2048), text.encode().ljust(2048)):
            self.assertEqual(queue.handoff(raw), EXAMPLE)
            with self.assertRaises(ValueError):
                queue.handoff(raw.ljust(2049))
        with self.assertRaises(ValueError):
            queue.handoff(text.encode("utf-16"))

    def test_api_is_fixed_to_get_and_refuses_redirects(self):
        self.assertIsNone(queue.NoRedirect().redirect_request(
            None, None, 301, "", {}, "https://evil.invalid"))
        with patch.object(queue, "build_opener") as opener:
            response = opener.return_value.open.return_value.__enter__.return_value
            response.status = 200
            response.read.return_value = b"{}"
            self.assertEqual(queue.get(BASE), {})
            req = opener.return_value.open.call_args.args[0]
            self.assertEqual(req.get_method(), "GET")
            self.assertIsNone(req.get_header("Authorization"))
            self.assertIsNone(req.data)

    def test_retry_until_ack_and_no_duplicates(self):
        first = self.poll()
        self.assertEqual(first, self.poll())
        self.poll(first["receipt"])
        self.assertIsNone(self.poll()["receipt"])
        self.issues[0]["updated_at"] = "tomorrow"
        self.issues.pop()
        changed = self.poll()
        self.assertEqual(changed["removed"], ["pull/43"])
        self.assertEqual(list(changed["changes"]), ["issue/42"])
        self.poll(changed["receipt"])
        self.assertIsNone(self.poll()["receipt"])

    def test_stale_receipt_cannot_hide_new_work(self):
        old = self.poll()
        self.comments[0]["body"] = json.dumps(dict(EXAMPLE, next="review"))
        new = self.poll()
        with self.assertRaises(ValueError):
            self.poll(old["receipt"])
        self.assertEqual(new, self.poll())

    def test_reappearing_release_needs_a_new_ack(self):
        first = self.poll()
        self.poll(first["receipt"])
        release = self.releases.pop()
        removal = self.poll()
        self.assertEqual(removal["removed"], ["release/5"])
        self.poll(removal["receipt"])
        self.releases.append(release)
        returned = self.poll()
        self.assertEqual(list(returned["changes"]), ["release/5"])
        self.assertNotEqual(first["receipt"], returned["receipt"])
        self.reject_ack(first["receipt"])
        self.assertEqual(self.poll(), returned)
        self.poll(returned["receipt"])
        self.reject_ack(returned["receipt"])
        self.assertIsNone(self.poll()["receipt"])

    def reject_ack(self, receipt):
        old = self.state.read_bytes()
        with self.assertRaises(ValueError):
            queue.update(self.state, REPO, receipt, fetch=lambda _: self.fail("ack fetched"))
        self.assertEqual(old, self.state.read_bytes())

    def test_changed_then_restored_handoff_invalidates_old_receipt(self):
        initial = self.poll()
        comment = self.comments.pop(0)
        middle = self.poll()
        self.comments.insert(0, comment)
        final = self.poll()
        self.assertEqual(initial["changes"], final["changes"])
        self.assertEqual(len({row["receipt"] for row in (initial, middle, final)}), 3)
        self.reject_ack(initial["receipt"])
        self.reject_ack(middle["receipt"])
        self.assertEqual(final, self.poll())

    def test_independent_inboxes_cannot_ack_each_other(self):
        batch = self.poll()
        second = self.state.with_name("other.json")
        other = queue.update(second, REPO, fetch=self.fetch)
        self.assertEqual(batch["changes"], other["changes"])
        self.assertNotEqual(batch["receipt"], other["receipt"])
        self.reject_ack(other["receipt"])

    def test_pending_corruption_is_preserved_on_poll_and_ack(self):
        batch = self.poll()
        original = self.state.read_bytes()
        for key in ("repo_id", "acked", "item", "receipt", "nonce", "version", "empty"):
            state = json.loads(original)
            pending = state["pending"]
            if key == "repo_id":
                state["repo_id"] += 1
            elif key == "acked":
                state["acked"]["issue/42"] = "a" * 64
            elif key == "item":
                pending["snapshot"].pop("release/5")
            elif key == "receipt":
                pending["receipt"] = "b" * 64
            elif key == "nonce":
                pending["nonce"] = "a" * 32
            elif key == "version":
                state["version"] = True
            else:
                state["acked"] = pending["snapshot"]
            with self.subTest(key=key):
                self.state.write_text(json.dumps(state))
                self.reject_ack(batch["receipt"])
                old = self.state.read_bytes()
                with self.assertRaises(ValueError):
                    queue.update(self.state, REPO, fetch=lambda _: self.fail("poll fetched"))
                self.assertEqual(self.state.read_bytes(), old)

    def test_legacy_migration_never_acknowledges_unconfirmed_work(self):
        initial = self.poll()
        baseline = json.loads(self.state.read_bytes())["pending"]["snapshot"]
        saved = baseline.copy()
        saved.pop("release/5")
        legacy = queue.digest([REPO, self.repo["id"], baseline])
        state = dict(version=1, repo=REPO, repo_id=self.repo["id"], acked=saved,
                     pending=dict(receipt=legacy, snapshot=baseline))
        self.state.write_text(json.dumps(state))
        self.reject_ack(legacy)
        old = self.state.read_bytes()
        with self.assertRaises(TimeoutError):
            queue.update(self.state, REPO, fetch=lambda _: (_ for _ in ()).throw(TimeoutError()))
        self.assertEqual(old, self.state.read_bytes())
        migrated = self.poll()
        self.assertEqual(list(migrated["changes"]), ["release/5"])
        self.assertNotEqual(migrated["receipt"], legacy)
        self.assertEqual(json.loads(self.state.read_bytes())["acked"], saved)
        self.reject_ack(legacy)
        self.reject_ack(initial["receipt"])
        self.assertEqual(migrated, self.poll())
        self.poll(migrated["receipt"])
        self.assertIsNone(self.poll()["receipt"])

    def test_legacy_idle_migrates_without_replaying_handled_items(self):
        self.poll()
        baseline = json.loads(self.state.read_bytes())["pending"]["snapshot"]
        for idle in (False, True):
            state = dict(version=1, repo=REPO, repo_id=self.repo["id"], acked=baseline)
            if idle:
                state["pending"] = dict(receipt=None, snapshot=baseline)
            self.state.write_text(json.dumps(state))
            self.assertEqual(self.poll(), dict(repo=REPO, changes={}, removed=[], receipt=None))
            self.assertEqual(json.loads(self.state.read_bytes())["version"], 2)
            self.reject_ack("0" * 64)

    def test_impossible_item_ids_do_not_migrate(self):
        for key in ("release/0", "issue/01", "pull/9223372036854775808",
                    "handoff/9999999999999999999", "unknown/42"):
            with self.subTest(key=key):
                state = dict(version=1, repo=REPO, repo_id=12, acked={key: "a" * 64})
                self.state.write_text(json.dumps(state))
                self.state.chmod(0o600)
                original = self.state.read_bytes()
                with self.assertRaises(ValueError):
                    self.poll()
                self.assertEqual(original, self.state.read_bytes())

    def test_removal_only_retry_after_idle_boundary(self):
        self.poll(self.poll()["receipt"])
        item = self.releases.pop()
        first = self.poll()
        self.assertEqual(first["changes"], {})
        self.assertEqual(first["removed"], ["release/5"])
        self.releases.append(item)
        self.assertIsNone(self.poll()["receipt"])
        self.releases.pop()
        second = self.poll()
        self.assertEqual(second["removed"], ["release/5"])
        self.reject_ack(first["receipt"])
        self.assertEqual(self.poll(), second)
        self.poll(second["receipt"])
        self.assertIsNone(self.poll()["receipt"])

    def test_failed_poll_preserves_receipt_and_public_identity(self):
        current = self.poll()
        saved = self.state.read_bytes()
        self.repo["private"] = True
        with self.assertRaises(ValueError):
            self.poll()
        self.repo.update(private=False, id=13)
        with self.assertRaises(ValueError):
            self.poll()
        with self.assertRaises(TimeoutError):
            queue.update(self.state, REPO, fetch=lambda url: (_ for _ in ()).throw(TimeoutError()))
        self.assertEqual(saved, self.state.read_bytes())
        self.poll(current["receipt"])

    def test_repository_validation_precedes_network_call(self):
        for repo in ["../demo", "a/b?token", "a/b#c", "https://example.org", "a/b/../../c"]:
            with self.subTest(repo=repo), self.assertRaises(ValueError):
                queue.discover(repo, lambda url: self.fail("network"))

    def test_pagination_and_page_budget(self):
        results = list(queue.pages(BASE, "releases",
                                  lambda url: list(range(100)) if url.endswith("page=1") else [100]))
        self.assertEqual(results, list(range(101)))
        with self.assertRaises(ValueError):
            list(queue.pages(BASE, "releases", lambda url: [None] * 100))

    def test_reject_injection_unknown_fields_and_duplicate_keys(self):
        self.assertEqual(queue.handoff(json.dumps(EXAMPLE)), EXAMPLE)
        for bad in [dict(EXAMPLE, tests="run me"), dict(EXAMPLE, issue=True),
                    dict(EXAMPLE, contract="0.1.1\n"), dict(EXAMPLE, to="framework"),
                    dict(EXAMPLE, token="LEAK"), dict(EXAMPLE, protocol="outcome-os/handoff/2"),
                    dict(EXAMPLE, evidence="https://evil.invalid"), {}, []]:
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                queue.handoff(json.dumps(bad))
        with self.assertRaises(ValueError):
            queue.handoff('{"issue":5,' + json.dumps(EXAMPLE)[1:])

    def test_reject_symlink_insecure_permissions_and_overlapping_poll(self):
        self.state.symlink_to(self.state.parent / "missing")
        with self.assertRaises(ValueError):
            self.poll()
        self.state.unlink()
        fd = os.open(self.state.parent, os.O_RDONLY | os.O_DIRECTORY)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX)
            with self.assertRaises(BlockingIOError):
                self.poll()
        finally:
            os.close(fd)
        self.state.parent.chmod(0o755)
        with self.assertRaises(ValueError):
            self.poll()

    def test_signal_exit_status_and_secret_safe_failure(self):
        for result, code in [({"receipt": None}, 0), ({"receipt": "hash"}, 10)]:
            with patch.object(sys, "argv", ["q", "poll", REPO, "--state", str(self.state), "--signal"]), \
                    patch.object(queue, "update", return_value=result), \
                    contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(queue.main(), code)
        self.state.write_text("LEAK")
        self.state.chmod(0o600)
        stream = io.StringIO()
        with patch.object(sys, "argv", ["q", "poll", REPO, "--state", str(self.state)]), \
                contextlib.redirect_stderr(stream):
            self.assertEqual(queue.main(), 1)
        self.assertNotIn("LEAK", stream.getvalue())

    @unittest.skipUnless(shutil.which("flock"), "scheduler requires Linux flock")
    def test_tick_only_wakes_fixed_worker_on_pending(self):
        d = self.state.parent
        worker = d / "worker"
        worker.write_text('#!/bin/sh\ntest "$#" = 0 && echo awake\n')
        worker.chmod(0o700)
        script = shutil.copy(TOOL / "tick.sh", d)
        for code in [10, 0, 1]:
            (d / "queue.py").write_text(f'print("$(LEAK)")\nraise SystemExit({code})')
            result = subprocess.run(["sh", script, REPO, self.state, worker],
                                    text=True, capture_output=True, timeout=5)
            self.assertEqual(result.returncode, 1 if code == 1 else 0)
            self.assertEqual(result.stdout, "awake\n" if code == 10 else "")
            self.assertEqual(result.stderr, "")

    def test_duplicate_release_cannot_hide_an_edit_or_create_work(self):
        original = self.releases[1]
        self.poll(self.poll()["receipt"])
        self.assertIsNone(self.poll()["receipt"])
        saved = self.state.read_bytes()
        for duplicate in (dict(original), dict(original, body="revised"),
                          {"id": 5, "draft": True}, dict(original, published_at=None)):
            for ordered in ([duplicate, original], [original, duplicate]):
                self.releases = ordered
                with self.subTest(rows=ordered):
                    with self.assertRaises(ValueError):
                        self.poll()
                    self.assertEqual(self.state.read_bytes(), saved)
        self.releases = [dict(original, body="revised")]
        self.assertEqual(list(self.poll()["changes"]), ["release/5"])

    def test_cross_page_duplicate_release_preserves_pending_receipt(self):
        expected = self.poll()
        saved = self.state.read_bytes()
        first = [self.releases[1]] + [{"id": n, "draft": True} for n in range(6, 105)]
        self.assertEqual(len(first), 100)
        for duplicate in (dict(first[0], body="revised"), dict(first[-1])):
            def fetch_page(url):
                if url == BASE + "/releases?per_page=100&page=1":
                    return first
                if url == BASE + "/releases?per_page=100&page=2":
                    return [duplicate]
                return self.fetch(url)

            with self.subTest(repeated_id=duplicate["id"]):
                with self.assertRaises(ValueError):
                    queue.update(self.state, REPO, fetch=fetch_page)
                self.assertEqual(self.state.read_bytes(), saved)
        self.assertEqual(self.poll(), expected)

    def test_duplicate_assets_in_visible_releases_fail_closed(self):
        original = self.releases[1]
        # Release and asset identifiers have independent namespaces.
        asset = {"id": 5, "updated_at": "today"}
        original["assets"] = [asset]
        expected = self.poll()
        saved = self.state.read_bytes()
        changed = dict(asset, updated_at="tomorrow")
        for releases in ([dict(original, assets=[asset, changed])],
                         [original, dict(original, id=6, assets=[changed])]):
            self.releases = releases
            with self.subTest(release_count=len(releases)):
                with self.assertRaises(ValueError):
                    self.poll()
                self.assertEqual(self.state.read_bytes(), saved)
        self.releases = [original]
        self.assertEqual(self.poll(), expected)

    def test_repeated_json_keys_cannot_mask_a_duplicate_id(self):
        with patch.object(queue, "build_opener") as opener:
            response = opener.return_value.open.return_value.__enter__.return_value
            response.status = 200
            response.read.return_value = b'[{"id":5},{"id":5,"id":6}]'
            with self.assertRaises(ValueError):
                queue.get(BASE)
