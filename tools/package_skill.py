"""Create a reproducible, standalone zip from reviewed Git objects only."""
import argparse
import fcntl
import os
import re
from hashlib import sha1, sha256
from pathlib import Path
import subprocess
import sys
import tempfile
import zipfile

NAME = "historical-data-preparation"
FILENAME = NAME + "-0.1.0.zip"
ROOT = Path(__file__).resolve().parents[1]
FILES = {
    "LICENSE", "SKILL.md", "README.md", "scripts/prepare.py", "tests/test_prepare.py",
    "prompts/agents.md", "prompts/review.md",
    *(f"examples/synthetic/{n}" for n in ("copy.csv", "intake.csv", "update.jsonl")),
    *(f"schemas/{n}.schema.json" for n in ("generic", "uk-customs", "records", "manifest",
                                           "issues", "review", "evaluations")),
}


def git(*args):
    # Stay in this checkout, including when the script was copied under a
    # parent repository. Missing objects must not start a network fetch.
    return subprocess.check_output(
        ["git", "--no-replace-objects", f"--git-dir={ROOT / '.git'}", *args],
        cwd=ROOT, stderr=subprocess.PIPE,
        env={**os.environ, "GIT_ALLOW_PROTOCOL": "", "GIT_NO_LAZY_FETCH": "1"})


def source_commit(ref):
    redirects = ("GIT_DIR", "GIT_COMMON_DIR", "GIT_WORK_TREE", "GIT_IMPLICIT_WORK_TREE",
                 "GIT_OBJECT_DIRECTORY", "GIT_ALTERNATE_OBJECT_DIRECTORIES")
    if any(key in os.environ for key in redirects):
        raise ValueError("Use a clean Git environment")
    dot = ROOT / ".git"
    if dot.is_symlink() or not (dot.is_dir() or dot.is_file()):
        raise ValueError("Builder requires its own checkout")
    if git("rev-parse", "--show-toplevel") != os.fsencode(ROOT) + b"\n":
        raise ValueError("Unexpected working tree")
    algorithm = git("rev-parse", "--show-object-format").strip()
    length = {b"sha1": 40, b"sha256": 64}.get(algorithm)
    if not length:
        raise ValueError("Unsupported Git object format")
    pinned = len(ref) == length and re.fullmatch(r"[A-Fa-f0-9]+", ref)
    if dot.is_file():
        # A linked worktree records its return path. An unregistered
        # separate Git directory has no such binding. Require a full pin.
        meta = Path(os.fsdecode(git("rev-parse", "--absolute-git-dir").removesuffix(b"\n")))
        if (meta / "commondir").exists():
            back = os.fsdecode((meta / "gitdir").read_bytes().removesuffix(b"\n"))
            if (meta / back).resolve(strict=True) != dot:
                raise ValueError("Worktree registration mismatch")
        elif not pinned:
            raise ValueError("Specify the full commit for a separate Git directory")
    if pinned:
        oid = ref.lower()
    elif ref == "HEAD" or ref.startswith(("refs/heads/", "refs/tags/")):
        # Git's ordinary revision parser can choose a different namespace
        # when a tag and branch share a name, even with --verify.
        oid = git("show-ref", "--head", "--verify", "--hash", "--", ref).decode("ascii").strip()
    else:
        raise ValueError("Specify HEAD, a full commit ID or an exact branch or tag ref")
    commit = git("rev-parse", "--verify", "--end-of-options", oid + "^{commit}").decode("ascii").strip()
    if len(commit) != length or not re.fullmatch("[a-f0-9]+", commit) or (pinned and commit != oid):
        raise ValueError("Unexpected source commit")
    return commit


