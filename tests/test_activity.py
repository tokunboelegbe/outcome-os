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

    def test_empty_or_agent_only_feed_cannot_claim_live_verification(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "feed.json"
            for batch in ([], [event()]):
                out.write_text(json.dumps(batch))
                with self.assertRaises(Invalid):
                    update(out, check=True, github=True,
                           fetch_events=lambda: collect(responses().__getitem__))

    def test_old_receipts_use_exact_routes_and_attempts(self):
        from core.activity.github import corroborate
        data = responses()
        old = collect(data.__getitem__)
        queries = {
            "": data[""],
            "/issues/8": data["/issues?state=all&per_page=100"][0],
            "/pulls/7": data["/pulls?state=all&per_page=100"][0],
            "/actions/runs/123/attempts/2": data["/actions/runs?per_page=100"]["workflow_runs"][1],
            "/releases/1": data["/releases?per_page=100"][1],
            "/commits/" + SHA: data["/commits?per_page=100"][0],
        }
        visited = []
        def read(route):
            visited.append(route)
            return queries[route]

        # A later successful attempt cannot replace a prior failed attempt.
        next_run = responses()
        next_run["/actions/runs?per_page=100"]["workflow_runs"][1].update(
            run_attempt=3, conclusion="success")
        recent = [r for r in collect(next_run.__getitem__) if r["kind"] == "test"]
        self.assertEqual(corroborate(old, recent, read), 6)
        self.assertCountEqual(visited, list(queries))
        queries["/actions/runs/123/attempts/2"]["run_attempt"] = 3
        with self.assertRaises(Invalid):
            corroborate(old, recent, read)

    def test_history_rejects_tampering_and_limits_reads(self):
        from core.activity.github import MAX_LOOKUPS, corroborate, project
        issue = next(project("issue", dict(number=8, created_at=AT)))
        data = responses()
        data["/issues/8"] = dict(number=8, created_at=AT)
        with self.assertRaises(Invalid):
            corroborate([dict(issue, at="2026-01-02T14:00:00Z")], [], data.__getitem__)
        with self.assertRaises(Invalid):
            corroborate([dict(issue, id="gh-arbitrary")], [], {}.__getitem__)
        many = [next(project("issue", dict(number=n + 1, created_at=AT)))
                for n in range(MAX_LOOKUPS + 1)]
        with self.assertRaises(Invalid):
            corroborate(many, [], {}.__getitem__)
        with self.assertRaises(Invalid):
            corroborate([issue], [], {"": dict(data[""], private=True)}.__getitem__)
        # Never consult another endpoint to rescue a mismatch in the window.
        with self.assertRaises(Invalid):
            corroborate([issue], [dict(issue, task="OTHER")], {}.__getitem__)

    def test_promotion_stability_and_decimal_sha(self):
        data = responses()
        data["/commits?per_page=100"][0]["sha"] = "00" + "1" * 38
        before = collect(data.__getitem__)
        data["/releases?per_page=100"][1]["prerelease"] = False
        self.assertEqual(before, collect(data.__getitem__))
        for item in [event(id="syn-00" + "1" * 38), event(summary="00" + "1" * 12)]:
            with self.assertRaises(Invalid):
                validate(item, agent=True)

    def test_distinct_trusted_pull_heads_and_shared_history(self):
        data = responses()
        pulls = data["/pulls?state=all&per_page=100"]
        digest = "cd" * 20
        local = dict(full_name=REPO, id=REPO_ID)
        pulls.extend([dict(number=9, created_at=AT, head=dict(repo=local, sha=digest)),
                      dict(number=12, created_at=AT, head=dict(repo=local, sha="ef" * 20))])
        path = "/commits?per_page=100&sha="
        data[path + digest] = [dict(sha=digest, commit=dict(committer=dict(date=AT))),
                               data["/commits?per_page=100"][0]]
        calls = []

        def read(route):
            if route.startswith(path):
                calls.append(route)
            return data[route]

        events = collect(read)
        self.assertCountEqual(calls, [path + SHA, path + digest])
        commits = [e for e in events if e["id"].startswith("gh-commit-")]
        self.assertEqual(len(commits), 2)
        self.assertEqual({e["task"] for e in commits}, {"B01"})
        self.assertEqual(next(e["task"] for e in events if e["id"] == "gh-pr-9-opened"), "B09")
        for repo in (dict(local, id=1), dict(local, full_name="other/repo"), None):
            calls.clear()
            pulls[1]["head"] = dict(repo=repo, sha=digest)
            collect(read)
            self.assertEqual(calls, [path + SHA])
        calls.clear()
        pulls[1]["head"] = dict(repo=local, sha=SHA)
        collect(read)
        self.assertEqual(calls, [path + SHA])
        pulls.append(dict(number=9, created_at=AT, head=dict(repo=local, sha=digest)))
        with self.assertRaises(Invalid):
            collect(read)

    def test_server_history_includes_verified_same_repository_workstreams_only(self):
        data = responses()
        pulls = data["/pulls?state=all&per_page=100"]
        path = "/commits?per_page=100&sha="
        repo = dict(full_name=REPO, id=REPO_ID)
        watched = (9, 11, 13)
        for number in watched:
            digest = f"{number:040x}"
            pulls.append(dict(number=number, created_at=AT, head=dict(repo=repo, sha=digest)))
            data[path + digest] = [dict(sha=digest, commit=dict(committer=dict(date=AT))),
                                   data["/commits?per_page=100"][0]]
        pulls.append(dict(number=15, created_at=AT, head=dict(repo=repo, sha="fe" * 20)))
        calls = []

        def fetch(route):
            if route.startswith(path):
                calls.append(route[len(path):])
            return data[route]

        rows = collect(fetch)
        self.assertCountEqual(calls, [SHA, *(f"{n:040x}" for n in watched)])
        self.assertEqual(sum(row["id"].startswith("gh-commit-") for row in rows), 4)
        for other in (None, dict(repo, id=1), dict(repo, full_name="foreign/repo")):
            calls.clear()
            for pull in pulls[2:4]:
                pull["head"]["repo"] = other
            collect(fetch)
            self.assertCountEqual(calls, [SHA, f"{9:040x}"])
        calls.clear()
        for pull in pulls[2:4]:
            pull["head"] = dict(repo=repo, sha=SHA)
        collect(fetch)
        self.assertCountEqual(calls, [SHA, f"{9:040x}"])
