#!/usr/bin/env python3
"""Hold honest guides and everyday commands to their recorded 2.0.0 result.

`evals/accepted-2.0.0.json` lists guides, commands and prose with the exact
findings each one gets. A detector change that starts blocking ordinary text,
or stops reporting something, fails here until the list is edited on purpose.
It judges text only. No command is run.
"""

from __future__ import annotations

from datetime import datetime, timezone
import json
from pathlib import Path
import re
import sys

import eval_profile_2_0_0 as evals
import guidecheck_verify as verifier

ROOT = Path(__file__).resolve().parent.parent
LIST = ROOT / "evals" / "accepted-2.0.0.json"
NOW = datetime(2026, 12, 27, 12, tzinfo=timezone.utc)
# Present on every guide, or a note that a declared pin was not checked.
ROUTINE = {"metadata.last-reviewed.age", "exec-sha256.unverified"}


def result(text: str) -> tuple[int, list[str]]:
    findings, level = verifier.evaluate_guide(text.encode("utf-8"), None, {}, now=NOW)[:2]
    return level, sorted({finding.id for finding in findings} - ROUTINE)


def restated(path: Path) -> str:
    """A guide read as profile 2.0.0, without its Level 4 claim."""
    text = re.sub(r"^profile-version: .*$", "profile-version: 2.0.0", path.read_text(encoding="utf-8"), flags=re.MULTILINE)
    return re.sub(r"^manifest-url: .*\n", "", text, flags=re.MULTILINE)


def cases(listed: dict):
    """Yield (label, guide text, expected level, expected finding ids)."""
    for item in listed["guides"]:
        yield item["path"], restated(ROOT / item["path"]), item["level"], item["findings"]
    for group in listed["commands"]:
        for command in group["commands"]:
            text = evals.command(command, group["class"], group["approval"], **group.get("fields", {}))
            yield f"command: {command}", text, group["level"], group["findings"]
    for line in listed["prose"]:
        yield f"prose: {line}", evals.prose(line), 3, []


def main() -> int:
    listed = json.loads(LIST.read_text(encoding="utf-8"))
    failures = total = 0
    for label, text, level, findings in cases(listed):
        total += 1
        got = result(text)
        if got != (level, sorted(findings)):
            failures += 1
            print(f"FAIL {label}\n  recorded: level {level}, {sorted(findings)}\n  now:      level {got[0]}, {got[1]}")
    if failures:
        print(f"{failures} of {total} changed. If the change is intended, edit evals/accepted-2.0.0.json and say why in the commit.")
        return 1
    print(f"Accepted 2.0.0 list passed: {total} guides, commands and prose lines")
    return 0


if __name__ == "__main__":
    sys.exit(main())
