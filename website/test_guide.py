"""Optional offline interaction checks. Requires Playwright and Chromium."""
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread
from shutil import which
import unittest

from playwright.sync_api import sync_playwright


class Guide(unittest.TestCase):
    def test_local_guide(self):
        handler = partial(SimpleHTTPRequestHandler, directory=Path(__file__).resolve().parent)
        server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
        self.addCleanup(server.server_close)
        Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.shutdown)
        url = f"http://127.0.0.1:{server.server_port}/"
        with sync_playwright() as runner:
            with runner.chromium.launch(executable_path=which('chromium')) as browser:
                for width in [375, 768, 1366]:
                    with self.subTest(width=width):
                        page = browser.new_page(viewport={'width': width, 'height': 900})
                        faults, external = [], []
                        page.on('pageerror', lambda error: faults.append(str(error)))
                        page.on('request', lambda req: external.append(req.url)
                                if not req.url.startswith(url) else None)
                        page.goto(url)
                        page.set_default_timeout(4000)
                        self.assertEqual(page.evaluate('document.body.scrollWidth'), width)
                        if width < 760:
                            page.click('.menu')
                        page.click('nav a[href="#install"]')
                        page.click('summary')
                        self.assertIn('sha256sum', page.inner_text('details'))
                        self.assertEqual(page.evaluate('document.body.scrollWidth'), width)
                        page.get_by_role('button', name='Command line').click()
                        self.assertIn('--scope synthetic', page.inner_text('#terminal'))
                        self.assertFalse(page.is_visible('#agent'))
                        self.assertEqual(page.evaluate('document.body.scrollWidth'), width)
                        page.click('#submit')
                        self.assertIn('Recorded', page.inner_text('#status'))
                        page.click('#submit')
                        self.assertIn('Replayed', page.inner_text('#status'))
                        page.select_option('#channel', 'import')
                        page.click('#submit')
                        self.assertIn('Conflict', page.inner_text('#status'))
                        page.select_option('#fixture', 'missing')
                        page.click('#submit')
                        self.assertIn('blocked', page.inner_text('#status'))
                        page.click('#reset')
                        self.assertIn('Choose', page.inner_text('#status'))
                        self.assertEqual(faults, [])
                        self.assertEqual(external, [])
                        page.close()


if __name__ == '__main__':
    unittest.main()
