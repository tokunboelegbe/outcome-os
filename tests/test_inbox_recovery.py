"""Synthetic, offline tests for a pre-activation inbox rehearsal."""
import contextlib
import fcntl
import hashlib
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from tools.exchange import inbox_recovery, queue

REPO = "fixture/queue"
BASE = f"https://api.github.com/repos/{REPO}"


def sha(data):
    return hashlib.sha256(data).hexdigest()


class RecoveryTest(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        root = Path(temporary.name).resolve()
        for name in ("original", "backup", "trial", "restore"):
            folder = root / name
            folder.mkdir(mode=0o700)
            setattr(self, name, folder / "inbox.json")
        self.issues = [{"number": 42, "updated_at": "today", "labels": [], "comments": 0}]
        self.set_original({}, {"issue/42": "a" * 64})

    def set_original(self, acked, pending=None):
        state = dict(version=1, repo=REPO, repo_id=71, acked=acked)
        if pending is not None:
            receipt = queue.digest([REPO, 71, pending]) if pending != acked else None
            state["pending"] = dict(receipt=receipt, snapshot=pending)
        self.saved = (json.dumps(state, indent=2) + "\n").encode()
        self.original.write_bytes(self.saved)
        self.original.chmod(0o600)

    def poll(self):
        feed = {
            BASE: {"id": 71, "full_name": REPO, "private": False},
            BASE + "/issues?state=open&sort=created&direction=asc&per_page=100&page=1": self.issues,
            BASE + "/issues/comments?per_page=100&page=1": [],
            BASE + "/releases?per_page=100&page=1": [],
        }
        return queue.update(self.trial, REPO, fetch=feed.__getitem__)

    def args(self, operation, **options):
        flags = {"repo-id": 71, "source-sha256": sha(self.saved), "original": self.original,
                 "backup": self.backup, "trial": self.trial}
        if operation == "rollback":
            flags.update({"restore": self.restore, "trial-sha256": sha(self.trial.read_bytes())})
        flags.update(options)
        return [operation, REPO] + [v for k, value in flags.items() for v in ("--" + k, str(value))]

    def call(self, operation, code=10, **options):
        result, errors = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(result), contextlib.redirect_stderr(errors):
            status = inbox_recovery.main(self.args(operation, **options))
        self.assertEqual(status, code, errors.getvalue())
        self.assertNotIn("LEAK", errors.getvalue() + result.getvalue())
        if code == 1:
            self.assertEqual(result.getvalue(), "")
            return
        self.assertEqual(errors.getvalue(), "")
        for word in ("receipt", "nonce", "a" * 64):
            self.assertNotIn(word, result.getvalue())
        return json.loads(result.getvalue())

    def test_exact_private_copies_and_reviewed_rollback(self):
        self.call("stage")
        for path in (self.backup, self.trial):
            self.assertEqual(path.read_bytes(), self.saved)
            self.assertNotEqual(path.stat().st_ino, self.original.stat().st_ino)
            self.assertEqual(path.stat().st_mode & 0o077, 0)
        self.assertEqual(self.backup.stat().st_mode & 0o777, 0o400)
        self.call("review", code=1)  # No v2 poll yet.
        batch = self.poll()
        self.assertNotEqual(batch["receipt"], json.loads(self.saved)["pending"]["receipt"])
        before = self.trial.read_bytes()
        report = self.call("review")
        self.assertEqual(report["trial_sha256"], sha(before))
        self.assertEqual(report["v2"]["changed"], ["issue/42"])
        self.assertEqual(report["superseded"], ["issue/42"])
        recovery = self.call("rollback", **{"trial-sha256": report["trial_sha256"]})
        self.assertEqual(recovery["restore_sha256"], sha(self.saved))
        self.assertEqual(recovery["backup_sha256"], sha(self.saved))
        for path in (self.original, self.backup, self.restore):
            self.assertEqual(path.read_bytes(), self.saved)
        self.assertEqual(self.trial.read_bytes(), before)
        self.assertEqual(self.poll(), batch)
        self.call("rollback", code=1)  # Never replace a prior recovery.
        self.assertEqual(self.restore.read_bytes(), self.saved)

    def test_vanished_pending_work_survives_idle_trial(self):
        self.call("stage")
        self.issues.clear()
        self.assertIsNone(self.poll()["receipt"])
        report = self.call("review")
        self.assertEqual(report["v1"]["changed"], ["issue/42"])
        self.assertEqual(report["v2"], {"changed": [], "removed": []})
        self.assertEqual(report["superseded"], ["issue/42"])
        self.assertTrue(report["review_required"])
        self.assertEqual(json.loads(self.trial.read_bytes())["acked"], {})

    def test_idle_with_and_without_legacy_pending(self):
        for pending in (None, {}):
            with self.subTest(pending=pending):
                self.set_original({}, pending)
                self.call("stage", code=0)
                self.issues.clear()
                self.assertIsNone(self.poll()["receipt"])
                self.assertEqual(self.call("review", code=0)["superseded"], [])
                self.call("rollback", code=0)
                self.assertEqual(self.restore.read_bytes(), self.saved)
                for path in (self.restore, self.trial, self.backup):
                    path.unlink()

    def test_removal_only_batch(self):
        self.set_original({"pull/7": "b" * 64}, {})
        self.call("stage")
        self.issues.clear()
        self.poll()
        report = self.call("review")
        self.assertEqual(report["v1"], report["v2"])
        self.assertEqual(report["v1"]["removed"], ["pull/7"])
        self.assertEqual(report["superseded"], [])

    def test_reject_wrong_source_digest_identity_version_and_duplicates(self):
        for option in ({"repo-id": 72}, {"source-sha256": "f" * 64}):
            self.call("stage", code=1, **option)
        for raw in (b"LEAK", b'{"repo":"LEAK",' + self.saved[1:],
                    self.saved.replace(b'"version": 1', b'"version": 2'),
                    self.saved.replace(b"a" * 64, b"b" * 64),
                    self.saved.replace(REPO.encode(), b"elsewhere/other")):
            self.original.write_bytes(raw)
            self.call("stage", code=1, **{"source-sha256": sha(raw)})
            self.assertEqual(self.original.read_bytes(), raw)
        self.assertFalse(self.backup.exists())
        self.assertFalse(self.trial.exists())

    def test_reject_aliases_shared_paths_and_existing_destinations(self):
        self.call("stage", code=1, backup=self.original)
        self.call("stage", code=1, trial=self.backup.with_name("other"))
        self.trial.symlink_to(self.original)
        self.call("stage", code=1)
        self.assertTrue(self.trial.is_symlink())
        self.assertFalse(self.backup.exists())
        self.trial.unlink()
        self.trial.write_bytes(b"LEAK")
        self.call("stage", code=1)
        self.assertEqual(self.trial.read_bytes(), b"LEAK")
        self.assertEqual(self.original.read_bytes(), self.saved)

    def test_symlinks_hardlinks_permissions_and_directory_contention(self):
        self.original.chmod(0o644)
        self.call("stage", code=1)
        self.original.chmod(0o600)
        alias = self.original.with_name("alias")
        alias.symlink_to(self.original)
        self.call("stage", code=1, original=alias)
        alias.unlink()
        alias.hardlink_to(self.original)
        self.call("stage", code=1)
        alias.unlink()
        alias.symlink_to(self.original.parent)
        self.call("stage", code=1, original=alias / self.original.name)
        self.trial.parent.chmod(0o755)
        self.call("stage", code=1)
        self.trial.parent.chmod(0o700)
        for folder in (self.original.parent, self.backup.parent, self.trial.parent):
            fd = os.open(folder, os.O_RDONLY | os.O_DIRECTORY)
            try:
                fcntl.flock(fd, fcntl.LOCK_EX)
                self.call("stage", code=1)
            finally:
                os.close(fd)
        self.assertFalse(self.backup.exists())
        self.assertFalse(self.trial.exists())

    def test_valid_but_substituted_backup_and_original_rejected(self):
        self.call("stage")
        self.poll()
        for path in (self.original, self.backup):
            path.chmod(0o600)
            path.write_bytes(self.saved + b" ")
            self.call("review", code=1)
            self.call("rollback", code=1)
            self.assertFalse(self.restore.exists())
            path.write_bytes(self.saved)

    def test_stale_review_and_acknowledgement_drift_rejected(self):
        self.call("stage")
        self.poll()
        accepted = self.call("review")["trial_sha256"]
        self.issues[0]["updated_at"] = "later"
        pending = self.poll()
        self.call("rollback", code=1, **{"trial-sha256": accepted})
        queue.update(self.trial, REPO, pending["receipt"])  # Simulate intervening handling.
        self.poll()
        before = self.trial.read_bytes()
        self.call("review", code=1)
        self.call("rollback", code=1)
        self.assertEqual(self.trial.read_bytes(), before)
        self.assertFalse(self.restore.exists())

    def test_failed_fsync_never_reports_success_or_advances_trial(self):
        with patch.object(os, "fsync", side_effect=OSError("LEAK")):
            self.call("stage", code=1)
        self.assertEqual(self.original.read_bytes(), self.saved)
        self.assertFalse(self.trial.exists())
        self.assertFalse(self.backup.exists())

    def test_corrupt_trial_receipt_or_wrong_repository_rejected(self):
        self.call("stage")
        self.poll()
        good = json.loads(self.trial.read_bytes())
        for state in (dict(good, repo_id=73),
                      dict(good, pending=dict(good["pending"], receipt="f" * 64)),
                      dict(good, pending=dict(good["pending"], nonce=None))):
            self.trial.write_text(json.dumps(state))
            self.call("review", code=1)
            self.call("rollback", code=1)
            self.assertFalse(self.restore.exists())

    def test_existing_restore_and_exclusive_publication(self):
        self.call("stage")
        self.poll()
        self.restore.write_bytes(b"LEAK")
        self.call("rollback", code=1)
        self.assertEqual(self.restore.read_bytes(), b"LEAK")
        self.restore.unlink()
        link = os.link

        def racing_link(*args, **kwargs):
            self.restore.write_bytes(b"LEAK")
            return link(*args, **kwargs)

        with patch.object(os, "link", racing_link):
            self.call("rollback", code=1)
        self.assertEqual(self.restore.read_bytes(), b"LEAK")
        self.assertEqual(self.backup.read_bytes(), self.saved)

    def test_repeated_parameters_and_double_slash_paths(self):
        for tail in (["--source-sha256=" + sha(self.saved)], ["--original", str(self.original)]):
            stderr = io.StringIO()
            with contextlib.redirect_stderr(stderr), self.assertRaises(SystemExit):
                inbox_recovery.main(self.args("stage") + tail)
            self.assertNotIn(str(self.original), stderr.getvalue())
            self.assertNotIn(sha(self.saved), stderr.getvalue())
        self.call("stage", code=1, trial="/" + str(self.trial))
        self.assertFalse(self.backup.exists())

    def test_disappearing_trial_fails_final_readback(self):
        create = inbox_recovery.create

        def drop(fd, path, *args, **kwargs):
            create(fd, path, *args, **kwargs)
            if path == self.trial:
                path.unlink()

        with patch.object(inbox_recovery, "create", drop):
            self.call("stage", code=1)
        self.assertEqual(self.original.read_bytes(), self.saved)

    def test_moved_recovery_directory_fails_final_readback(self):
        self.call("stage")
        self.poll()
        create = inbox_recovery.create

        def move(fd, path, *args, **kwargs):
            create(fd, path, *args, **kwargs)
            path.parent.rename(path.parent.with_name("moved"))
            path.parent.mkdir(mode=0o700)

        with patch.object(inbox_recovery, "create", move):
            self.call("rollback", code=1)
        self.assertFalse(self.restore.exists())
        self.assertEqual(self.original.read_bytes(), self.saved)

    def test_isolated_cli(self):
        result = subprocess.run([sys.executable, "-B", "-I", "-S", inbox_recovery.__file__,
                                 *self.args("stage")], capture_output=True, text=True, timeout=5)
        self.assertEqual(result.returncode, 10, result.stderr)
        self.assertEqual(json.loads(result.stdout)["v1"]["changed"], ["issue/42"])
