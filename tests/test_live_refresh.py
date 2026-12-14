import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock

from core.activity import Invalid
from core.activity.github import receipt
from core.activity.refresh import Feed


class PublisherTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "public.json"
        self.before = receipt("issue-1-opened", "2026-12-14T05:36:00Z", "collaboration",
                              "Issue #1 opened.", "issues/1", "B02")
        self.after = receipt("issue-2-opened", "2026-12-14T05:36:06Z", "collaboration",
                             "Issue #2 opened.", "issues/2", "C09")
        self.path.write_text(json.dumps([self.before]))
        self.source = Mock(return_value=[self.before, self.after])
        self.feed = Feed(self.path, self.source)

    def test_reader_does_not_trigger_fetch_and_replay_is_stable(self):
        self.feed.snapshot()
        self.source.assert_not_called()
        self.assertEqual(self.feed.refresh(), 2)
        saved = self.feed.snapshot()
        self.assertEqual(self.feed.refresh(), 2)
        self.assertEqual(self.feed.snapshot(), saved)
        self.assertEqual(json.loads(saved), [self.before, self.after])
        self.assertEqual(json.loads(self.path.read_bytes()), [self.before])

    def test_mismatch_unavailable_and_malformed_inputs_preserve_last_snapshot(self):
        saved = self.feed.snapshot()
        self.source.return_value = [dict(self.before, summary="Changed")]
        with self.assertRaises(Invalid):
            self.feed.refresh()
        self.source.side_effect = TimeoutError()
        with self.assertRaises(TimeoutError):
            self.feed.refresh()
        for value in ("[", "[]", json.dumps([self.before, self.after])):
            self.path.write_text(value)
            with self.assertRaises(ValueError):
                self.feed.refresh(online=False)
            self.assertEqual(saved, self.feed.snapshot())

    def test_reviewed_local_append_between_polls(self):
        local = dict(self.after, id="agent-1", source="agent-reported", actor="principal",
                     summary="Synthetic publisher test.", evidence=[])
        self.path.write_text(json.dumps([self.before, local]))
        self.assertEqual(self.feed.refresh(online=False), 2)
        self.source.assert_not_called()
        self.assertEqual(self.feed.refresh(), 3)
        self.assertIn(local, json.loads(self.feed.snapshot()))
