"""Offline browser challenge for a partial GitHub refresh and recovery."""
from pathlib import Path
from shutil import which
import unittest

from playwright.sync_api import expect, sync_playwright


class StaleHistory(unittest.TestCase):
    def test_failed_last_read_keeps_history_visible_until_recovery(self):
        here = Path(__file__).resolve().parent
        origin = "https://viewer.invalid/live/"
        repo = dict(id=1495863706, full_name="tokunboelegbe/outcome-os", private=False)
        api = "https://api.github.com/repos/" + repo["full_name"]
        digest = "a" * 40
        stamp = "2026-01-01T12:00:00Z"
        branch = "/commits?per_page=100&sha=" + digest
        issues = "/issues?state=all&per_page=100"
        data = {
            "": repo,
            issues: [dict(number=1, created_at=stamp)],
            "/pulls?state=all&per_page=100": [
                dict(number=14, created_at=stamp, head=dict(repo=repo, sha=digest,
                                                           ref="review/historical-replay"))],
            "/releases?per_page=100": [],
            "/actions/runs?per_page=100": {"workflow_runs": []},
            "/commits?per_page=100": [],
            branch: [dict(sha=digest, commit=dict(committer=dict(date=stamp)))],
        }
        failures = []
        offline = False

        def respond(route):
            request = route.request
            if request.method == "GET":
                url = request.url
                if url == origin + "events.json":
                    return route.fulfill(json=[])
                if url.startswith(origin) and url[len(origin):] in ("", "view.js", "view.css", "page.css", "source.js"):
                    return route.fulfill(path=here / (url[len(origin):] or "index.html"))
                if url == "https://viewer.invalid/mark.svg":
                    return route.fulfill(path=here.parent / "mark.svg")
                if url.startswith(api) and url[len(api):] in data:
                    path = url[len(api):]
                    headers = {"Access-Control-Allow-Origin": "https://viewer.invalid"}
                    if offline and path == branch:
                        return route.fulfill(status=503, body="SUPPRESSED", headers=headers)
                    return route.fulfill(json=data[path], headers=headers)
            failures.append("unexpected request")
            route.abort()

        with sync_playwright() as runner:
            with runner.chromium.launch(executable_path=which("chromium")) as browser:
                page = browser.new_page(service_workers="block")
                page.on("pageerror", lambda _: failures.append("page error"))
                page.route("**/*", respond)
                page.clock.install()
                page.goto(origin)
                loc = page.locator
                expect(loc("#mode")).to_have_text("Live feed")
                expect(loc("#total")).to_have_text("3")
                offline = True
                data[issues].append(dict(number=2, created_at=stamp))
                page.clock.fast_forward(601000)
                expect(loc("#mode")).to_have_text("Stale")
                expect(loc("#warn")).to_be_visible()
                expect(loc("#warn")).to_contain_text("GitHub is unavailable")
                expect(loc("#warn")).not_to_contain_text("SUPPRESSED")
                expect(loc("#total")).to_have_text("3")
                offline = False
                page.clock.fast_forward(601000)
                expect(loc("#mode")).to_have_text("Live feed")
                expect(loc("#warn")).to_be_hidden()
                expect(loc("#total")).to_have_text("4")
                self.assertEqual(failures, [])


if __name__ == "__main__":
    unittest.main()
