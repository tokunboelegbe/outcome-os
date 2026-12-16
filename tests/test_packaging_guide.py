"""Review the rebuild recipe as text. Never run documentation from a pull request."""
from pathlib import Path
import unittest


class PackagingGuide(unittest.TestCase):
    def test_pinned_example_runs_only_the_fresh_test_file(self):
        guide = Path(__file__).resolve().parents[1] / "tools/PACKAGING.md"
        block = guide.read_text(encoding="utf-8").split("```sh\n", 1)[1].split("\n```", 1)[0]
        commands = block.splitlines()
        self.assertEqual([s.strip() for s in commands if s.strip().startswith("cd ")],
                         ['cd -P -- "$build_dir"'])
        ordered = [
            'set -eu', 'unset CDPATH', 'umask 077',
            'revision=3db8e7dd99df629b0280e51c956289077e098de8',
            'python3 -I -S -B tools/package_skill.py "$build_dir" --ref "$revision"',
            'cd -P -- "$build_dir"', 'sha256sum -c SHA256SUMS',
            "echo '1dd7898f9c4669e708b5d7792928606a3117bb70b138dc0dbc06f17dd4ee2ed4  historical-data-preparation-0.1.0.zip' | sha256sum -c -",
            'python3 -I -S -B -m zipfile -e historical-data-preparation-0.1.0.zip .',
            'python3 -I -S -B ./historical-data-preparation/tests/test_prepare.py -v',
        ]
        positions = [commands.index(c) for c in ordered]
        self.assertEqual(positions, sorted(positions))
        self.assertNotIn("unittest discover", block)
