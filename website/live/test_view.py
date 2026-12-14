"""Exercise actual saved events over loopback. Requires Playwright + Chromium."""
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
from shutil import which
from threading import Thread
import unittest

from playwright.sync_api import sync_playwright, expect


class BuildView(unittest.TestCase):
    def test_event_history(self):
        here = Path(__file__).resolve().parent
        events = json.loads((here / "events.json").read_text())
        self.assertGreaterEqual(len(events), 3)
        handler = partial(SimpleHTTPRequestHandler, directory=here.parent)
        server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
        self.addCleanup(server.server_close)
        Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.shutdown)
        url = f"http://127.0.0.1:{server.server_port}/live/?snapshot=1"
        with sync_playwright() as runner:
            with runner.chromium.launch(executable_path=which("chromium")) as browser:
                for width in (1440, 390):
                    with self.subTest(width=width):
                        page = browser.new_page(viewport={"width": width, "height": 900})
                        page.set_default_timeout(4000)
                        page.clock.install()
                        errors, external = [], []
                        page.on("pageerror", lambda e: errors.append(str(e)))
                        page.on("request", lambda req: external.append(req.url)
                                if not req.url.startswith("http://127.0.0.1:") else None)
                        history = events[:-1]
                        page.route("**/events.json", lambda route: route.fulfill(json=history))
                        page.goto(url)
                        loc = page.locator
                        expect(loc("#total")).to_have_text(str(len(history)))
                        expect(loc("#mode")).to_have_text("Snapshot")
                        expect(loc("#selected")).to_contain_text(history[-1]["summary"])
                        self.assertEqual(page.evaluate("document.body.scrollWidth"), width)
                        page.click("#deps")
                        expect(loc("#edges")).to_contain_text("→")
                        page.click("#agents")
                        expect(loc("#edges")).to_contain_text("→")
                        loc(".node").first.click()
                        expect(loc("#clear")).to_be_visible()
                        page.click("#clear")
                        page.select_option("#source", "verified")
                        expect(loc(".event")).to_have_count(sum(e["source"] == "verified" for e in history))
                        page.click("#clear")
                        page.click("#restart")
                        expect(loc("#total")).to_have_text("1")
                        page.click("#play")
                        expect(loc("#play")).to_have_attribute("aria-label", "Play replay")
                        expect(loc("#selected")).to_contain_text(history[0]["summary"])
                        expect(loc("#selected a").first).to_have_attribute("href", history[0]["evidence"][0])
                        page.click("#next")
                        expect(loc("#total")).to_have_text("2")
                        history.append(events[-1])
                        page.clock.fast_forward(15500)
                        expect(loc("#position")).to_have_text(f"2 / {len(events)}")
                        page.select_option("#speed", "8")
                        page.click("#play")
                        page.clock.run_for(500)
                        page.click("#play")
                        self.assertGreater(int(page.inner_text("#total")), 2)
                        loc("#cursor").press("End")
                        expect(loc("#selected")).to_contain_text(events[-1]["summary"])
                        loc("#cursor").press("Home")
                        expect(loc("#total")).to_have_text("1")
                        page.click("#latest")
                        expect(loc("#total")).to_have_text(str(len(events)))
                        index = next(i for i, e in enumerate(events)
                                     if any("/actions/runs/" in url for url in e["evidence"]))
                        page.click(f"#row-{index}")
                        run = next(link for link in events[index]["evidence"] if "/actions/runs/" in link)
                        expect(loc("#selected")).to_contain_text("Run " + run.split("/runs/")[1].split("/")[0])
                        page.click("#row-1")
                        expect(loc("#total")).to_have_text("2")
                        self.assertEqual(errors, [])
                        self.assertEqual(external, [])
                        page.close()


if __name__ == "__main__":
    unittest.main()
