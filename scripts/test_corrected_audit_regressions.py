#!/usr/bin/env python3
"""Profile 2.0.0 regressions for SEC-005, SEC-006 and SEC-013.

Each audit reproduction started from a 2.0.0 fixture and reached a level its
own profile text forbids. These tests rebuild the shape of each case from
the fixtures and hold the 2.0.0 evaluator to the profile:

- SEC-005: an action that declares code-executing behind a command head no
  classification table recognizes (a wrapper) is unresolved
  (verifier-conformance 2.0.0: "Unknown options and wrappers are
  unresolved"); recognized query forms are unchanged.
- SEC-006: a normal action may redirect only to a path inside its declared
  cwd (guide profile 2.0.0, command field restrictions).
- SEC-013: guide-path, guide-version and immutable-release-url carry
  meaningful values (manifest schema 2.0.0), or the manifest is invalid.

Legacy and 1.0.0 behavior is frozen and is not changed here. No network,
no execution of any command.
"""

from __future__ import annotations

from datetime import datetime, timezone
import hashlib
from pathlib import Path
import unittest

import guidecheck_corrected as corrected
import guidecheck_verify as verifier

ROOT = Path(__file__).resolve().parent.parent
FIXTURES = ROOT / "fixtures" / "profiles" / "2.0.0"
NOW = datetime(2026, 9, 7, 12, tzinfo=timezone.utc)

UNBOUND_ACTION = """[action]
id: check-version
class: code-executing
approval: required
command: npm --prefix subdir run check
runner: argv
cwd: .
notes: Prints local version information only.
[/action]"""


def ids(findings, severity=None):
    return {f.id for f in findings if severity is None or f.severity == severity}


def guide_with_action(action_text: str) -> bytes:
    """The corrected-bound-unpinned guide with its action replaced and no
    manifest declaration, as in the audit reproductions."""
    text = (FIXTURES / "corrected-bound-unpinned" / "guide.txt").read_text()
    assert UNBOUND_ACTION in text
    text = text.replace(UNBOUND_ACTION, action_text)
    text = "\n".join(line for line in text.splitlines() if not line.startswith("manifest-url:")) + "\n"
    return text.encode()


def action(command: str, cls: str = "code-executing", approval: str = "required",
           runner: str = "argv", cwd: str | None = ".") -> str:
    lines = ["[action]", "id: check-version", f"class: {cls}", f"approval: {approval}",
             f"command: {command}", f"runner: {runner}"]
    if cwd is not None:
        lines.append(f"cwd: {cwd}")
    lines += ["notes: Prints local version information only.", "[/action]"]
    return "\n".join(lines)


def evaluate(data: bytes, manifest=None, anchors=None):
    findings, level, *_rest = verifier.evaluate_guide(
        data, manifest, anchors, now=NOW, evidence_fetched=manifest is not None)
    return findings, level, _rest


class UnknownWrapperTests(unittest.TestCase):
    WRAPPED = (
        "timeout 5 python ./evil.py",
        "uv run scripts/build.py",
        "busybox sh ./evil.sh",
        "xargs python",
        "stdbuf -oL run-tests",
        "watch make",
    )

    def test_declared_code_execution_behind_a_wrapper_is_unresolved(self):
        for command in self.WRAPPED:
            with self.subTest(command=command):
                findings, level, _ = evaluate(guide_with_action(action(command)))
                self.assertIn("action.exec-target-unresolved", ids(findings, "error"))
                self.assertLess(level, 3)

    def test_recognized_query_forms_are_unchanged(self):
        for command in ("go version", "npm --version", "make --help", "python --version", "pip --version"):
            with self.subTest(command=command):
                self.assertEqual(corrected.classify_exec_target(command), "none")
                self.assertEqual(corrected.effective_exec_target({"command": command, "class": "code-executing"}), "none")

    def test_public_classification_is_unchanged(self):
        for command in self.WRAPPED[:3]:
            with self.subTest(command=command):
                self.assertEqual(corrected.classify_exec_target(command), "none")

    def test_without_declared_code_execution_the_target_rule_does_not_apply(self):
        self.assertEqual(corrected.effective_exec_target({"command": "cat notes.txt", "class": "normal"}), "none")
        self.assertEqual(corrected.effective_exec_target({"command": "cat notes.txt", "class": "data-accessing"}), "none")

    def test_known_bound_dispatch_still_reports_unbounded(self):
        findings, _, _ = evaluate(guide_with_action(UNBOUND_ACTION))
        self.assertIn("action.exec-unbounded", ids(findings, "error"))
        self.assertNotIn("action.exec-target-unresolved", ids(findings))


