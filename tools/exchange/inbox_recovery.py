#!/usr/bin/env python3
"""Stage and verify a pre-activation inbox upgrade. Offline, no acknowledgement."""
import argparse
from contextlib import ExitStack, contextmanager
import fcntl
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import re
import stat
import sys

# Use the reviewed sibling's exact state and receipt validators even under -I.
_spec = importlib.util.spec_from_file_location("inbox", Path(__file__).with_name("queue.py"))
inbox = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(inbox)
require = inbox.require


def sha(data):
    return hashlib.sha256(data).hexdigest()


def private(info):
    require(info.st_uid == os.getuid() and not info.st_mode & 0o077)


@contextmanager
def directory(path, *, lock):
    """Use the same directory lock as both readers. Reject symlink components."""
    require(path.anchor == "/" and path.name not in ("", "..") and ".." not in path.parts)
    flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
    fd = os.open(path.anchor, flags)
    try:
        for part in path.parent.parts[1:]:
            child = os.open(part, flags, dir_fd=fd)
            os.close(fd)
            fd = child
        private(os.fstat(fd))
        if lock:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield fd
    finally:
        os.close(fd)


def read(fd, path):
    info = os.stat(path.name, dir_fd=fd, follow_symlinks=False)
    require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1)
    private(info)
    flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK
    with os.fdopen(os.open(path.name, flags, dir_fd=fd), "rb") as stream:
        require(os.path.samestat(info, os.fstat(stream.fileno())))
        # A pair of snapshots from the bounded GitHub feeds fits comfortably.
        data = stream.read(4_194_305)
        require(len(data) <= 4_194_304)
        return data


def create(fd, path, data, mode=0o600):
    """Publish the complete file exclusively, retaining failed staging artifacts."""
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW
    temp = ".rehearsal-" + os.urandom(16).hex()
    with os.fdopen(os.open(temp, flags, mode, dir_fd=fd), "wb") as stream:
        require(stream.write(data) == len(data))
        stream.flush()
        os.fsync(stream.fileno())
    os.link(temp, path.name, src_dir_fd=fd, dst_dir_fd=fd, follow_symlinks=False)
    os.unlink(temp, dir_fd=fd)
    os.fsync(fd)
    require(read(fd, path) == data)


def validate(raw, args, version):
    state = json.loads(raw.decode("utf-8"), object_pairs_hook=inbox.unique)
    inbox.check_state(state, args.repo)
    require(state["version"] == version and state["repo_id"] == args.repo_id)
    return state


def snapshot(state):
    return state["pending"]["snapshot"] if "pending" in state else state["acked"]


def outstanding(state):
    current, acked = snapshot(state), state["acked"]
    return {"changed": sorted(k for k in current if current[k] != acked.get(k)),
            "removed": sorted(acked.keys() - current.keys())}


def rehearse(args):
    require(re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9-]{0,38}/[A-Za-z0-9_][A-Za-z0-9_.-]{0,99}",
                         args.repo))
    paths = [args.original, args.backup, args.trial]
    if args.operation == "rollback":
        paths.append(args.restore)
    with ExitStack() as stack:
        # A separate lock per path also rejects two files in one reader directory.
        folders = [stack.enter_context(directory(p, lock=True)) for p in paths]
        source, backup, trial = folders[:3]
        raw = read(source, args.original)
        require(sha(raw) == args.source_sha256)
        old = validate(raw, args, 1)
        before = outstanding(old)
        report = {"operation": args.operation, "source_sha256": sha(raw), "v1": before,
                  "review_required": True}
        if args.operation == "stage":
            require(not os.listdir(backup) and not os.listdir(trial))
            create(backup, args.backup, raw, mode=0o400)
            create(trial, args.trial, raw)
            candidate = raw
        else:
            saved = read(backup, args.backup)
            require(saved == raw)
            candidate = read(trial, args.trial)
            new = validate(candidate, args, 2)
            require(new["acked"] == old["acked"] and "pending" in new)
            # A previously pending item can disappear entirely on an idle poll.
            prior, current = snapshot(old), snapshot(new)
            due = before["changed"] + before["removed"]
            report.update(trial_sha256=sha(candidate), v2=outstanding(new),
                          superseded=sorted(k for k in due if prior.get(k) != current.get(k)))
            if args.operation == "rollback":
                require(sha(candidate) == args.trial_sha256 and not os.listdir(folders[3]))
                create(folders[3], args.restore, saved)
                report["restore_sha256"] = sha(saved)
        # Locks follow directory inodes, even if a parent is subsequently renamed.
        # Reopen the named locations and recheck every artifact before reporting.
        for path, held in zip(paths, folders):
            with directory(path, lock=False) as current:
                require(os.path.samestat(os.fstat(held), os.fstat(current)))
                require(read(current, path) == (candidate if held == trial else raw))
        report["backup_sha256"] = sha(raw)
        return report


class Parser(argparse.ArgumentParser):
    def error(self, message):
        self.exit(2, "Check inbox rehearsal arguments. Use --help for usage.\n")


def main(argv=None):
    parser = Parser(description=__doc__, allow_abbrev=False)
    commands = parser.add_subparsers(required=True, dest="operation")
    for name in ("stage", "review", "rollback"):
        cmd = commands.add_parser(name, allow_abbrev=False)
        cmd.add_argument("repo", help="OWNER/REPO")
        cmd.add_argument("--repo-id", type=int, required=True)
        cmd.add_argument("--source-sha256", required=True)
        for path in ("original", "backup", "trial"):
            cmd.add_argument("--" + path, type=Path, required=True)
        if name == "rollback":
            cmd.add_argument("--trial-sha256", required=True)
            cmd.add_argument("--restore", type=Path, required=True)
    argv = sys.argv[1:] if argv is None else argv
    # Do not silently accept a second, conflicting pin or destination.
    flags = [arg.partition("=")[0] for arg in argv if arg.startswith("--")]
    if len(set(flags)) != len(flags):
        parser.error("duplicate option")
    args = parser.parse_args(argv)
    try:
        result = rehearse(args)
        print(json.dumps(result, sort_keys=True))
        if any(any(result[key].values()) for key in ("v1", "v2") if key in result):
            return 10
        return 0
    except (OSError, TypeError, KeyError, ValueError, RecursionError):
        print("Inbox rehearsal failed. Preserve artifacts and check locks, private paths, "
              "identities, digests, state and prior handling.", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