def build(dest, ref="HEAD", *, require_empty=False):
    if not ref.strip() or not os.fspath(dest).strip():
        raise ValueError("Specify a destination and one revision")
    commit = source_commit(ref)
    tree = f"{commit}:skills/{NAME}"
    items = {}
    for line in git("ls-tree", "-rz", tree).split(b"\0"):
        if line:
            metadata, key = line.split(b"\t", 1)
            mode, kind, oid = metadata.split()
            if mode not in (b"100644", b"100755") or kind != b"blob":
                raise ValueError("Unexpected Git object in skill")
            items[key.decode()] = oid
    if items.keys() != FILES:
        raise ValueError("Unexpected file list. Review the package before release.")
    dest = Path(dest)
    directory = os.open(dest, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        fcntl.flock(directory, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if require_empty and os.listdir(directory):
            raise FileExistsError("Use a new, empty directory")
        path = dest / FILENAME
        sums = dest / "SHA256SUMS"
        if os.path.lexists(path) or os.path.lexists(sums):
            raise FileExistsError("Archive or checksum already exists")
        with tempfile.TemporaryDirectory(prefix=".skill-build-", dir=dest) as tmp:
            staged = Path(tmp) / FILENAME
            staged_sums = Path(tmp) / "SHA256SUMS"
            checksum = write_package(staged, staged_sums, items)
            # Hard links install complete files without replacing earlier results.
            # The final ZIP is the commit point. A checksum alone is never a release.
            try:
                os.link(staged_sums, sums)
                os.fsync(directory)
                os.link(staged, path)
            except BaseException:
                if not same_file(staged, path) and same_file(staged_sums, sums):
                    sums.unlink()
                raise
            os.fsync(directory)
        return path, checksum
    finally:
        os.close(directory)


def same_file(source, target):
    try:
        return os.path.samestat(source.stat(), target.lstat())
    except FileNotFoundError:
        return False


def write_package(path, sums, items):
    with zipfile.ZipFile(path, "x") as archive:
        for name, oid in sorted(items.items()):
            info = zipfile.ZipInfo(f"{NAME}/{name}", (2026, 1, 1, 0, 0, 0))
            info.create_system = 3
            info.external_attr = 0o100644 << 16
            archive.writestr(info, git("cat-file", "blob", oid), zipfile.ZIP_STORED)
    # A valid ZIP can still have missing members or different contents.
    with zipfile.ZipFile(path) as archive:
        if archive.namelist() != [f"{NAME}/{key}" for key in sorted(items)]:
            raise ValueError("Archive inventory mismatch")
        for name, oid in items.items():
            data = archive.read(f"{NAME}/{name}")
            # Git includes the object type and length in the blob identifier.
            header = b"blob %d\0" % len(data)
            blob = sha1(usedforsecurity=False) if len(oid) == 40 else sha256()
            blob.update(header)
            blob.update(data)
            if blob.hexdigest().encode("ascii") != oid:
                raise ValueError("Archive content differs from the Git object")
    checksum = sha256(path.read_bytes()).hexdigest()
    with sums.open("x", encoding="ascii", newline="\n") as stream:
        stream.write(f"{checksum}  {FILENAME}\n")
        stream.flush()
        os.fsync(stream.fileno())
    with path.open("rb") as complete:
        os.fsync(complete.fileno())
    if sums.read_bytes() != f"{checksum}  {FILENAME}\n".encode("ascii"):
        raise ValueError("Checksum file mismatch")
    return checksum


if __name__ == "__main__":
    info = sys.argv[1:] in (["--help"], ["-h"])
    parser = argparse.ArgumentParser(description=__doc__, add_help=info, allow_abbrev=False)
    parser.add_argument("destination", help="existing empty output directory")
    parser.add_argument("--ref", action="append", help="full commit ID, refs/heads/NAME, refs/tags/NAME or HEAD (default)")
    args = parser.parse_args()
    refs = args.ref or ["HEAD"]
    if len(refs) != 1 or not refs[0].strip() or not args.destination.strip():
        parser.error("Specify a nonempty destination and at most one revision")
    try:
        print(*build(args.destination, refs[0], require_empty=True))
    except (OSError, ValueError, subprocess.CalledProcessError, zipfile.BadZipFile):
        parser.exit(2, "Build failed. Preserve existing files and check the revision and destination.\n")
