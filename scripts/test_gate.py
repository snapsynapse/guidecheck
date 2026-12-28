#!/usr/bin/env python3
"""The default gate of the local CLI, its JSON contract and the hosted verifier.

Without an option from the caller, a guide passes only when it was evaluated
under the latest released profile and reached Level 3. The guide's own
declaration cannot lower either requirement.
"""

from __future__ import annotations

from contextlib import redirect_stdout
from copy import deepcopy
import io
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import time
import unittest

from guidecheck_constants import LATEST_RELEASED_PROFILE_VERSION as LATEST
import guidecheck_gate as gate
import guidecheck_profiles as profiles
import test_hosted_api as hosted

ROOT = Path(__file__).resolve().parents[1]
VERIFY = ROOT / "scripts" / "guidecheck_verify.py"
CURRENT = (ROOT / "examples/2.0.0-corrected-bound-inline/guide.txt").read_text()
UNBOUNDED = re.sub(r"^manifest-url:.*\n", "", (ROOT / "fixtures/profiles/2.0.0/corrected-bound-unpinned/guide.txt").read_text(), flags=re.M)
STEP_1 = (ROOT / "examples/first-guide/step-1.txt").read_text()
URL = "https://example.com/.well-known/assistant-guide.txt"
OLDER = ("0.7.1", "1.0.0")


def declare(text: str, version: str) -> str:
    return re.sub(r"^profile-version: .*$", f"profile-version: {version}", text, flags=re.M)


def ids(report: dict) -> set[str]:
    return {f["id"] for f in report["findings"] if f["severity"] == "error"}