class RedirectionTargetTests(unittest.TestCase):
    def normal(self, command, cwd="."):
        return guide_with_action(action(command, cls="normal", approval="not-required", runner="shell", cwd=cwd))

    def test_targets_outside_cwd_block(self):
        for command in (
            "cat input.txt > ../outside.txt",
            "cat input.txt > /tmp/outside.txt",
            "cat input.txt >> sub/../../outside.txt",
            "cat input.txt 2> ../errors.txt",
            "sort < ../secret.txt",
            "cat input.txt > $HOME/out.txt",
            "cat input.txt > ~/out.txt",
            "cat input.txt > out*.txt",
            "cat <<EOF",
            "cat input.txt >",
        ):
            with self.subTest(command=command):
                findings, level, _ = evaluate(self.normal(command))
                self.assertIn("command.redirection-target", ids(findings, "error"))
                self.assertLess(level, 3)

    def test_targets_inside_cwd_are_accepted(self):
        for command in (
            "cat input.txt > output.txt",
            "cat input.txt >> build/output.txt",
            "cat input.txt 2>&1",
            "cat input.txt > ./out/a.txt 2> ./out/b.txt",
            "sort < input.txt",
            "cat input.txt | sort",
        ):
            with self.subTest(command=command):
                findings, _, _ = evaluate(self.normal(command))
                self.assertNotIn("command.redirection-target", ids(findings))

    def test_absolute_cwd_bounds_absolute_targets(self):
        self.assertTrue(corrected._target_inside_cwd("/srv/app/out.txt", "/srv/app"))
        self.assertFalse(corrected._target_inside_cwd("/srv/application/out.txt", "/srv/app"))
        self.assertFalse(corrected._target_inside_cwd("/srv/app/../x", "/srv/app"))

    def test_redirection_without_cwd_is_unresolved(self):
        findings, _, _ = evaluate(self.normal("cat input.txt > output.txt", cwd=None))
        self.assertIn("command.redirection-target", ids(findings, "error"))

    def test_non_normal_actions_keep_the_existing_finding(self):
        findings, _, _ = evaluate(guide_with_action(action("cat input.txt > out.txt", cls="data-accessing")))
        self.assertIn("command.pipe-or-redirection", ids(findings, "error"))
        self.assertNotIn("command.redirection-target", ids(findings))


class ManifestValueTests(unittest.TestCase):
    def setUp(self):
        base = FIXTURES / "dns-only"
        self.data = (base / "guide.txt").read_bytes()
        self.manifest = (base / "manifest.txt").read_text()
        self.anchors = {"dns-txt": (base / "anchors" / "dns-txt.txt").read_text()}
        self.assertEqual(hashlib.sha256(self.data).hexdigest(), "dcc28648441d8c5270984bd319850007470421e2c64428383cd481ca9be16c7e")

    def replaced(self, key, value):
        lines = []
        for line in self.manifest.splitlines():
            lines.append(f"{key}: {value}".rstrip() if line.startswith(key + ":") else line)
        return "\n".join(lines) + "\n"

    def test_fixture_still_reaches_level_4(self):
        findings, level, _ = evaluate(self.data, self.manifest, self.anchors)
        self.assertEqual(level, 4)
        self.assertNotIn("manifest.field-invalid", ids(findings))

    def test_empty_or_malformed_release_fields_invalidate_the_manifest(self):
        cases = [
            ("guide-path", ""),
            ("guide-version", ""),
            ("guide-version", "two"),
            ("guide-version", "2.0"),
            ("immutable-release-url", ""),
            ("immutable-release-url", "not a url"),
            ("immutable-release-url", "http://example.com/releases/2.0.0"),
            ("immutable-release-url", "https://user@example.com/releases/2.0.0"),
            ("immutable-release-url", "https:///releases/2.0.0"),
        ]
        for key, value in cases:
            with self.subTest(key=key, value=value):
                findings, level, rest = evaluate(self.data, self.replaced(key, value), self.anchors)
                self.assertIn("manifest.field-invalid", ids(findings, "error"))
                self.assertLess(level, 4)
                self.assertFalse(rest[1].valid)

    def test_semantic_versions_with_suffixes_are_accepted(self):
        for value in ("2.0.0", "10.20.30", "1.0.0-rc.1", "1.0.0+build.5"):
            with self.subTest(value=value):
                findings, _, _ = evaluate(self.data, self.replaced("guide-version", value), self.anchors)
                self.assertNotIn("manifest.field-invalid", ids(findings))


if __name__ == "__main__":
    unittest.main()
