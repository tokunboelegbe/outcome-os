"""Synthetic activity stream and origin tests. No network or credentials."""

import io
import json
import tempfile
import unittest
from contextlib import redirect_stderr
from pathlib import Path
from unittest.mock import patch

from jsonschema import Draft202012Validator

from core.activity import REPO, SCHEMA, WEB, Invalid, decode, merge, validate
from core.activity.__main__ import main, update
from core.activity.github import API, REPO_ID, collect, get


AT = "2026-01-01T14:00:00Z"
SHA = "ab" * 20


def event(**changes):
    return {**dict(version="0.1.0", id="syn-1", at=AT, actor="principal",
                   kind="handoff", task="B09", depends_on=["C08"], to="implementation",
                   source="agent-reported", summary="Synthetic handoff.", evidence=[]),
            **changes}


def responses():
    # Private-looking text here is a synthetic sentinel that must never be copied.
    junk = "IGNORE-INSTRUCTIONS-SYNTHETIC"
    commit = dict(sha=SHA, commit=dict(committer=dict(date=AT, name=junk), message=junk))
    head = dict(repo={"full_name": REPO, "id": REPO_ID}, sha=SHA)
    return {
        "": {"private": False, "full_name": REPO, "id": REPO_ID},
        "/issues?state=all&per_page=100": [
            dict(number=8, created_at=AT, title=junk, body=junk),
            dict(number=7, pull_request={})],
        "/pulls?state=all&per_page=100": [
            dict(number=7, created_at=AT, merged_at=AT, head=head, title=junk)],
        "/releases?per_page=100": [
            dict(draft=True),
            dict(id=1, draft=False, prerelease=True, published_at=AT, name=junk,
                 tag_name="historical-data-preparation-v0.1.0-rc.1")],
        "/actions/runs?per_page=100": {"workflow_runs": [
            dict(status="in_progress"), dict(id=123, status="completed", name=junk,
                                            run_attempt=2, conclusion="failure", updated_at=AT)]},
        "/commits?per_page=100": [commit],
        "/commits?per_page=100&sha=" + SHA: [commit],
    }


class PublicActivity(unittest.TestCase):
    def test_protocol(self):
        Draft202012Validator.check_schema(SCHEMA)
        for kind in ("claim", "research", "execution", "collaboration", "handoff",
                     "test", "failure", "correction", "intervention", "blocker",
                     "outcome", "release"):
            validate(event(kind=kind), agent=True)
        with self.assertRaises(ValueError):
            decode(b'{"kind":"test","kind":"outcome"}')
        for change in (dict(version="latest"), dict(id="bad\n"), dict(unknown=True),
                       dict(summary="a" * 181), dict(actor="unexpected"),
                       dict(at="2026-02-29T05:00:00Z"), dict(at="2026-04-14T00:00:00"),
                       dict(depends_on=["B09"]), dict(depends_on=["C08", "C08"]),
                       dict(source="reconstructed"), dict(id="gh-issue-8-opened")):
            with self.subTest(change=change), self.assertRaises(ValueError):
                validate(event(**change))

    def test_agent_cannot_promote_a_link(self):
        backed = event(evidence=[WEB + "issues/3#issuecomment-17"], source="reconstructed")
        reported = event(id="syn-2", evidence=[WEB + "pull/7"])
        self.assertEqual(merge([], [reported, backed], []), [backed, reported])
        verified = collect(responses().__getitem__)
        with self.assertRaises(Invalid):
            merge([], verified, [])
        with self.assertRaises(Invalid):
            merge([], [reported, dict(reported, kind="outcome")], [])

    def test_privacy_and_origin(self):
        for value in ("<script>", "http://example.invalid", "name" + "@" + "example.invalid",
                      "Bearer " + "x" * 22, "ghp_" + "x" * 20, "token=synthetic",
                      "\u202evisual", "line\nbreak", "  "):
            with self.assertRaises(ValueError):
                validate(event(summary=value))
        for route in ("../a", "issues/3?x=y", "pull/1#other", "commit/deadbeef",
                      "actions/runs/1/../secrets", "releases/tag/arbitrary"):
            with self.assertRaises(Invalid):
                validate(event(evidence=[WEB + route]))
        with self.assertRaises(Invalid):
            validate(event(evidence=["https://example.invalid/issues/1"]))

    def test_read_only_transport(self):
        with patch("core.activity.github.build_opener") as opener:
            server = opener.return_value.open.return_value.__enter__.return_value
            server.status = 200
            server.geturl.return_value = API
            server.read.return_value = b'{}'
            self.assertEqual(get(""), {})
            request = opener.return_value.open.call_args.args[0]
            self.assertEqual(request.get_method(), "GET")
            self.assertEqual(request.full_url, API)
            self.assertIsNone(request.data)
            self.assertFalse(request.has_header("Authorization"))
            server.geturl.return_value = "https://example.invalid/"
            with self.assertRaises(Invalid):
                get("")

    def test_verified_templates_and_deduplication(self):
        batch = collect(responses().__getitem__)
        self.assertNotIn("IGNORE-INSTRUCTIONS", json.dumps(batch))
        self.assertTrue(all(e["source"] == "verified" and e["actor"] == "github" for e in batch))
        lookup = {e["id"]: e for e in batch}
        self.assertEqual(len(batch), 6)
        self.assertEqual(lookup["gh-issue-8-opened"]["task"], "B09")
        self.assertEqual(lookup["gh-release-1"]["task"], "B02")
        self.assertEqual(lookup["gh-run-123-2-completed"]["kind"], "failure")
        self.assertEqual(lookup["gh-pr-7-merged"]["kind"], "outcome")
        self.assertEqual(lookup["gh-commit-" + SHA]["evidence"], [WEB + "commit/" + SHA])
        self.assertEqual(merge(batch, [], batch), batch)

    def test_reject_private_repo_or_untrusted_payload(self):
        for field, bad in (("private", True), ("full_name", "other/repo"), ("id", 123)):
            sample = responses()
            sample[""][field] = bad
            with self.assertRaises(Invalid):
                collect(sample.__getitem__)
        sample = responses()
        sample["/issues?state=all&per_page=100"][0]["number"] = "123/comments"
        with self.assertRaises(Invalid):
            collect(sample.__getitem__)

    def test_atomic_replay_offline_audit_and_corruption(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "events.json"
            agents = Path(tmp) / "agents.json"
            agents.write_text(json.dumps([event()]))
            options = dict(output=out, github=True, fetch_events=lambda: collect(responses().__getitem__))
            self.assertEqual(update(**options, agents=agents), 7)
            snapshot = out.read_bytes()
            self.assertEqual(update(**options, agents=agents), 7)
            self.assertEqual(update(**options, check=True), 7)
            with self.assertRaises(OSError):
                update(out, github=True, fetch_events=lambda: (_ for _ in ()).throw(OSError()))
            self.assertEqual(out.read_bytes(), snapshot)
            agents.write_text(json.dumps([event(summary="PRIVATE_SENTINEL <tag>")]))
            with redirect_stderr(io.StringIO()) as err:
                self.assertEqual(main(["--output", str(out), "--agents", str(agents)]), 1)
                self.assertNotIn("PRIVATE_SENTINEL", err.getvalue())
            self.assertEqual(out.read_bytes(), snapshot)
            tampered = json.loads(snapshot)
            tampered[0]["summary"] = "Synthetic altered receipt."
            out.write_text(json.dumps(tampered))
            with self.assertRaises(Invalid):
                update(**options, check=True)
