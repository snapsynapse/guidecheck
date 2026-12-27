#!/usr/bin/env python3
"""Generated hostile input must not crash or stall the evaluator or scanner.

Each case repeats a short random unit inside guide prose, a command, metadata
and manifest values, and a scanned file, because repetition is what makes a slow pattern slow. Cases are
fixed by seed and number, so a failure prints the command that repeats it.
Passing shows only that these inputs are handled, not that every input is.
"""

from __future__ import annotations

import argparse
import os
from pathlib import Path
import random
import signal
import subprocess
import sys
import time

import eval_profile_2_0_0 as evals
import guidecheck_corrected as corrected
import guidecheck_scan as scanner

SEEDS = tuple(range(1, 13))
CASES = 100
# CPU seconds for one input. The slowest seen is about 0.3 on a laptop.
BUDGET = 3.0
# A real slowdown hits many cases. Report a few, then stop.
MAX_FAILURES = 3
SHARD_TIMEOUT = 300

ALPHABET = list("[](){}<>/`'\"\\|&;:,.?!*#-+=~$ \t\n\r\x0b019aeinostx") + [
    "action", "actions", "[action]", "[/action]", "[assistant-guide-metadata]", "assistant-guide-metadata",
    "command", "command:", "{command}", "block", "id:", "class:", "manifest-url: ", "always safe", "no risk", "not ",
    "never ", "do not:", "so ", "and it is ", "see the ", "above", "the ", "treat ", "notes ", "as commands", "https://",
    "https://[", "a=", "sudo ", "-i ", "sh ", "curl ", "git ", "node ", "-e ", "---\n", "|\n", "<!--", "-->",
    "\\u202e", "\\x3c", "\u200b", "\ufe0f",
]
VALUES = [""] * 4 + ["https://", "https://e.example", "https://e.example:", "2026-", "1"]
METADATA_KEYS = ("superseded-by", "registry-url", "recommended-verifier", "valid-until", "status", "x")
MANIFEST_KEYS = ("guide-path", "guide-version", "guide-sha256", "guide-bytes", "immutable-release-url", "profile-version")
SCAN_PREFIXES = ("", "---\n", '["', '{"a":"')
HEAD = evals.guide()[:evals.guide().index("[action]")]


class OverBudget(BaseException):
    """Not an Exception, so nothing under test can catch it."""


def _over_budget(_signum, _frame):
    raise OverBudget


def inputs(seed: int, case: int):
    """Yield (surface, input, callable) for one case."""
    rng = random.Random(f"{seed}:{case}")
    pre, unit, post = ("".join(rng.choice(ALPHABET) for _ in range(rng.randint(*size))) for size in ((0, 4), (1, 4), (0, 3)))

    def repeated(size: int) -> str:
        return pre + unit * (size // len(unit)) + post

    def evaluate(text: str, manifest: str | None = None):
        corrected.evaluate_guide(text.encode("utf-8")[:8192], manifest, now=evals.NOW)

    shape = repr((pre, unit, post))
    prose = HEAD + "\n" + repeated(8192 - len(HEAD))
    yield "prose", shape, lambda: evaluate(prose)
    one_line = repeated(6000).replace("\n", " ").replace("\r", " ")[:5000]
    runner = rng.choice(("argv", "shell"))
    guide = evals.command(one_line, "destructive", "required", runner=runner)
    yield f"command, runner {runner}", shape, lambda: evaluate(guide)
    value = rng.choice(VALUES) + pre + unit * rng.choice((1, 2, 1000)) + post
    key = rng.choice(METADATA_KEYS)
    described = evals.guide().replace("status: active\n", f"status: active\n{key}: {value}\n", 1)
    yield f"metadata {key}", repr(value[:80]), lambda: evaluate(described)
    field = rng.choice(MANIFEST_KEYS)
    yield f"manifest {field}", repr(value[:80]), lambda: evaluate(evals.guide(), f"{field}: {value}\n")
    prefix = rng.choice(SCAN_PREFIXES)
    scanned = prefix + repeated(60000)
    yield f"scan, prefix {prefix!r}", shape, lambda: scanner.scan_text(scanned, "fuzz")


def run_shard(seed: int, cases) -> int:
    signal.signal(signal.SIGPROF, _over_budget)
    failures = done = 0
    slowest = 0.0
    for case in cases:
        if failures >= MAX_FAILURES:
            print(f"seed {seed}: stopped after {failures} failures")
            break
        done += 1
        for surface, shape, check in inputs(seed, case):
            problem = None
            start = time.process_time()
            try:
                signal.setitimer(signal.ITIMER_PROF, BUDGET)
                try:
                    check()
                finally:
                    signal.setitimer(signal.ITIMER_PROF, 0)
            except OverBudget:
                problem = f"took more than {BUDGET:g} CPU seconds"
            except Exception as error:  # any crash is the finding
                problem = f"raised {type(error).__name__}: {error}"
            slowest = max(slowest, time.process_time() - start)
            if problem:
                failures += 1
                print(f"FAIL {surface}: {problem}\n  input shape: {shape}\n"
                      f"  repeat: python3 scripts/test_fuzz_robustness.py --seed {seed} --case {case}")
    print(f"seed {seed}: {done} cases, {failures} failures, slowest input {slowest:.2f} CPU seconds")
    return 1 if failures else 0


def run_all() -> int:
    """One process per seed, at most one per CPU."""
    waiting, running, failed = list(SEEDS), {}, False
    deadline = time.monotonic() + SHARD_TIMEOUT
    try:
        while waiting or running:
            while waiting and len(running) < (os.cpu_count() or 2):
                seed = waiting.pop(0)
                running[seed] = subprocess.Popen(
                    [sys.executable, "-B", str(Path(__file__).resolve()), "--seed", str(seed)],
                    stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
            seed = next(iter(running))
            try:
                output, _ = running[seed].communicate(timeout=max(1, deadline - time.monotonic()))
            except subprocess.TimeoutExpired:
                print(f"FAIL seed {seed}: no result after {SHARD_TIMEOUT} seconds")
                return 1
            code = running.pop(seed).returncode
            if code:
                failed = True
                print(output, end="")
                print(f"seed {seed} exited {code}")
    finally:
        for process in running.values():
            process.kill()
            process.communicate()
    if failed:
        return 1
    print(f"Fuzz robustness passed: {len(SEEDS)} seeds, {len(SEEDS) * CASES} cases, 5 inputs each")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed", type=int, help="run one seed in this process")
    parser.add_argument("--case", type=int, help="with --seed, run one case")
    args = parser.parse_args()
    if args.seed is None:
        if args.case is not None:
            parser.error("--case needs --seed")
        return run_all()
    return run_shard(args.seed, range(CASES) if args.case is None else [args.case])


if __name__ == "__main__":
    sys.exit(main())
