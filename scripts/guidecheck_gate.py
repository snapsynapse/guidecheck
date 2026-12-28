"""Default gate applied by the local CLI and the hosted verifier.

The evaluators report what a guide's own declaration asks them to check. The
guide's author writes that declaration, so on its own it can select an older
evaluator or leave actions unchecked and still have no blocking finding. This
layer states what the caller requires and blocks a report that falls short:

- the latest released profile, unless the caller names another one;
- Level 3, where required sections and action blocks are checked, unless the
  caller names another level.

It works on a finished report and changes no evaluator, level or hash.
"""
from __future__ import annotations

from guidecheck_constants import LATEST_RELEASED_PROFILE_VERSION

DEFAULT_REQUIRED_LEVEL = 3
MAX_GUIDE_BYTES = 8192
PROFILE_SUPERSEDED = "gate.profile-superseded"
LEVEL_NOT_MET = "gate.level-not-met"


def _block(report: dict, finding_id: str, message: str, remediation: str) -> None:
    report["findings"].append({"id": finding_id, "severity": "error", "message": message, "remediation": remediation})
    report["summary"]["blocking_findings"] += 1


def apply_gate(report: dict, selection, *, required_profile_version: str | None = None,
               required_level: int | None = None) -> list[str]:
    """Add the gate's blocking findings to a report and return their ids."""
    level = DEFAULT_REQUIRED_LEVEL if required_level is None else required_level
    achieved = report["guide"]["achieved_level"]
    blocked_before = report["summary"]["blocking_findings"]
    added = []
    # A caller-required version was already matched when the profile was
    # selected, so naming an older one is the caller's own choice.
    if required_profile_version is None and selection.policy_version != LATEST_RELEASED_PROFILE_VERSION:
        declares = f"declares profile {selection.policy_version}" if selection.declared_version else "declares no profile version"
        _block(
            report, PROFILE_SUPERSEDED,
            f"the guide {declares}, so the checks added by profile {LATEST_RELEASED_PROFILE_VERSION} did not run",
            f"publish the guide under profile {LATEST_RELEASED_PROFILE_VERSION}"
            + (", or have the caller require the older version by name" if selection.declared_version else ""),
        )
        added.append(PROFILE_SUPERSEDED)
    if achieved < level and not blocked_before:
        remediation = (
            "Level 4 is not awarded by this verifier" if level >= 4 and achieved >= 3
            else "meet the Level 3 requirements, or have the caller require a lower level by name"
        )
        _block(
            report, LEVEL_NOT_MET,
            f"achieved Level {achieved} is below the required Level {level}; "
            "required sections and action blocks are checked at Level 3",
            remediation,
        )
        added.append(LEVEL_NOT_MET)
    profile = required_profile_version or LATEST_RELEASED_PROFILE_VERSION
    report["gate"] = {"required_level": level, "required_profile_version": profile}
    _restate(report, f"Required: Level {level}, profile {profile}")
    return added


def _restate(report: dict, required: str) -> None:
    """Bring the compact report's last lines in line with the gated summary."""
    lines = report["compact_report"].split("\n")
    blocking = report["summary"]["blocking_findings"]
    if not lines[-1].startswith("Proceed? "):
        raise ValueError("compact report does not end with its proceed line")
    # The count precedes the proceed line; an earlier line may quote a path.
    for index in range(len(lines) - 2, -1, -1):
        if lines[index].startswith("Blocking findings: "):
            lines[index] = f"Blocking findings: {blocking}"
            break
    lines[-1:] = [required, f"Proceed? {'no' if blocking else 'yes'}"]
    report["compact_report"] = "\n".join(lines)
