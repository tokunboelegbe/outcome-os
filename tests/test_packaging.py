"""Failures in the local release builder must not publish an incomplete archive."""
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from zipfile import ZipFile

from tools import package_skill as package


class Packaging(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.dest = self.root / "release"
        self.dest.mkdir()
        self.archive = self.dest / package.FILENAME
        self.sums = self.dest / "SHA256SUMS"

    def verify_pair(self):
        with ZipFile(self.archive) as z:
            self.assertEqual(len(z.infolist()), len(package.FILES))
            self.assertIsNone(z.testzip())
            self.assertEqual(set(z.namelist()), {package.NAME + "/" + n for n in package.FILES})
        digest = sha256(self.archive.read_bytes()).hexdigest()
        self.assertEqual(self.sums.read_bytes(), f"{digest}  {package.FILENAME}\n".encode())

    def test_blob_read_interruption_allows_clean_retry(self):
        original = package.git
        for exc in (OSError, KeyboardInterrupt):
            count = 0

            def interrupted(*args):
                nonlocal count
                if args[0] == "cat-file":
                    count += 1
                    if count == 3:
                        raise exc()
                return original(*args)

            with self.subTest(exc=exc), TemporaryDirectory() as d:
                dest = Path(d)
                with patch.object(package, "git", interrupted), self.assertRaises(exc):
                    package.build(dest)
                self.assertEqual(list(dest.iterdir()), [])
                path, digest = package.build(dest)
                self.assertEqual(sha256(path.read_bytes()).hexdigest(), digest)

    def test_preexisting_pair_members_are_never_replaced(self):
        for name in ("SHA256SUMS", package.FILENAME):
            for link in (False, True):
                with self.subTest(name=name, link=link), TemporaryDirectory() as d:
                    dest = Path(d)
                    item = dest / name
                    if link:
                        item.symlink_to(dest / "absent")
                    else:
                        item.write_bytes(b"preserve")
                    with self.assertRaises(FileExistsError):
                        package.build(dest)
                    self.assertEqual(list(dest.iterdir()), [item])
                    if link:
                        self.assertEqual(item.readlink(), dest / "absent")
                    else:
                        self.assertEqual(item.read_bytes(), b"preserve")

    def test_failed_archive_publish_removes_only_our_checksum(self):
        real_link = os.link

        def interrupt(src, dst, *args, **kwargs):
            if Path(dst) == self.archive:
                self.assertTrue(self.sums.is_file())
                raise OSError("write failed")
            return real_link(src, dst, *args, **kwargs)

        with patch.object(os, "link", interrupt), self.assertRaises(OSError):
            package.build(self.dest)
        self.assertEqual(list(self.dest.iterdir()), [])

    def test_competing_builds_have_one_complete_result(self):
        def attempt(_):
            try:
                package.build(self.dest)
                return "built"
            except (FileExistsError, BlockingIOError):
                return "busy"

        with ThreadPoolExecutor(max_workers=4) as pool:
            results = list(pool.map(attempt, range(4)))
        self.assertEqual(results.count("built"), 1)
        self.verify_pair()

    def test_killed_writer_does_not_leave_a_final_zip(self):
        code = """
from tools import package_skill as package
from pathlib import Path
import os, sys
orig = package.git
count = 0
def interrupt(*args):
    global count
    if args[0] == "cat-file":
        count += 1
        if count == 5:
            os._exit(17)
    return orig(*args)
package.git = interrupt
package.build(Path(sys.argv[1]))
"""
        result = subprocess.run([sys.executable, "-B", "-c", code, self.dest],
                                cwd=package.ROOT, timeout=20, capture_output=True)
        self.assertEqual(result.returncode, 17)
        self.assertFalse(self.archive.exists())
        self.assertFalse(self.sums.exists())

    def test_read_back_exact_git_objects_before_publish(self):
        original = ZipFile.writestr
        for fault in ("omit", "alter", "duplicate"):
            def broken(z, info, data, *args, **kwargs):
                if info.filename.endswith("scripts/prepare.py"):
                    if fault == "omit":
                        return
                    if fault == "alter":
                        data += b"x"
                    if fault == "duplicate":
                        original(z, "extra", data)
                return original(z, info, data, *args, **kwargs)

            with self.subTest(fault=fault), TemporaryDirectory() as d:
                with patch.object(ZipFile, "writestr", broken), self.assertRaises(ValueError):
                    package.build(Path(d))
                self.assertEqual(list(Path(d).iterdir()), [])

    def test_ref_must_be_unambiguous_and_destination_explicit(self):
        for args in (("out", "--ref", "HEAD", "--ref=HEAD"), ("out", "--ref="),
                     ("out", "--re", "HEAD"), ("",), ("out", "--help")):
            with self.subTest(args=args), TemporaryDirectory() as d:
                root = Path(d)
                (root / "out").mkdir()
                result = subprocess.run([sys.executable, "-I", "-S", package.__file__, *args],
                                        cwd=d, capture_output=True, timeout=15)
                self.assertEqual(result.returncode, 2)
                self.assertEqual(list(root.rglob("*")), [root / "out"])

    def test_cli_requires_an_empty_directory(self):
        marker = self.dest / "existing"
        marker.write_bytes(b"keep")
        result = subprocess.run([sys.executable, "-I", "-S", package.__file__, self.dest],
                                capture_output=True, timeout=15)
        self.assertEqual(result.returncode, 2)
        self.assertEqual(list(self.dest.iterdir()), [marker])
        self.assertEqual(marker.read_bytes(), b"keep")

    def test_interruption_as_checksum_link_returns_preserves_prior_state(self):
        real_link = os.link
        for exc in (OSError, KeyboardInterrupt):
            def interrupt(src, dst, *args, **kwargs):
                real_link(src, dst, *args, **kwargs)
                if Path(dst).name == "SHA256SUMS":
                    raise exc()

            with self.subTest(exc=exc), TemporaryDirectory() as d:
                with patch.object(os, "link", interrupt), self.assertRaises(exc):
                    package.build(Path(d))
                self.assertEqual(list(Path(d).iterdir()), [])
