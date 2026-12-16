"""Negative controls for the public target and the proposed capability inventory."""
from hashlib import sha256
import json
from pathlib import Path
import unittest

from core.verification.gate import register
from tools.check_live_page import TARGET, validate

ROOT = Path(__file__).resolve().parents[1]


class Target(unittest.TestCase):
    def test_inventory_and_active_bytes(self):
        items = register(ROOT / "governance/capabilities.json")
        self.assertEqual(set(items), set("""repository historical contracts handoff autonomy
            lovable_intake workspace highlevel stripe bkper customs mcp install_guide live_page
            activity_feed activity_store verification""".split()))
        self.assertEqual(items["live_page"]["target"], TARGET)
        manifest = (ROOT / "evaluations/audit/assets.json").read_bytes()
        self.assertEqual(items["live_page"]["artifact_sha256"], sha256(manifest).hexdigest())

    def test_http_success_is_insufficient(self):
        assets = dict.fromkeys(["view.js", "source.js", "events.json", "view.css"], "example")
        routes = {"/": {"title": "Home", "headings": ["Home"]}}
        valid = dict(final_url=TARGET, status_code=200, title="Building Outcome OS: Live",
                     heading="Building Outcome OS — Live", sessions=[1366, 375], reload=True,
                     assets=assets, routes=routes)
        validate(valid, assets, routes)
        for key, value in [("heading", "404"), ("title", "Page Not Found"),
                           ("final_url", "https://preview.example.org/building-outcome-os"),
                           ("sessions", [1366]), ("reload", False), ("routes", {}),
                           ("assets", dict(assets, **{"view.js": "stale"}))]:
            with self.subTest(key=key), self.assertRaises(ValueError):
                validate(dict(valid, **{key: value}), assets, routes)
