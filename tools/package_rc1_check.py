"""Build the pinned, offline RC1 checker from a trusted checkout."""
from hashlib import sha256
from io import BytesIO
import os
from pathlib import Path
import sys
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

ROOT = Path(__file__).resolve().parents[1]
SOURCES = ("README.md", "__main__.py", "compare_historical_install.py",
           "read_historical_trial.py", "trace_historical_sample.py", "trial_historical_rc1.py")
EXPECTED = "3e6fdbe48ec1c48bc27aa75355796f0474d961f86e8c2cdc71c9f908f522d060"


def build(directory):
    members = {"LICENSE": (ROOT / "LICENSE").read_bytes()}
    for name in SOURCES:
        members[name] = (ROOT / "tools/rc1_check" / name).read_bytes()
    output = BytesIO()
    with ZipFile(output, "w") as archive:
        for name, content in sorted(members.items()):
            info = ZipInfo(name, (2026, 12, 16, 0, 0, 0))
            info.create_system = 3
            info.external_attr = 0o100600 << 16
            archive.writestr(info, content, compress_type=ZIP_DEFLATED)
    data = output.getvalue()
    if sha256(data).hexdigest() != EXPECTED:
        raise ValueError("Unexpected ZIP. Check the source and compression library before use.")
    path = directory / "rc1-check.zip"
    with path.open("xb") as stream:
        stream.write(data)
    if path.read_bytes() != data:
        raise ValueError("Checker readback failed. Keep the folder for investigation.")
    return path


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit("Usage: python3 -I -S -B tools/package_rc1_check.py NEW_PRIVATE_DIRECTORY")
    os.umask(0o077)
    try:
        build(Path(sys.argv[1]))
    except (OSError, ValueError) as error:
        sys.exit(f"Could not build the checker. {error}")
    print(f"{EXPECTED}  rc1-check.zip")
