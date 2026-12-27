#!/usr/bin/env python3
"""Regressions for the local CLI's caller notes and the Level 4 contract gate.

The default gate (test_gate.py) states an older profile or an unmet level in the
report itself. The notes tested here go to stderr only and cover what is left:
the caller passed --allow-legacy, accepted a level at which actions are not
checked, or asked for a warning failure the report's last line does not show.
"""

from __future__ import annotations

import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
VERIFY = ROOT / "scripts" / "guidecheck_verify.py"
LEGACY = ROOT / "examples" / "level-3-assistant-guide.txt"
MODERN = ROOT / "fixtures" / "profiles" / "2.0.0" / "local-consistency" / "guide.txt"
UNBOUNDED = ROOT / "fixtures" / "profiles" / "2.0.0" / "corrected-bound-unpinned" / "guide.txt"
NOTE = "guidecheck_verify: note: "


def run(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, str(VERIFY), *args], capture_output=True, text=True)


def notes(result: subprocess.CompletedProcess) -> list[str]:
    return [line[len(NOTE):] for line in result.stderr.splitlines() if line.startswith(NOTE)]


class CallerNoteTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.scratch = tempfile.TemporaryDirectory(prefix="guidecheck-caller-notes-")
        scratch = Path(cls.scratch.name)
        modern = re.sub(r"^manifest-url:.*\n", "", MODERN.read_text(), flags=re.M)
        # A clean Level 3 guide under the current profile.
        cls.modern_level3 = scratch / "modern-level-3.txt"
        cls.modern_level3.write_text(modern)
        # The same guide with its action blocks removed and the invocation
        # heading renamed, so no Level 3 check is triggered.
        lowered = re.sub(r"^\[action\]\n.*?^\[/action\]\n", "", modern, flags=re.M | re.S)
        assert lowered != modern and "[action]" not in lowered
        lowered = lowered.replace("Assistant invocation prompt", "Assistant prompt")
        cls.modern_level2 = scratch / "modern-level-2.txt"
        cls.modern_level2.write_text(lowered)
        # The README's rejected fixture, with only its declared version lowered.
        downgraded = re.sub(r"^manifest-url:.*\n", "", UNBOUNDED.read_text(), flags=re.M)
        cls.downgraded = scratch / "declared-legacy.txt"
        cls.downgraded.write_text(downgraded.replace("profile-version: 2.0.0", "profile-version: 0.7.1"))

    @classmethod
    def tearDownClass(cls):
        cls.scratch.cleanup()

    def report(self, result):
        self.assertNotIn("note:", result.stdout)
        return json.loads(result.stdout)

    def test_preconditions_still_hold(self):
        # If these fail, the fixtures moved and the tests below prove nothing.
        level3 = self.report(run(str(self.modern_level3)))
        self.assertEqual((level3["guide"]["achieved_level"], level3["summary"]["blocking_findings"]), (3, 0))
        level2 = self.report(run(str(self.modern_level2), "--level", "2"))
        self.assertEqual((level2["guide"]["achieved_level"], level2["summary"]["blocking_findings"]), (2, 0))
        self.assertTrue(level2["compact_report"].endswith("Proceed? yes"))

    def test_current_profile_at_level_3_is_silent(self):
        for extra in ((), ("--level", "3"), ("--require-profile-version", "2.0.0", "--level", "3", "--fail-on-warning")):
            with self.subTest(extra):
                result = run(str(self.modern_level3), *extra)
                self.assertEqual(result.returncode, 0)
                self.assertEqual(result.stderr, "")

    def test_author_selected_older_policy_is_named(self):
        for path, policy in ((LEGACY, "0.7.1"), (self.downgraded, "0.7.1")):
            with self.subTest(path.name):
                result = run(str(path), "--level", "3", "--allow-legacy")
                self.assertEqual(result.returncode, 0)
                found = notes(result)
                self.assertEqual(len(found), 1)
                self.assertIn(f"evaluated under the {policy} policy", found[0])
                self.assertIn("checks added by profile 2.0.0 did not run", found[0])
                self.report(result)

    def test_downgraded_guide_is_refused_once_the_caller_requires_the_profile(self):
        result = run(str(self.downgraded), "--level", "3", "--require-profile-version", "2.0.0")
        self.assertEqual(result.returncode, 2)
        self.assertIn("profile-version-requirement-mismatch", result.stderr)
        self.assertEqual(notes(result), [])

    def test_requiring_the_declared_older_policy_is_a_deliberate_choice(self):
        result = run(str(LEGACY), "--level", "3", "--require-profile-version", "0.7.1")
        self.assertEqual(result.returncode, 0)
        self.assertEqual(notes(result), [])

    def test_exit_zero_below_level_3_says_what_was_not_checked(self):
        for accept in (("--level", "2"), ("--allow-legacy",)):
            with self.subTest(accept):
                result = run(str(self.modern_level2), *accept)
                self.assertEqual(result.returncode, 0)
                found = notes(result)
                self.assertEqual(len(found), 1)
                self.assertIn("exit status 0 at achieved Level 2", found[0])
                self.assertIn("checked only at Level 3", found[0])

    def test_unmet_level_explains_the_proceed_line(self):
        result = run(str(self.modern_level2), "--allow-legacy", "--level", "3", "--format", "text")
        self.assertEqual(result.returncode, 1)
        self.assertTrue(result.stdout.rstrip().endswith("Proceed? yes"))  # the report before 3.0.0
        found = notes(result)
        self.assertEqual(len(found), 1)
        self.assertIn("achieved Level 2 is below the requested Level 3", found[0])
        self.assertIn("'Proceed?' line counts blocking findings only", found[0])

    def test_unmet_level_is_stated_in_the_report_by_default(self):
        result = run(str(self.modern_level2), "--format", "text")
        self.assertEqual(result.returncode, 1)
        self.assertTrue(result.stdout.rstrip().endswith("Required: Level 3, profile 2.0.0\nProceed? no"))
        self.assertEqual(notes(result), [])

    def test_blocking_findings_need_no_gate_note(self):
        result = run(str(UNBOUNDED), "--level", "3")
        self.assertEqual(result.returncode, 1)
        self.assertEqual(notes(result), [])

    def test_stdout_is_byte_identical_with_and_without_notes(self):
        noted = run(str(LEGACY), "--format", "text", "--allow-legacy")
        quiet = run(str(LEGACY), "--format", "text", "--allow-legacy", "--require-profile-version", "0.7.1")
        self.assertTrue(notes(noted))
        self.assertEqual(notes(quiet), [])
        self.assertEqual(noted.stdout, quiet.stdout)

    def test_help_does_not_promise_level_4(self):
        text = run("--help").stdout
        self.assertNotIn("through GuideCheck Level 4", text)
        self.assertIn("Levels 1 through 3", text)


