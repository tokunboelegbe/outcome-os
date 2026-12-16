"""Catch a green install test on HEAD while the checkout exercises other code."""
from hashlib import sha256
from pathlib import Path
import stat
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from zipfile import ZipFile


ROOT = Path(__file__).resolve().parents[1]
SKILL = "skills/historical-data-preparation"
BUILDER = "tools/package_skill.py"


def require(condition, reason):
    if not condition:
        raise AssertionError(reason)


def git(root, *args):
    return subprocess.check_output(
        ["git", "--no-replace-objects", *args], cwd=root, timeout=20)


def inputs_at(root, head):
    """Require the builder, the index and the tested files to match one commit."""
    try:
        return read_inputs(root, head)
    except OSError:
        raise AssertionError("Package inputs unavailable") from None


def read_inputs(root, head):
    paths = (SKILL, BUILDER)
    require(not git(root, "diff", "--cached", "--no-ext-diff", "--name-only",
                    head, "--", *paths), "Staged package inputs differ from HEAD")
    require(not git(root, "ls-files", "--others", "--exclude-standard", "-z", "--", *paths),
            "Untracked package inputs")
    entries = git(root, "ls-tree", "-rz", head, "--", *paths)
    expected = {}
    for entry in filter(None, entries.split(b"\0")):
        meta, raw = entry.split(b"\t", 1)
        mode, kind, oid = meta.split()
        require(mode in (b"100644", b"100755") and kind == b"blob", "Unexpected Git entry")
        name = raw.decode("utf-8")
        path = root
        for component in Path(name).parts[:-1]:
            path /= component
            require(stat.S_ISDIR(path.lstat().st_mode), "Unexpected package directory")
        path /= Path(name).name
        data = git(root, "cat-file", "blob", oid.decode("ascii"))
        require(stat.S_ISREG(path.lstat().st_mode) and path.read_bytes() == data,
                "Tested package inputs differ from HEAD")
        expected[name] = data
    require(BUILDER in expected and len(expected) > 1, "Missing package inputs")
    del expected[BUILDER]
    return {key.removeprefix("skills/"): data for key, data in expected.items()}


def compare(path, expected):
    with ZipFile(path) as package:
        require(sorted(package.namelist()) == sorted(expected), "ZIP inventory mismatch")
        for name, data in expected.items():
            require(package.read(name) == data, "ZIP content mismatch")


class ArchiveIdentity(unittest.TestCase):
    def test_default_build_matches_tested_files(self):
        head = git(ROOT, "rev-parse", "--verify", "HEAD").decode("ascii").strip()
        expected = inputs_at(ROOT, head)
        with TemporaryDirectory() as tmp:
            # Exercise the default revision used by the installation test.
            subprocess.run([sys.executable, "-I", "-S", "-B", BUILDER, tmp],
                           check=True, cwd=ROOT, capture_output=True, timeout=40)
            archive, = Path(tmp).glob("*.zip")
            compare(archive, expected)
            digest = sha256(archive.read_bytes()).hexdigest()
            require((Path(tmp) / "SHA256SUMS").read_bytes() ==
                    f"{digest}  {archive.name}\n".encode("ascii"), "Checksum disagreement")
        require(git(ROOT, "rev-parse", "HEAD").decode().strip() == head, "Checkout moved")
        inputs_at(ROOT, head)

    def test_missing_extra_and_changed_members_fail(self):
        expected = {"one": b"one", "two": b"two"}
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "fixture.zip"
            for files in ({"one": b"one"}, dict(expected, extra=b"other"),
                          dict(expected, two=b"new"), expected):
                with ZipFile(path, "w") as z:
                    for name, data in files.items():
                        z.writestr(name, data)
                if files == expected:
                    compare(path, expected)
                else:
                    with self.assertRaises(AssertionError):
                        compare(path, expected)

    def test_unstaged_and_staged_disagreement_fail(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            git(root, "init", "--quiet", "--template=")
            (root / "tools").mkdir()
            (root / BUILDER).write_bytes(b"# fixture\n")
            (root / SKILL).mkdir(parents=True)
            source = root / SKILL / "README.md"
            source.write_bytes(b"original\n")
            git(root, "add", "--force", "--", BUILDER, SKILL)
            git(root, "-c", "user.name=Test", "-c", "user.email=test@example.org",
                "-c", "commit.gpgSign=false", "-c", "core.hooksPath=/dev/null",
                "commit", "--quiet", "-m", "Local fixture")
            inputs_at(root, "HEAD")
            saved = root / "saved"
            source.rename(saved)
            with self.assertRaisesRegex(AssertionError, "^Package inputs unavailable$"):
                inputs_at(root, "HEAD")
            saved.rename(source)
            source.write_bytes(b"new\n")
            with self.assertRaisesRegex(AssertionError, "Tested package"):
                inputs_at(root, "HEAD")
            git(root, "add", "--", SKILL)
            source.write_bytes(b"original\n")
            with self.assertRaisesRegex(AssertionError, "Staged package"):
                inputs_at(root, "HEAD")
