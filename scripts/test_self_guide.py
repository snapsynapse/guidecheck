#!/usr/bin/env python3
"""GuideCheck's own guide must pass the gate GuideCheck applies to everyone.

The guide is checked with no flags, so it cannot fall behind the default gate
again. Its commands read numbered lines of profile files, so the lines are held
to the sections the guide says they are. The published examples of its report
are held to the report the verifier prints.
"""

from __future__ import annotations

import html
import json
from pathlib import Path
import re
import subprocess
import sys
import unittest

from guidecheck_constants import LATEST_RELEASED_PROFILE_VERSION

ROOT = Path(__file__).resolve().parents[1]
GUIDE = ROOT / "assistant-guide.txt"
TEXT = GUIDE.read_text(encoding="ascii")
ACTIONS = {
    re.search(r"^id: (\S+)$", block, re.M).group(1): block
    for block in re.findall(r"^\[action\]\n(.*?)^\[/action\]$", TEXT, re.M | re.S)
}


def read_range(action: str) -> tuple[list[str], list[str]]:
    """Return the lines a `sed -n A,Bp FILE` action prints, and those after it."""
    first, last, name = re.search(
        r"^command: sed -n (\d+),(\d+)p (\S+)$", ACTIONS[action], re.M).groups()
    lines = (ROOT / name).read_text(encoding="utf-8").splitlines()
    return lines[int(first) - 1:int(last)], lines[int(last):]


class SelfGuideTests(unittest.TestCase):
    def test_passes_the_default_gate_with_no_flags(self):
        result = subprocess.run(
            [sys.executable, "scripts/guidecheck_verify.py", "assistant-guide.txt"],
            cwd=ROOT, capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stdout)
        report = json.loads(result.stdout)
        self.assertEqual(report["guide"]["achieved_level"], 3)
        self.assertEqual(report["profile_selection"]["evaluated_policy"],
                         LATEST_RELEASED_PROFILE_VERSION)
        self.assertEqual(report["summary"]["blocking_findings"], 0)
        self.assertEqual(report["summary"]["warnings"], 0)
        for page in ("docs/verifier-examples.html", "docs/verify/index.html"):
            with self.subTest(page=page):
                published = html.unescape((ROOT / page).read_text(encoding="utf-8"))
                self.assertIn(report["compact_report"], published)

    def test_claims_no_level_4(self):
        self.assertNotRegex(TEXT, r"(?m)^manifest-url:")

    def test_section_reads_cover_exactly_the_named_sections(self):
        expected = {
            "read-guide-format": (6, 11),
            "read-action-rules": (12, 17),
            "read-verifier-profile": (13, 21),
        }
        for action, (first, last) in expected.items():
            with self.subTest(action=action):
                self.assertIn(f"Sections {first} to {last}:", ACTIONS[action])
                lines, after = read_range(action)
                numbers = [int(m.group(1)) for line in lines
                           if (m := re.match(r"## (\d+)\. ", line))]
                self.assertEqual(numbers, list(range(first, last + 1)))
                self.assertRegex(lines[0], rf"^## {first}\. ")
                following = next(line for line in after if line.strip())
                self.assertRegex(following, r"^#{2,3} ")

    def test_example_read_covers_the_whole_example(self):
        lines, after = read_range("read-level3-example")
        self.assertTrue(lines[-1].strip())
        self.assertEqual(after, [])

    def test_every_action_is_one_of_the_reads_above(self):
        self.assertEqual(set(ACTIONS), {"read-guide-format", "read-action-rules",
                                        "read-verifier-profile", "read-level3-example"})


if __name__ == "__main__":
    unittest.main()
