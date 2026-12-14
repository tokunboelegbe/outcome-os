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
                        install = page.inner_text('#public-install')
                        commit = 'b429eb420a23fa15e0b8fd806b7a360ae2c1df6d'
                        digest = '87098f4d6cb8fef6980667a652faf23d81cb45173d82c7ac858c2ddf6de91fcc'
                        archive = 'https://github.com/tokunboelegbe/outcome-os/archive/'
                        self.assertIn('commit=' + commit, install)
                        self.assertIn(digest + '  component.zip', install)
                        self.assertIn(archive + '$commit.zip', install)
                        self.assertEqual(page.locator('#install a').nth(1).get_attribute('href'),
                                         archive + commit + '.zip')
                        steps = ['set -eu', 'curl ', '-o component.zip', 'sha256sum -c -',
                                 'zipfile -e component.zip', 'outcome-os-$commit/skills/historical-data-preparation',
                                 'unittest discover']
                        positions = [install.index(step) for step in steps]
                        self.assertEqual(positions, sorted(positions))
                        self.assertEqual(page.locator('#install a').first.get_attribute('href'),
                                         'https://github.com/tokunboelegbe/outcome-os/releases/tag/'
                                         'historical-data-preparation-v0.1.0-rc.1')
                        page.click('summary')
                        self.assertIn('historical-data-preparation-0.1.0.zip', page.inner_text('details'))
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
