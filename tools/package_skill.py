"""Create a reproducible, standalone zip from reviewed Git objects only."""
import argparse
from hashlib import sha256
from pathlib import Path
import subprocess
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
    return subprocess.check_output(["git", *args], cwd=ROOT)


def build(dest, ref="HEAD"):
    commit = git("rev-parse", "--verify", "--end-of-options", ref + "^{commit}").decode().strip()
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
    path = dest / FILENAME
    with zipfile.ZipFile(path, "x") as archive:
        for name, oid in sorted(items.items()):
            info = zipfile.ZipInfo(f"{NAME}/{name}", (2026, 1, 1, 0, 0, 0))
            info.create_system = 3
            info.external_attr = 0o100644 << 16
            archive.writestr(info, git("cat-file", "blob", oid), zipfile.ZIP_STORED)
    checksum = sha256(path.read_bytes()).hexdigest()
    with (dest / "SHA256SUMS").open("x", encoding="ascii", newline="\n") as stream:
        stream.write(f"{checksum}  {FILENAME}\n")
    return path, checksum


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("destination", type=Path, help="existing empty output directory")
    parser.add_argument("--ref", default="HEAD")
    args = parser.parse_args()
    print(*build(args.destination, args.ref))
