"""Compare a quiescent Linux project copy to the public RC1 without running it."""
from contextlib import contextmanager
from hashlib import sha256
from io import BytesIO
from itertools import islice
import os
from pathlib import Path
import stat
import sys
from zipfile import ZipFile


COMMIT = "b429eb420a23fa15e0b8fd806b7a360ae2c1df6d"
ARCHIVE = "87098f4d6cb8fef6980667a652faf23d81cb45173d82c7ac858c2ddf6de91fcc"
ARCHIVE_BYTES = 31_057
PREFIX = f"outcome-os-{COMMIT}/skills/historical-data-preparation/"


def require(condition):
    if not condition:
        raise ValueError("unconfirmed")


@contextmanager
def directory(path, *, listing=True):
    """Open each component separately, including the supplied ancestors."""
    path = Path(path)
    require(".." not in path.parts and path.anchor in ("", "/"))
    # No listing privilege is needed for ancestors or a named ZIP's parent.
    flags = os.O_DIRECTORY | os.O_NOFOLLOW
    fd = os.open(path.anchor or ".", flags | os.O_PATH)
    try:
        parts = path.parts[1:] if path.anchor else path.parts
        for part in parts:
            child = os.open(part, flags | os.O_PATH, dir_fd=fd)
            os.close(fd)
            fd = child
        if listing:
            child = os.open(".", flags | os.O_RDONLY, dir_fd=fd)
            os.close(fd)
            fd = child
        yield fd
    finally:
        os.close(fd)


def read_file(parent, name, size):
    info = os.stat(name, dir_fd=parent, follow_symlinks=False)
    require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1 and info.st_size == size)
    fd = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=parent)
    with os.fdopen(fd, "rb") as stream:
        require(os.path.samestat(info, os.fstat(fd)))
        data = stream.read(size + 1)
        require(len(data) == size and info.st_ctime_ns == os.fstat(fd).st_ctime_ns)
        return data


def archive_path(raw):
    # Path() would turn "component.zip/." into the existing file.
    require(os.path.basename(raw) not in ("", ".", ".."))
    return Path(raw)


def reference(archive):
    with directory(archive.parent, listing=False) as fd:
        data = read_file(fd, archive.name, ARCHIVE_BYTES)
    require(sha256(data).hexdigest() == ARCHIVE)
    # Read only the authenticated buffer. No extraction or imports from the target.
    with ZipFile(BytesIO(data)) as bundle:
        files = {p.filename.removeprefix(PREFIX): bundle.read(p)
                 for p in bundle.infolist() if not p.is_dir() and p.filename.startswith(PREFIX)}
    require(len(files) == 17)
    return files


def compare(root, files):
    children = {}
    for name in files:
        path = Path(name)
        for parent in path.parents:
            children.setdefault(parent, set()).add(path.relative_to(parent).parts[0])
    for folder, expected in children.items():
        with directory(root / folder) as fd:
            with os.scandir(fd) as entries:
                names = {item.name for item in islice(entries, len(expected) + 1)}
            require(names == expected)
            for name in sorted(expected):
                relative = (folder / name).as_posix()
                if relative in files:
                    data = files[relative]
                    require(read_file(fd, name, len(data)) == data)


def main(args):
    try:
        require(sys.platform == "linux" and sys.version_info >= (3, 11))
        require(len(args) == 2 and all(arg.strip() for arg in args))
        compare(Path(args[1]), reference(archive_path(args[0])))
    except (OSError, ValueError):
        print("Unconfirmed. Check the pinned ZIP and a fresh, complete installation.", file=sys.stderr)
        return 2
    print(f"Matched 17 installed files to {COMMIT}. File contents only.")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