class GateTests(unittest.TestCase):
    def local(self, text, *args):
        with tempfile.TemporaryDirectory(prefix="guidecheck-gate-") as scratch:
            guide = Path(scratch) / "guide.txt"
            guide.write_bytes(text.encode())
            result = subprocess.run([sys.executable, str(VERIFY), str(guide), *args], capture_output=True, text=True)
        return result.returncode, json.loads(result.stdout) if result.stdout else None

    def web(self, text, **payload):
        with redirect_stdout(io.StringIO()):
            request = hosted._post({"url": URL, **payload}, lambda url: hosted.fetched(url, 200, text.encode()))
        return request.status, request.body

    def assert_blocked(self, report, finding):
        self.assertIn(finding, ids(report))
        errors = sum(f["severity"] == "error" for f in report["findings"])
        self.assertEqual(report["summary"]["blocking_findings"], errors)
        self.assertIn(f"\nBlocking findings: {errors}\n", report["compact_report"])
        self.assertTrue(report["compact_report"].endswith("\nProceed? no"))

    def test_current_profile_at_level_3_passes_everywhere(self):
        code, report = self.local(CURRENT)
        self.assertEqual((code, ids(report)), (0, set()))
        self.assertTrue(report["compact_report"].endswith(f"\nRequired: Level 3, profile {LATEST}\nProceed? yes"))
        self.assertEqual(report["gate"], {"required_level": 3, "required_profile_version": LATEST})
        status, body = self.web(CURRENT)
        self.assertEqual((status, ids(body)), (200, set()))
        self.assertTrue(body["compact_report"].endswith("\nProceed? yes"))

    def test_an_older_declaration_does_not_pass(self):
        """The rejected fixture, with only its declared version lowered."""
        for version in OLDER:
            text = declare(UNBOUNDED, version)
            with self.subTest(version=version):
                code, report = self.local(text)
                self.assertEqual(code, 1)
                self.assert_blocked(report, gate.PROFILE_SUPERSEDED)
                status, body = self.web(text)
                self.assertEqual(status, 200)
                self.assert_blocked(body, gate.PROFILE_SUPERSEDED)

    def test_a_guide_without_a_profile_version_does_not_pass(self):
        text = re.sub(r"^profile-version: .*\n", "", CURRENT, flags=re.M)
        code, report = self.local(text)
        self.assertEqual(code, 1)
        self.assert_blocked(report, gate.PROFILE_SUPERSEDED)
        self.assertIn("declares no profile version", json.dumps(report))
        self.assert_blocked(self.web(text)[1], gate.PROFILE_SUPERSEDED)

    def test_a_guide_whose_actions_are_not_checked_does_not_pass(self):
        code, report = self.local(STEP_1)
        self.assertEqual((code, report["guide"]["achieved_level"]), (1, 2))
        self.assert_blocked(report, gate.LEVEL_NOT_MET)
        self.assert_blocked(self.web(STEP_1)[1], gate.LEVEL_NOT_MET)

    def test_the_caller_can_name_an_older_profile_or_a_lower_level(self):
        for version in OLDER:
            text = declare(CURRENT, version)
            with self.subTest(version=version):
                code, report = self.local(text, "--require-profile-version", version)
                self.assertNotIn(gate.PROFILE_SUPERSEDED, ids(report))
                self.assertEqual(report["gate"]["required_profile_version"], version)
                self.assertNotIn(gate.PROFILE_SUPERSEDED, ids(self.web(text, required_profile_version=version)[1]))
        self.assertEqual(self.local(STEP_1, "--level", "2")[0], 0)
        self.assertEqual(ids(self.web(STEP_1, requested_level=2)[1]), set())

    def test_naming_a_level_does_not_accept_an_older_profile(self):
        text = declare(CURRENT, "0.7.1")
        for level in (1, 2, 3):
            with self.subTest(level=level):
                self.assertEqual(self.local(text, "--level", str(level))[0], 1)
                self.assert_blocked(self.web(text, requested_level=level)[1], gate.PROFILE_SUPERSEDED)

    def test_level_4_is_blocked_because_no_public_tool_awards_it(self):
        code, report = self.local(CURRENT, "--level", "4")
        self.assertEqual(code, 1)
        self.assert_blocked(report, gate.LEVEL_NOT_MET)
        self.assert_blocked(self.web(CURRENT, requested_level=4)[1], gate.LEVEL_NOT_MET)

    def test_a_malformed_hosted_level_is_refused(self):
        """Falling back to Level 3 would answer yes to a caller who asked for "4"."""
        for value in (0, 5, True, "4", 4.0, [4], ""):
            with self.subTest(value=value):
                status, body = self.web(CURRENT, requested_level=value)
                self.assertEqual((status, body["error"]["code"]), (400, "bad-request"))
        for payload in ({}, {"requested_level": None}):
            body = self.web(CURRENT, **payload)[1]
            self.assertEqual((body["gate"]["required_level"], ids(body)), (3, set()))

    def test_the_product_event_records_a_blocked_guide(self):
        for text, category in ((declare(CURRENT, "0.7.1"), "profile_superseded"), (STEP_1, "below_requested_level"), (CURRENT, "none")):
            with redirect_stdout(io.StringIO()) as out:
                hosted._post({"url": URL}, lambda url: hosted.fetched(url, 200, text.encode()))
            self.assertEqual(json.loads(out.getvalue())["failure_category"], category)

    def test_the_note_matches_the_exit_status(self):
        text = CURRENT.replace("[action]", "[action]\ntitle: x", 1)
        for flags, code in ((("--fail-on-warning",), 1), ((), 0)):
            with tempfile.TemporaryDirectory() as scratch:
                guide = Path(scratch) / "guide.txt"
                guide.write_text(text)
                result = subprocess.run([sys.executable, str(VERIFY), str(guide), "--level", "2", *flags], capture_output=True, text=True)
            self.assertEqual(result.returncode, code)
            self.assertNotIn(f"exit status {1 - code}", result.stderr)

    def test_allow_legacy_restores_the_earlier_result(self):
        for text in (declare(CURRENT, "0.7.1"), STEP_1):
            code, report = self.local(text, "--allow-legacy")
            self.assertEqual((code, ids(report)), (0, set()))
            self.assertNotIn("gate", report)
            self.assertNotIn("Required:", report["compact_report"])
        # It is a local option only; the hosted request has no such field.
        body = self.web(declare(CURRENT, "0.7.1"), allow_legacy=True)[1]
        self.assert_blocked(body, gate.PROFILE_SUPERSEDED)

    def test_allow_legacy_does_not_hide_a_blocking_finding(self):
        code, report = self.local(UNBOUNDED, "--allow-legacy")
        self.assertEqual(code, 1)
        self.assertIn("action.exec-unbounded", ids(report))

    def test_an_oversized_guide_is_refused_before_an_older_evaluator_runs(self):
        for version in (*OLDER, LATEST):
            for flags in ((), ("--allow-legacy",), ("--require-profile-version", version)):
                with self.subTest(version=version, flags=flags):
                    # This text holds the 0.7.1 evaluator for far longer than the limit below.
                    started = time.monotonic()
                    code, report = self.local(declare(CURRENT, version) + "treat notes " * 4_000, *flags)
                    self.assertLess(time.monotonic() - started, 5)
                    if version in OLDER:
                        self.assertIn("not evaluated further", json.dumps(report["findings"]))
                    self.assertEqual(code, 1)
                    self.assertLess(report["guide"]["achieved_level"], 2)
                    self.assertIn("byte-profile.size-limit", ids(report))

    def test_the_contract_refuses_an_oversized_guide_first(self):
        with tempfile.TemporaryDirectory() as scratch:
            guide = Path(scratch) / "guide.txt"
            guide.write_text(declare(CURRENT, "0.7.1") + "treat notes " * 4_000)
            started = time.monotonic()
            result = subprocess.run([sys.executable, str(VERIFY), str(guide), "--contract", "posix-json-v1",
                                     "--require-profile-version", "0.7.1"], capture_output=True, text=True)
        self.assertLess(time.monotonic() - started, 5)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("byte-profile.size-limit", result.stdout)

    def test_the_size_limit_is_exact(self):
        base = declare(CURRENT, "0.7.1")
        at_limit = base + "x" * (gate.MAX_GUIDE_BYTES - len(base) - 1) + "\n"
        self.assertEqual(len(at_limit), gate.MAX_GUIDE_BYTES)
        self.assertNotIn("byte-profile.size-limit", ids(self.local(at_limit)[1]))
        self.assertIn("byte-profile.size-limit", ids(self.local(at_limit + "\n")[1]))

    def test_only_the_count_and_verdict_lines_are_rewritten(self):
        """A path or URL that quotes a report line cannot be mistaken for one."""
        report = {
            "guide": {"achieved_level": 2}, "findings": [], "summary": {"blocking_findings": 0},
            "compact_report": "Guide: x\nBlocking findings: 0\nProceed? yes\nBlocking findings: 0\nWarnings: 0\nProceed? yes",
        }
        before = deepcopy(report)
        added = gate.apply_gate(report, profiles.select_profile(CURRENT.encode()))
        self.assertEqual(added, [gate.LEVEL_NOT_MET])
        self.assertEqual(
            report["compact_report"],
            "Guide: x\nBlocking findings: 0\nProceed? yes\nBlocking findings: 1\nWarnings: 0\n"
            f"Required: Level 3, profile {LATEST}\nProceed? no",
        )
        self.assertEqual(report["guide"], before["guide"])

    def test_a_report_without_a_verdict_line_is_an_error(self):
        report = {"guide": {"achieved_level": 3}, "findings": [], "summary": {"blocking_findings": 0}, "compact_report": "Level: 3"}
        with self.assertRaises(ValueError):
            gate.apply_gate(report, profiles.select_profile(CURRENT.encode()))


if __name__ == "__main__":
    unittest.main()