class EvaluatorFaultTests(unittest.TestCase):
    def test_malformed_url_field_ends_in_one_line_and_no_report(self):
        with tempfile.TemporaryDirectory(prefix="guidecheck-evaluator-fault-") as scratch:
            guide = Path(scratch) / "guide.txt"
            guide.write_text(re.sub(r"^canonical-url:.*$", "canonical-url: https://[", LEGACY.read_text(), flags=re.M))
            for flags in ((), ("--level", "3"), ("--format", "text")):
                with self.subTest(flags=flags):
                    result = run(str(guide), *flags)
                    self.assertEqual(result.returncode, 1)
                    self.assertEqual(result.stdout, "")
                    self.assertEqual(
                        result.stderr,
                        "guidecheck_verify: evaluation-failed: the guide could not be evaluated\n",
                    )

    def test_a_modern_guide_with_a_malformed_url_gets_a_finding(self):
        with tempfile.TemporaryDirectory(prefix="guidecheck-evaluator-fault-") as scratch:
            guide = Path(scratch) / "guide.txt"
            for value in ("https://[", "https://[bad", "https://exa]mple"):
                with self.subTest(value=value):
                    guide.write_text(re.sub(r"^canonical-url:.*$", "canonical-url: " + value, MODERN.read_text(), flags=re.M))
                    report = json.loads(run(str(guide)).stdout)
                    self.assertIn("metadata.url.invalid", {item["id"] for item in report["findings"]})
                    self.assertLess(report["guide"]["achieved_level"], 3)


class ContractLevelFourGateTests(unittest.TestCase):
    """posix-json-v1: --level 4 is inconclusive only for a Level 3 result."""

    @classmethod
    def setUpClass(cls):
        CallerNoteTests.setUpClass.__func__(cls)

    @classmethod
    def tearDownClass(cls):
        cls.scratch.cleanup()

    def gate(self, path: Path, level: str):
        result = run(str(path), "--contract", "posix-json-v1", "--level", level)
        return result.returncode, json.loads(result.stdout)["gate"]["status"], result.stderr

    def test_level_3_result_is_inconclusive_for_level_4(self):
        self.assertEqual(self.gate(self.modern_level3, "4"), (3, "inconclusive", ""))

    def test_result_below_level_3_is_rejected_for_level_4(self):
        self.assertEqual(self.gate(self.modern_level2, "4"), (2, "rejected", ""))
        self.assertEqual(self.gate(self.modern_level2, "3"), (2, "rejected", ""))

    def test_contract_mode_prints_no_notes(self):
        result = run(str(LEGACY), "--contract", "posix-json-v1", "--allow-legacy")
        self.assertEqual((result.returncode, result.stderr), (0, ""))


if __name__ == "__main__":
    unittest.main()
