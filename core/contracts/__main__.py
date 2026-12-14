"""Validate one local file. Log no untrusted field values or filenames."""

import json
import sys
from pathlib import Path

from . import ContractError, validate


def unique_fields(pairs):
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise ContractError("Duplicate JSON key")
    return obj


def reject_constant(_):
    raise ContractError("Non-finite number")


def main(args):
    if len(args) != 2:
        print("Usage: python -m core.contracts KIND FILE", file=sys.stderr)
        return 2
    kind, path = args
    try:
        with Path(path).open("rb") as source:
            data = source.read(1_048_577)
        if len(data) > 1_048_576:
            raise ContractError("File exceeds 1 MiB")
        payload = json.loads(data.decode("utf-8"), object_pairs_hook=unique_fields,
                             parse_constant=reject_constant)
        validate(kind, payload)
    except (OSError, ValueError, RecursionError, OverflowError):
        print("Invalid or unreadable contract", file=sys.stderr)
        return 1
    print("Valid contract")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
