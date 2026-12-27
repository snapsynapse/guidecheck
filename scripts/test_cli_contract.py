#!/usr/bin/env python3
"""
CLI contract checks for scripts/guidecheck_verify.py.
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
CLI = ROOT / "scripts" / "guidecheck_verify.py"
VALID = ROOT / "fixtures" / "valid" / "level-3" / "guide.txt"
VALID_LEVEL4 = ROOT / "fixtures" / "valid" / "level-4" / "guide.txt"
VALID_LEVEL4_MANIFEST = ROOT / "fixtures" / "valid" / "level-4" / "manifest.txt"
VALID_LEVEL4_ANCHOR = ROOT / "fixtures" / "valid" / "level-4" / "anchors" / "dns-txt.txt"
MISSING_ANCHOR = ROOT / "fixtures" / "invalid" / "anchor-independent-missing" / "guide.txt"
MISSING_ANCHOR_MANIFEST = ROOT / "fixtures" / "invalid" / "anchor-independent-missing" / "manifest.txt"
INVALID = ROOT / "fixtures" / "invalid" / "missing-verification" / "guide.txt"
OLDER = ("--require-profile-version", "0.2.0")
PASSED = 0
FAILED = 0


def check(name: str, condition: bool, detail: str = "") -> None:
    global PASSED, FAILED
    if condition:
        PASSED += 1
        print(f"PASS {name}")
    else:
        FAILED += 1
        print(f"FAIL {name}")
        if detail:
            print(f"     {detail}")


def run(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(CLI), *args],
        cwd=ROOT,
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=False,
    )


def test_json_default() -> None:
    result = run(str(VALID), *OLDER)
    try:
        output = json.loads(result.stdout)
    except json.JSONDecodeError as exc:
        check("default json parse", False, str(exc))
        return
    check("default json exit", result.returncode == 0)
    check("default json level", output["guide"]["achieved_level"] == 3)


def test_json_pretty_flag() -> None:
    result = run(str(VALID), *OLDER, "--json", "--pretty")
    check("json pretty exit", result.returncode == 0)
    check("json pretty formatted", "\n  " in result.stdout)


def test_level_assertion() -> None:
    valid = run(str(VALID), *OLDER, "--level", "3")
    # A Level 4-capable guide reaches Level 3 in local-file mode...
    local_level3 = run(
        str(VALID_LEVEL4),
        *OLDER,
        "--manifest",
        str(VALID_LEVEL4_MANIFEST),
        "--anchor",
        f"dns-txt={VALID_LEVEL4_ANCHOR}",
        "--level",
        "3",
    )
    # ...but cannot satisfy --level 4: Level 4 requires fetched provenance,
    # which the local-file CLI never does, so it caps at Level 3.
    local_level4 = run(
        str(VALID_LEVEL4),
        *OLDER,
        "--manifest",
        str(VALID_LEVEL4_MANIFEST),
        "--anchor",
        f"dns-txt={VALID_LEVEL4_ANCHOR}",
        "--level",
        "4",
    )
    missing_anchor = run(
        str(MISSING_ANCHOR),
        "--manifest",
        str(MISSING_ANCHOR_MANIFEST),
        "--level",
        "4",
    )
    invalid = run(str(INVALID), "--level", "1")
    check("level assertion pass", valid.returncode == 0)
    check("level4-capable reaches level 3 locally", local_level3.returncode == 0, local_level3.stderr)
    check("local-file cannot assert level 4", local_level4.returncode == 1)
    check("level 4 missing anchor fail", missing_anchor.returncode == 1)
    check("level assertion fail", invalid.returncode == 1)


def test_usage_exit() -> None:
    result = run(str(VALID), "--level", "5")
    check("usage exit", result.returncode == 2)


def main() -> int:
    test_json_default()
    test_json_pretty_flag()
    test_level_assertion()
    test_usage_exit()
    print(f"\n{PASSED} passed, {FAILED} failed")
    return 1 if FAILED else 0


if __name__ == "__main__":
    raise SystemExit(main())
