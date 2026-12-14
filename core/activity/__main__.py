"""Build a static, sorted activity feed. No writes to the source service."""

import argparse
from http.client import HTTPException
import json
import os
import sys
import tempfile
from pathlib import Path

from . import MAX_BYTES, decode, merge, require
from .github import collect


def load(path):
    with path.open("rb") as stream:
        return decode(stream.read(MAX_BYTES + 1))


def update(output, *, agents=None, github=False, check=False, fetch_events=collect):
    # One trusted publisher at a time. Publish by atomic same-directory rename.
    require(not output.is_symlink())
    previous = load(output) if output.exists() else []
    require(previous == merge(previous, [], []))
    if check:
        require(output.is_file() and not agents)
        if github:
            fresh = {event["id"]: event for event in fetch_events()}
            require(all(fresh.get(e["id"]) == e for e in previous if e["source"] == "verified"))
        return len(previous)
    require(agents or github)
    external = load(agents) if agents else []
    merge([], external, [])
    verified = fetch_events() if github else []
    feed = merge(previous, external, verified)
    payload = (json.dumps(feed, ensure_ascii=False, indent=2) + "\n").encode()
    require(len(payload) <= MAX_BYTES)
    output.parent.mkdir(exist_ok=True, parents=True)
    with tempfile.NamedTemporaryFile(dir=output.parent, delete=False) as stream:
        tmp = Path(stream.name)
        try:
            stream.write(payload)
            stream.flush()
            os.fsync(stream.fileno())
            stream.close()
            tmp.replace(output)
        finally:
            tmp.unlink(missing_ok=True)
    return len(feed)


def main(args=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--agents", type=Path, help="reviewed JSON array of non-verified events")
    parser.add_argument("--github", action="store_true", help="collect public metadata by GET")
    parser.add_argument("--check", action="store_true", help="validate existing feed, corroborate verified rows if used with --github")
    parser.add_argument("--output", type=Path, default=Path("website/live/events.json"))
    options = parser.parse_args(args)
    try:
        count = update(**vars(options))
    except (HTTPException, OSError, ValueError, TypeError, KeyError, AttributeError, RecursionError, OverflowError):
        print("Activity update refused. Inspect source availability and inputs privately.",
              file=sys.stderr)
        return 1
    print(f"{count} activity events {'checked' if options.check else 'prepared'}.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
