#!/usr/bin/env python3
"""Regressions for scanner CPU cost on adversarial input (SEC-007).

Each shape, at roughly 100 to 300 KB, must finish within a time budget far
above the linear cost and far below that of a quadratic scan. Offline.
"""

from __future__ import annotations

import time
import unittest

import guidecheck_scan as gs

# The linear cost of every shape below is well under 0.1 s on a laptop. The
# former cost was minutes to hours. The budget leaves room for slow runners.
BUDGET_SECONDS = 3.0
REPEATS = 8000

ADVERSARIAL_SHAPES = {
    "joiner run": "a" + "\u200d" * (REPEATS * 4) + "b",
    "alternating unseen and visible": "\u200ba" * (REPEATS * 4),
    "every class in turn": "\u200b\u202e\U000e0041\ufe0f\u00ad\x07\ue000 " * REPEATS,
    "tag run": "\U000e0041" * (REPEATS * 4),
    "emoji with joiners": "\U0001f468\u200d" * (REPEATS * 4),
    "escape bytes": "\x1b" * (REPEATS * 4),
    "unterminated OSC sequences": "\x1b]" * (REPEATS * 2),
    "terminated escapes with controls": "\x1b]8;;x\x07\x08" * REPEATS,
    "bare carriage returns": "\r" * (REPEATS * 4),
    "unterminated comments": "<!--" * REPEATS,
    "unclosed JSON strings": '["' + '\\"' * (REPEATS * 4),
    "escaped JSON strings": '{"' + "\\u200b" * (REPEATS * 4),
}


class ComplexityTests(unittest.TestCase):
    def test_adversarial_shapes_stay_within_budget(self) -> None:
        for name, text in ADVERSARIAL_SHAPES.items():
            with self.subTest(shape=name, chars=len(text)):
                started = time.perf_counter()
                gs.scan_text(text, "s")
                elapsed = time.perf_counter() - started
                self.assertLess(elapsed, BUDGET_SECONDS, f"{name} took {elapsed:.2f} s")


if __name__ == "__main__":
    unittest.main()
