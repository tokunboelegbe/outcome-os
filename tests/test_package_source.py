"""Exercise source selection in disposable local repositories with invented files."""
import hashlib
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from zipfile import ZipFile

from tools import package_skill as package


class PackageSource(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.env = dict(PATH=os.environ["PATH"], HOME=str(self.root),
                        GIT_CONFIG_NOSYSTEM="1", GIT_ALLOW_PROTOCOL="")
        self.repo = self.root / "source with spaces"
        self.init(self.repo)
        self.old = self.revision(self.repo, "previous")
        self.git(self.repo, "tag", "-a", "trial", "-m", "earlier", self.old)
        self.latest = self.revision(self.repo, "current")

    def git(self, repo, *args):
        return subprocess.check_output(
            ["git", "-c", "user.name=Fixture", "-c", "user.email=test@example.com",
             *args], cwd=repo, env=self.env, timeout=10, stderr=subprocess.PIPE
        ).decode().strip()

    def init(self, repo, *extra):
        repo.mkdir()
        self.git(repo, "init", "-q", "-b", "trial", *extra)
        (repo / "tools").mkdir()
        shutil.copyfile(package.__file__, repo / "tools/package_skill.py")

    def revision(self, repo, label):
        for name in package.FILES:
            path = repo / "skills" / package.NAME / name
            path.parent.mkdir(exist_ok=True, parents=True)
            path.write_text(label + "-" + name)
        self.git(repo, "add", ".")
        self.git(repo, "commit", "-qm", label)
        return self.git(repo, "rev-parse", "HEAD")

    def run_build(self, repo, expected=None, ref=None, **environment):
        with tempfile.TemporaryDirectory(dir=self.root) as tmp:
            output = Path(tmp)
            cmd = [sys.executable, "-I", "-S", "-B", repo / "tools/package_skill.py", tmp]
            if ref is not None:
                cmd += ["--ref=" + ref]
            proc = subprocess.run(cmd, cwd=self.root, env={**self.env, **environment},
                                  capture_output=True, timeout=20)
            if expected is None:
                self.assertEqual(proc.returncode, 2)
                self.assertEqual(list(output.iterdir()), [])
                self.assertFalse(proc.stdout)
                return
            self.assertEqual(proc.returncode, 0, proc.stderr)
            path = output / package.FILENAME
            sha = hashlib.sha256(path.read_bytes()).hexdigest()
            self.assertEqual((output / "SHA256SUMS").read_text(), f"{sha}  {path.name}\n")
            with ZipFile(path) as archive:
                self.assertEqual(sorted(archive.namelist()),
                                 sorted(package.NAME + "/" + n for n in package.FILES))
                for name in package.FILES:
                    self.assertEqual(archive.read(package.NAME + "/" + name),
                                     (expected + "-" + name).encode())

    def test_full_revision_and_qualified_names_select_exact_source(self):
        self.git(self.repo, "config", "core.warnAmbiguousRefs", "false")
        for ref, expected in [(None, "current"), ("HEAD", "current"), (self.old, "previous"),
                              (self.latest.upper(), "current"), ("refs/heads/trial", "current"),
                              ("refs/tags/trial", "previous"), ("trial", None),
                              (self.latest[:12], None), ("HEAD~1", None)]:
            with self.subTest(ref=ref):
                self.run_build(self.repo, expected, ref)

    def test_no_fallback_to_an_unrelated_tag(self):
        self.git(self.repo, "update-ref", "refs/tags/refs/heads/missing", self.old)
        self.run_build(self.repo, ref="refs/heads/missing")

    def test_unborn_head_does_not_select_a_tag(self):
        self.git(self.repo, "update-ref", "refs/tags/HEAD", self.old)
        self.git(self.repo, "symbolic-ref", "HEAD", "refs/heads/unborn")
        self.run_build(self.repo)

    def test_redirects_leave_no_files(self):
        other = self.root / "different"
        self.init(other)
        foreign = self.revision(other, "unrelated")
        for env in (dict(GIT_DIR=other / ".git", GIT_WORK_TREE=self.repo),
                    dict(GIT_COMMON_DIR=other / ".git"), dict(GIT_WORK_TREE=other),
                    dict(GIT_ALTERNATE_OBJECT_DIRECTORIES=other / ".git/objects"),
                    dict(GIT_OBJECT_DIRECTORY=other / ".git/objects")):
            with self.subTest(names=list(env)):
                self.run_build(self.repo, ref=foreign if "OBJECT" in str(env) else None, **env)

    def test_nested_copy_cannot_build_from_parent(self):
        inner = self.repo / "inner"
        shutil.copytree(self.repo / "tools", inner / "tools")
        skill = self.repo / "skills" / package.NAME
        shutil.copytree(skill, inner / "snapshot")
        shutil.copytree(inner / "snapshot", skill / "inner")
        self.git(self.repo, "add", "skills")
        self.git(self.repo, "commit", "-qm", "nested fixture")
        self.run_build(inner)

    def test_linked_tree_and_copied_pointer(self):
        linked = self.root / "linked"
        self.git(self.repo, "worktree", "add", "-q", "--detach", str(linked), self.old)
        self.run_build(linked, "previous")
        copied = self.root / "copy"
        shutil.copytree(linked, copied)
        self.run_build(copied)

    def test_unregistered_separate_git_directory_needs_exact_commit(self):
        split = self.root / "split"
        self.init(split, "--separate-git-dir", str(self.root / "metadata"))
        pin = self.revision(split, "split")
        self.run_build(split, "split", pin)
        self.run_build(split)
