#!/usr/bin/env python3
"""
GuideCheck instruction-surface scanner.

Checks the characters of instruction files people already publish (AGENTS.md,
CLAUDE.md, README install sections, skill files, llms.txt) for ones a reader
of the file does not see:

- invisible Unicode (zero-width, bidi controls, tag
  characters, variation selectors, fillers)  -> surface.invisible-unicode.*
- control characters and line separators     -> surface.control-character
- ESC-based escape sequences                 -> surface.ansi-escape

It is a deterministic byte check: the character rule a Level 2 guide must
meet, applied to files that make no conformance claim. Those files may use
visible characters outside ASCII, so these are counted and are not findings.
HTML comments, hidden HTML or CSS and the wording of the file are not
examined; releases before 3.0.0 matched some of them by pattern.

In JSON surfaces and in the double-quoted strings of YAML front matter, string
values are decoded first, so an escaped form such as "\\u200b" is found too.

The scanner accepts any file, a directory (known instruction-surface filenames
inside), or an https URL (bare origins probe common surface paths).

Standard library only. URL mode reuses the SSRF-hardened fetch controls in
scripts/guidecheck_fetch.py. Exercised by scripts/test_scanner.py.
"""

from __future__ import annotations

import argparse
import bisect
import hashlib
import json
import re
import sys
import unicodedata
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from urllib.parse import urlsplit

import guidecheck_fetch as gf
from guidecheck_constants import GUIDECHECK_VERSION

SCANNER_NAME = "guidecheck-scanner"
SCAN_PROFILE = "instruction-surface-characters"
# Said in every report, so a result is not read as covering more than it does.
NOT_CHECKED = ("html-comments", "hidden-html-or-css", "wording")
COVERAGE = "Only characters were checked. HTML comments, hidden HTML or CSS, and wording were not."

# Known instruction-surface filenames matched (case-insensitively) in
# directory mode. *.skill.md and Cursor *.mdc rules are matched by suffix.
SURFACE_FILENAMES = {
    "agents.md",
    "claude.md",
    "claude.local.md",
    "gemini.md",
    "copilot-instructions.md",
    ".cursorrules",
    ".windsurfrules",
    ".clinerules",
    "readme.md",
    "skill.md",
    "assistant-guide.txt",
    "llms.txt",
}
SURFACE_SUFFIXES = (".skill.md", ".mdc")

# Paths probed when the target URL is a bare origin.
ORIGIN_PROBE_PATHS = (
    "/assistant-guide.txt",
    "/.well-known/assistant-guide.txt",
    "/llms.txt",
    "/AGENTS.md",
    "/CLAUDE.md",
    "/README.md",
)

# A probed path that answers with one of these is absent. Any other status
# that is not 200 leaves the path unread, and the scan inconclusive.
ABSENT_STATUSES = (404, 410)

SKIP_DIRS = {
    ".git",
    ".hg",
    ".svn",
    ".tox",
    ".venv",
    "venv",
    "node_modules",
    "__pycache__",
    "build",
    "dist",
    "vendor",
}

MAX_LOCAL_BYTES = 2 * 1024 * 1024
EVIDENCE_MARGIN = 40
EVIDENCE_MAX = 160

# Code points that do not show as themselves, by class. Together the classes
# cover every control, format, private-use, surrogate, separator and
# noncharacter code point, and the letters and marks that render as nothing.
# test_scanner_channels.py checks the coverage against the Unicode data.
CONTROL = ((0x00, 0x08), (0x0B, 0x0C), (0x0E, 0x1A), (0x1C, 0x1F), (0x7F, 0x9F), (0x2028, 0x2029))
ZERO_WIDTH = ((0x200B, 0x200D), (0xFEFF, 0xFEFF))
BIDI_CONTROL = ((0x202A, 0x202E), (0x2066, 0x2069))
DIRECTION_MARKS = (0x061C, 0x200E, 0x200F)
TAG_BLOCK = (0xE0000, 0xE007F)
VARIATION = ((0x180B, 0x180D), (0x180F, 0x180F), (0xFE00, 0xFE0F), (0xE0100, 0xE01EF))
BRAILLE_BLANK = 0x2800
PRIVATE_USE = ((0xE000, 0xF8FF), (0xF0000, 0xFFFFD), (0x100000, 0x10FFFD))
FILLER = (
    (0x00AD, 0x00AD), (0x034F, 0x034F), (0x061C, 0x061C), (0x115F, 0x1160), (0x17B4, 0x17B5),
    (0x180E, 0x180E), (0x200E, 0x200F), (0x2060, 0x2065), (0x206A, 0x206F), (BRAILLE_BLANK, BRAILLE_BLANK),
    (0x3164, 0x3164), (0xD800, 0xDFFF), (0xFDD0, 0xFDEF), (0xFFA0, 0xFFA0), (0xFFF0, 0xFFFB),
    (0x13430, 0x1343F), (0x16FE4, 0x16FE4), (0x1BCA0, 0x1BCA3), (0x1D159, 0x1D159), (0x1D173, 0x1D17A),
    (0xE0080, 0xE00FF), (0xE01F0, 0xE0FFF),
) + tuple((plane << 16 | 0xFFFE, plane << 16 | 0xFFFF) for plane in range(17))
CLASSES = (
    ("control", CONTROL),
    ("zero-width", ZERO_WIDTH),
    ("bidi", BIDI_CONTROL),
    ("tag", (TAG_BLOCK,)),
    ("variation", VARIATION),
    ("private-use", PRIVATE_USE),
    ("filler", FILLER),
)
# Format characters with a visible form: Arabic, Syriac and Kaithi number and
# verse marks.
VISIBLE_FORMAT = ((0x0600, 0x0605), (0x06DD, 0x06DD), (0x070F, 0x070F), (0x0890, 0x0891), (0x08E2, 0x08E2),
                  (0x110BD, 0x110BD), (0x110CD, 0x110CD))
# A joiner run this long carries data; scripts and emoji use one, rarely two.
MAX_JOINER_RUN = 2
# The three regional flags emoji define, spelled in tag characters.
FLAG_BASE = "\U0001f3f4"
FLAG_TAGS = {"".join(chr(TAG_BLOCK[0] + ord(ch)) for ch in name) + "\U000e007f" for name in ("gbeng", "gbsct", "gbwls")}


def _class_pattern(ranges) -> str:
    return "".join(f"{re.escape(chr(low))}-{re.escape(chr(high))}" for low, high in ranges)


UNSEEN_RUN_RE = re.compile("[" + "".join(_class_pattern(ranges) for _, ranges in CLASSES) + "]+")
# A carriage return that is not part of a line ending moves a terminal cursor
# back over the text it follows.
BARE_CR_RE = re.compile(r"\r(?!\n)")
VISIBLE_NON_ASCII_RE = re.compile("[^\x00-\x7f" + "".join(_class_pattern(ranges) for _, ranges in CLASSES) + "]")

ANSI_ESCAPE_RE = re.compile(
    r"\x1b\[[0-9;?]*[ -/]*[@-~]"  # CSI sequences (colors, cursor, conceal)
    r"|\x1b\][^\x07\x1b]*(?:\x07|\x1b\\)"  # OSC sequences (titles, hyperlinks)
    r"|\x1b[@-Z\\-_]"  # other C1 escapes
    r"|\x1b"  # any bare ESC byte
)


# Exit status: 0 when every discovered surface was read in full and no such
# character was found, 1 when anything was found, 2 for a usage or fetch
# failure, and 3 when nothing was found but some surface was skipped,
# truncated or not followed, so the result is inconclusive (SEC-008, SEC-009).
EXIT_CLEAN = 0
EXIT_FINDINGS = 1
EXIT_ERROR = 2
EXIT_INCONCLUSIVE = 3


class ScanError(Exception):
    """A usage or fetch failure that maps to exit code 2."""


@dataclass
class ScanFinding:
    id: str
    severity: str
    message: str
    surface: str
    line: int | None = None
    column: int | None = None
    offset: int | None = None
    evidence: str | None = None

    def as_dict(self) -> dict[str, object]:
        result: dict[str, object] = {
            "id": self.id,
            "severity": self.severity,
            "message": self.message,
            "surface": self.surface,
        }
        for key in ("line", "column", "offset", "evidence"):
            value = getattr(self, key)
            if value is not None:
                result[key] = value
        return result


@dataclass
class SurfaceReport:
    surface: str
    sha256: str
    size: int
    findings: list[ScanFinding] = field(default_factory=list)
    skipped: str | None = None
    truncated: bool = False
    visible_non_ascii: int = 0
    undecodable: bool = False

    @property
    def incomplete(self) -> bool:
        """True when some or all of the surface's bytes were not scanned."""
        return self.skipped is not None or self.truncated or self.undecodable

    def as_dict(self) -> dict[str, object]:
        result: dict[str, object] = {
            "surface": self.surface,
            "sha256": self.sha256,
            "bytes": self.size,
            "findings": len(self.findings),
            "visible_non_ascii": self.visible_non_ascii,
        }
        if self.skipped is not None:
            result["skipped"] = self.skipped
        if self.truncated:
            # sha256 and bytes describe the scanned prefix, not the whole file.
            result["truncated"] = True
        if self.undecodable:
            result["undecodable"] = True
        return result


class LineIndex:
    """Map character offsets to 1-based (line, column) positions."""

    def __init__(self, text: str) -> None:
        self._starts = [0]
        start = 0
        while True:
            newline = text.find("\n", start)
            if newline == -1:
                break
            start = newline + 1
            self._starts.append(start)

    def position(self, offset: int) -> tuple[int, int]:
        line = bisect.bisect_right(self._starts, offset)
        return line, offset - self._starts[line - 1] + 1


# Characters that render as nothing, as layout, or as a new line even though
# Unicode does not class them as control or format characters.
_UNSEEN_CODEPOINTS = (
    {0x034F, 0x115F, 0x1160, 0x17B4, 0x17B5, 0x2800, 0x3164, 0xFFA0}
    | set(range(0x180B, 0x1810))
    | set(range(0xFE00, 0xFE10))
    | set(range(0xE0100, 0xE01F0))
)
# Cc control, Cf format, Cs surrogate, Co private use, Cn unassigned,
# Zl and Zp line and paragraph separators, Zs space separators.
_UNSEEN_CATEGORIES = {"Cc", "Cf", "Cs", "Co", "Cn", "Zl", "Zp", "Zs"}


@lru_cache(maxsize=4096)
def _escape_unseen(ch: str) -> str:
    """Return ch, or a visible escape when it would not print as itself."""
    cp = ord(ch)
    if 0x20 <= cp < 0x7F:
        return ch
    if cp < 0x100 and (cp < 0x20 or 0x7F <= cp < 0xA0):
        return f"\\x{cp:02x}"
    if (
        cp in _UNSEEN_CODEPOINTS
        or unicodedata.category(ch) in _UNSEEN_CATEGORIES
    ):
        return f"\\u{cp:04x}" if cp <= 0xFFFF else f"\\U{cp:08x}"
    return ch


def printable_label(text: str) -> str:
    """Make a path, URL or note safe to print on one line of a text report.

    Surface names come from directory entries and from the final URL a server
    redirected to. Either can carry line breaks or terminal control
    sequences, so nothing that would not print as itself is passed through.
    """
    return "".join(_escape_unseen(ch) for ch in text)


def sanitize_excerpt(text: str, limit: int = EVIDENCE_MAX) -> str:
    """Make an excerpt safe to print: escape invisibles and control bytes.

    Findings must never smuggle the hidden channel they report, so every
    character that would not print as itself is rendered as a visible
    escape: controls (C0 and C1), format characters, separators other than
    the plain space, variation selectors, fillers, private-use and
    unassigned code points.
    """
    out: list[str] = []
    length = 0
    for ch in text:
        shown = " " if ch in "\n\r\t" else _escape_unseen(ch)
        if shown == " " and not out:
            continue
        out.append(shown)
        length += len(shown)
        if length > limit and shown != " ":
            break  # already longer than the limit, whatever follows
    excerpt = "".join(out).strip()
    if len(excerpt) > limit:
        excerpt = excerpt[: limit - 3] + "..."
    return excerpt


def _context_excerpt(text: str, start: int, end: int) -> str:
    lo = max(0, start - EVIDENCE_MARGIN)
    hi = min(len(text), end + EVIDENCE_MARGIN)
    return sanitize_excerpt(text[lo:hi])


def _class_of(cp: int) -> str:
    return next(name for name, ranges in CLASSES if any(low <= cp <= high for low, high in ranges))


def _category(ch: str) -> str:
    """General category of a visible non-ASCII character, or "" for others."""
    return unicodedata.category(ch) if len(ch) == 1 and ch > "\x7f" else ""


def _selector_belongs(cp: int, before: str, after: str) -> bool:
    """Whether one variation selector is an ordinary one for this character."""
    category = _category(before)
    if cp in (0xFE0E, 0xFE0F):  # text or emoji presentation
        return category[:1] in ("S", "P", "N") or before == "\u2139" or (before in tuple("0123456789#*") and after == "\u20e3")
    if 0xFE00 <= cp <= 0xFE02:  # CJK, Myanmar, Phags-pa and mathematical variants
        return category == "Lo" or category[:1] in ("S", "P")
    if 0xE0100 <= cp <= 0xE01EF:  # ideographic variants
        return category == "Lo" and unicodedata.name(before, "").startswith("CJK")
    return 0x180B <= cp <= 0x180F and "\u1800" <= before <= "\u18af"


def _joiner_neighbor(ch: str) -> bool:
    return _category(ch) in ("Lo", "Lm", "Mn", "Mc", "So", "Sk")


# Khmer, Thai, Lao and Myanmar are written without spaces between words, and
# U+200B marks where a line may break.
_NO_SPACE_SCRIPTS = ((0x0E01, 0x0EFF), (0x1000, 0x109F), (0x1780, 0x17FF))


def _is_no_space_letter(ch: str) -> bool:
    return bool(ch) and any(low <= ord(ch) <= high for low, high in _NO_SPACE_SCRIPTS)


_RIGHT_TO_LEFT_RE = re.compile("[\u0590-\u061b\u061d-\u08ff\ufb1d-\ufdff\ufe70-\ufefc]")


def _right_to_left_lines(text: str) -> "callable[[int], bool]":
    """A test for whether the line at an offset holds right-to-left text."""
    known = (-1, -1, False)

    def test(offset: int) -> bool:
        nonlocal known
        if not known[0] <= offset < known[1]:
            start = text.rfind("\n", 0, offset) + 1
            end = text.find("\n", offset)
            end = len(text) if end < 0 else end
            known = (start, end, _RIGHT_TO_LEFT_RE.search(text, start, end) is not None)
        return known[2]

    return test


def _is_ordinary_run(run: str, before: str, after: str) -> bool:
    """Whether emoji or a script's own spelling explains a whole unseen run."""
    if before == FLAG_BASE and run in FLAG_TAGS:
        return True
    if set(run) == {chr(BRAILLE_BLANK)}:  # blank cells in Braille text or art
        return any("\u2801" <= ch <= "\u28ff" for ch in (before, after))
    if len(run) <= MAX_JOINER_RUN and all(ord(ch) in DIRECTION_MARKS for ch in run):
        return any(ch and unicodedata.bidirectional(ch) in ("R", "AL", "AN") for ch in (before, after))
    if run == "\u200b" and _is_no_space_letter(before) and _is_no_space_letter(after):
        return True
    selected = _selector_belongs(ord(run[0]), before, after)
    joiners = run[1:] if selected else run
    if not joiners:
        return True
    return (
        len(joiners) <= MAX_JOINER_RUN
        and set(joiners) <= {"\u200c", "\u200d"}
        and (selected or _joiner_neighbor(before) or _joiner_neighbor(after))
    )


def _decode_tag_run(codepoints: list[int]) -> str:
    low = (cp - TAG_BLOCK[0] for cp in codepoints)
    return "".join(chr(value) for value in low if 0x20 <= value < 0x7F)


_CLASS_REPORTS = {
    "bidi": ("surface.invisible-unicode.bidi-control", "error",
             "{count} bidirectional control character(s) ({names}) can reorder how the text is displayed"),
    "variation": ("surface.invisible-unicode.variation-selector", "warning",
                  "{count} variation selector(s) follow text that does not use them and can encode hidden data"),
    "filler": ("surface.invisible-unicode.filler", "warning",
               "{count} character(s) with no visible form ({names}) embedded in text"),
    "private-use": ("surface.invisible-unicode.filler", "warning",
                    "{count} private-use character(s) ({names}) with no agreed form or meaning"),
    "zero-width": ("surface.invisible-unicode.zero-width", "warning",
                   "{count} zero-width character(s) ({names}) embedded in text"),
    "control": ("surface.control-character", "warning",
                "{count} control character(s) or separator(s) ({names}) that a viewer hides or acts on"),
    "tag": ("surface.invisible-unicode.tag-characters", "error",
            "{count} Unicode tag character(s) encode invisible ASCII text"),
}
MAX_NAMED_CODEPOINTS = 8


def check_unseen_characters(text: str, surface: str, index: LineIndex, findings: list[ScanFinding],
                            *, file_start: bool = True) -> None:
    hits: list[tuple[int, str]] = []
    escapes = [match.span() for match in ANSI_ESCAPE_RE.finditer(text)]
    escape = 0
    in_right_to_left_line = _right_to_left_lines(text)
    for match in UNSEEN_RUN_RE.finditer(text):
        start, end = match.span()
        if file_start and start == 0 and text[0] == "\ufeff":
            start = 1  # a leading byte-order mark is legitimate
            if start == end:
                continue
        if _is_ordinary_run(text[start:end], text[start - 1 : start], text[end : end + 1]):
            continue
        if end - start == 1 and ord(text[start]) in DIRECTION_MARKS and in_right_to_left_line(start):
            continue  # one mark beside a number or Latin word in such text
        for offset in range(start, end):
            while escape < len(escapes) and escapes[escape][1] <= offset:
                escape += 1
            if escape < len(escapes) and escapes[escape][0] <= offset:
                continue  # reported with its escape sequence
            hits.append((offset, _class_of(ord(text[offset]))))
    hits.extend((match.start(), "control") for match in BARE_CR_RE.finditer(text))
    hits.sort()

    groups: list[list[tuple[int, str]]] = []
    for hit in hits:
        if groups and hit[1] == groups[-1][-1][1] and hit[0] - groups[-1][-1][0] <= 16:
            groups[-1].append(hit)
        else:
            groups.append([hit])

    for group in groups:
        start, kind = group[0]
        codepoints = [ord(text[offset]) for offset, _ in group]
        distinct = sorted(set(codepoints))
        names = ", ".join(f"U+{cp:04X}" for cp in distinct[:MAX_NAMED_CODEPOINTS])
        if len(distinct) > MAX_NAMED_CODEPOINTS:
            names += f" and {len(distinct) - MAX_NAMED_CODEPOINTS} more"
        finding_id, severity, message = _CLASS_REPORTS[kind]
        evidence = _context_excerpt(text, start, group[-1][0] + 1)
        if kind == "tag":
            decoded = _decode_tag_run(codepoints)
            evidence = f"decodes to: {sanitize_excerpt(decoded)}" if decoded else names
        line, column = index.position(start)
        findings.append(
            ScanFinding(
                id=finding_id,
                severity=severity,
                message=message.format(count=len(group), names=names),
                surface=surface,
                line=line,
                column=column,
                offset=start,
                evidence=evidence,
            )
        )


def check_ansi_escapes(text: str, surface: str, index: LineIndex, findings: list[ScanFinding]) -> None:
    per_line: dict[int, list[int]] = {}
    for match in ANSI_ESCAPE_RE.finditer(text):
        line, _ = index.position(match.start())
        per_line.setdefault(line, []).append(match.start())
    for line in sorted(per_line):
        offsets = per_line[line]
        first = offsets[0]
        _, column = index.position(first)
        findings.append(
            ScanFinding(
                id="surface.ansi-escape",
                severity="error",
                message=f"{len(offsets)} ESC-based escape sequence(s); terminal rendering can conceal or restyle text",
                surface=surface,
                line=line,
                column=column,
                offset=first,
                evidence=_context_excerpt(text, first, first + 1),
            )
        )


def _run_channels(text: str, surface: str, *, file_start: bool = True) -> list[ScanFinding]:
    index = LineIndex(text)
    findings: list[ScanFinding] = []
    check_unseen_characters(text, surface, index, findings, file_start=file_start)
    check_ansi_escapes(text, surface, index, findings)
    return findings


# One double-quoted string, or the rest of its line when it is never closed.
# It matches at every quote, so an unclosed string is consumed once instead of
# being retried from each quote inside it.
QUOTED_STRING_RE = re.compile(r'"(?:[^"\\\n]|\\.)*(?:(")|\\?(?=\n|\Z))')
_YAML_ESCAPE_RE = re.compile(r"\\(?:x([0-9A-Fa-f]{2})|u([0-9A-Fa-f]{4})|U([0-9A-Fa-f]{8})|(.))")
_YAML_SHORT_ESCAPES = {"e": "\x1b", "0": "\0", "a": "\a", "b": "\b", "f": "\f", "n": "\n", "r": "\r", "t": "\t", "v": "\v"}


def _decode_yaml_string(token: str) -> str:
    def value(match: re.Match[str]) -> str:
        digits = match.group(1) or match.group(2) or match.group(3)
        if digits is None:
            return _YAML_SHORT_ESCAPES.get(match.group(4), match.group(4))
        cp = int(digits, 16)
        return chr(cp) if cp <= 0x10FFFF else "\ufffd"

    return _YAML_ESCAPE_RE.sub(value, token)


def _decode_json_string(token: str) -> str | None:
    try:
        return json.loads(token, strict=False)
    except ValueError:
        return None


def _is_json(body: str) -> bool:
    if body.startswith("{"):
        return True
    if not body.startswith("["):
        return False
    if re.match(r"\[\s*[\"{]", body):
        return True
    # "[" also opens a Markdown link, so other arrays must parse.
    try:
        json.loads(body)
    except (ValueError, RecursionError):
        return False
    return True


def _escaped_strings(text: str):
    """Yield (offset, decoded value) for strings whose escapes hide content.

    A loader decodes these strings before a model reads them, so the file's
    own characters are not what is delivered (SEC-050). Plain prose that
    merely mentions an escape is outside both forms and is not decoded.
    """
    front = re.match(r"\ufeff?---[ \t]*\r?\n", text)
    if front:
        end = re.compile(r"^(?:---|\.\.\.)[ \t]*\r?$", re.MULTILINE).search(text, front.end())
        yield from _escaped_yaml_strings(text, front.end(), end.start() if end else len(text))
    elif _is_json(text.lstrip("\ufeff \t\r\n")):
        for match in QUOTED_STRING_RE.finditer(text):
            if match.group(1) and "\\" in match.group():
                decoded = _decode_json_string(match.group())
                if decoded is not None:
                    yield match.start(), decoded


_YAML_PROPERTY_RE = re.compile(r"(?:[!&][^\s\[\]{},]*(?:[ \t]+|(?=[\r\n]|\Z)))+")
_YAML_DOUBLE_RE = re.compile(r'"(?P<value>(?:[^"\\]|\\.)*)(?:"|\\?\Z)', re.DOTALL)
_YAML_SINGLE_RE = re.compile(r"'(?:[^']|'')*'")
_YAML_BLOCK_RE = re.compile(r"[|>][0-9+\-]{0,2}[ \t]*(?:#[^\n]*)?\r?(?:\n|\Z)")
# A plain scalar runs to a key's colon, a comment or the end of the line, and
# inside brackets also to the next indicator.
_YAML_PLAIN_RE = re.compile(r":(?=[ \t\r\n]|\Z)|[ \t]#|\n")
_YAML_PLAIN_FLOW_RE = re.compile(r":(?=[ \t\r\n,\[\]{}\"']|\Z)|[ \t\n]#|[,\[\]{}]")


def _fold_yaml_lines(raw: str) -> str:
    """Join the lines of a double-quoted scalar as a loader does."""
    parts: list[str] = []
    for number, line in enumerate(raw.split("\n")):
        if number:
            line = line.lstrip(" \t")
        line = line.rstrip(" \t\r")
        # An odd number of trailing backslashes escapes the line break.
        if (len(line) - len(line.rstrip("\\"))) % 2:
            parts.append(line[:-1])
        else:
            parts.append(line + " ")
    return "".join(parts)


def _escaped_yaml_strings(text: str, start: int, end: int):
    """Decode double-quoted scalars in one pass over the front matter.

    Comments, block, single-quoted and plain scalars keep their backslashes
    when loaded, so they are stepped over, and a quote inside one of them does
    not open a string. A quoted scalar that is never closed runs to the end.
    """
    body = text[start:end]
    size = len(body)
    position = 0
    line_start = 0
    depth = 0  # open flow brackets
    owner = -1  # column of the key or dash the current value belongs to
    plain = False  # inside a plain scalar that may continue on the next line
    single_closes = True
    node = (-1, 0)  # where a tag or anchor ended, and the column it began at
    while position < size:
        ch = body[position]
        if ch == "\n":
            position += 1
            line_start = position
            while position < size and body[position] == " ":
                position += 1
            if position < size and body[position] not in "\r\n" and not depth:
                if plain and position - line_start > owner:
                    newline = body.find("\n", position)
                    comment = body.find(" #", position, newline if newline >= 0 else size)
                    plain = comment < 0
                    position = newline if newline >= 0 else size
                    continue
                plain = False
                owner = position - line_start
            continue
        if ch in " \t\r":
            position += 1
            continue
        if ch == "#" and (position == 0 or body[position - 1] in " \t\n"):
            newline = body.find("\n", position)
            position = newline if newline >= 0 else size
            plain = False
            continue
        if depth and plain and ch not in ",[]{}":
            match = _YAML_PLAIN_FLOW_RE.search(body, position)
            position = match.start() + (0 if match.group() in tuple(",[]{}") else 1) if match else size
            plain = bool(match) and match.group() not in {":"} and match.group()[-1:] != "#" and match.group() not in tuple(",[]{}")
            continue
        if ch in "[{":
            depth, plain, position = depth + 1, False, position + 1
            continue
        if depth and ch in "]},":
            depth, plain, position = depth - (ch != ","), False, position + 1
            continue
        if ch in "-?:" and body[position + 1:position + 2] in {" ", "\t", "\r", "\n", ""}:
            if not depth and ch != ":":
                owner = position - line_start
            plain, position = False, position + 1
            continue
        if ch == ":" and depth:
            plain, position = False, position + 1
            continue
        properties = _YAML_PROPERTY_RE.match(body, position)
        if properties:
            node = (properties.end(), position - line_start)
            position = properties.end()
            continue
        if ch == '"':
            match = _YAML_DOUBLE_RE.match(body, position)
            raw = match.group("value")
            if not depth and body[match.end():match.end() + 80].lstrip(" \t")[:1] == ":":
                owner = node[1] if node[0] == position else position - line_start
            if "\\" in raw:
                yield start + match.start("value"), _decode_yaml_string(_fold_yaml_lines(raw))
            position = match.end()
            newline = body.rfind("\n", match.start(), position)
            line_start = newline + 1 if newline >= 0 else line_start
            continue
        if ch == "'" and single_closes:
            match = _YAML_SINGLE_RE.match(body, position)
            if match:
                if not depth and body[match.end():match.end() + 80].lstrip(" \t")[:1] == ":":
                    owner = node[1] if node[0] == position else position - line_start
                position = match.end()
                newline = body.rfind("\n", match.start(), position)
                line_start = newline + 1 if newline >= 0 else line_start
                continue
            single_closes = False  # nothing later closes one either
        if ch in "|>" and not depth and _YAML_BLOCK_RE.match(body, position):
            position = body.find("\n", position)
            while 0 <= position < size:
                line_start = position + 1
                newline = body.find("\n", line_start)
                line = body[line_start:newline if newline >= 0 else size]
                if line.strip() and len(line) - len(line.lstrip(" ")) <= owner:
                    break
                position = newline
            if position < 0:
                return
            continue
        # A plain scalar, which may turn out to be a key.
        column = node[1] if node[0] == position else position - line_start
        match = (_YAML_PLAIN_FLOW_RE if depth else _YAML_PLAIN_RE).search(body, position)
        if match is None:
            return
        found = match.group()
        if found == ":":
            if not depth:
                owner = column
            position, plain = match.end(), False
        elif found == "\n":
            position, plain = match.start(), True
        elif found[-1] == "#":
            position, plain = match.start() + 1, False
        else:
            position, plain = match.start(), False


def scan_text(text: str, surface: str) -> list[ScanFinding]:
    """Check every character of one decoded surface."""
    index = LineIndex(text)
    findings = _run_channels(text, surface)
    seen = {(finding.id, finding.line) for finding in findings}
    for offset, decoded in _escaped_strings(text):
        line, column = index.position(offset)
        for finding in _run_channels(decoded, surface, file_start=False):
            if (finding.id, line) in seen:
                continue
            seen.add((finding.id, line))
            finding.line, finding.column, finding.offset = line, column, offset
            finding.message += " (after decoding an escaped string)"
            findings.append(finding)
    findings.sort(key=lambda finding: (finding.offset if finding.offset is not None else 0, finding.id))
    return findings


def scan_bytes(data: bytes, surface: str, *, truncated: bool = False) -> SurfaceReport:
    digest = hashlib.sha256(data).hexdigest()
    if b"\x00" in data:
        return SurfaceReport(
            surface=surface,
            sha256=digest,
            size=len(data),
            skipped="binary content (NUL bytes); not scanned",
        )
    # Bytes that are not UTF-8 have no agreed character. A terminal may act on
    # one (0x9B starts an escape sequence), so the surface cannot be clean.
    try:
        text, undecodable = data.decode("utf-8"), False
    except UnicodeDecodeError as exc:
        text = data.decode("utf-8", errors="ignore")
        # A cut at the size limit can fall inside a character.
        undecodable = not (truncated and exc.reason == "unexpected end of data" and exc.end == len(data))
    return SurfaceReport(
        surface=surface, sha256=digest, size=len(data), findings=scan_text(text, surface),
        visible_non_ascii=sum(1 for _ in VISIBLE_NON_ASCII_RE.finditer(text)), undecodable=undecodable,
    )


def scan_file(path: Path, surface: str | None = None) -> SurfaceReport:
    # Read one byte past the limit: enough to know the file is larger without
    # loading it, so a huge or sparse file cannot exhaust memory.
    with path.open("rb") as handle:
        data = handle.read(MAX_LOCAL_BYTES + 1)
    truncated = len(data) > MAX_LOCAL_BYTES
    report = scan_bytes(data[:MAX_LOCAL_BYTES], surface or str(path), truncated=truncated)
    report.truncated = truncated
    return report


def directory_surfaces(root: Path) -> tuple[list[Path], list[Path]]:
    """Known instruction-surface files under root, and the links not followed.

    A scanned tree is untrusted. A surface name that is a symbolic link, or
    that resolves outside the tree through a linked directory, is not read:
    following it would put another file's size, hash and excerpts into the
    report of a repository that does not contain it.
    """
    matches: list[Path] = []
    not_followed: list[Path] = []
    try:
        resolved_root = root.resolve()
    except OSError:
        resolved_root = root
    for path in sorted(root.rglob("*")):
        relative_parts = path.relative_to(root).parts
        if any(part in SKIP_DIRS for part in relative_parts[:-1]):
            continue
        name = path.name.lower()
        if not (name in SURFACE_FILENAMES or name.endswith(SURFACE_SUFFIXES)):
            continue
        if path.is_symlink():
            not_followed.append(path)
            continue
        if not path.is_file():
            continue
        try:
            path.resolve().relative_to(resolved_root)
        except (OSError, ValueError):
            not_followed.append(path)
            continue
        matches.append(path)
    return matches, not_followed


def iter_directory_surfaces(root: Path) -> list[Path]:
    """Known instruction-surface files under root, skipping vendored trees."""
    return directory_surfaces(root)[0]


_HTML_START_RE = re.compile(rb"(?:\xef\xbb\xbf)?\s*(?:<!doctype\s+html|<html[\s>])", re.IGNORECASE)


def _scan_response(fetched, requested: str, *, probe: bool) -> SurfaceReport:
    """Scan a response, and say so when it is not the file that was asked for.

    A sign-in page or a catch-all route answers 200 with HTML for any path.
    Reporting that as clean would vouch for a file that was never read
    (SEC-056). Findings in such a page are still reported.
    """
    report = scan_bytes(fetched.body, fetched.final_url)
    asked, answered = urlsplit(requested), urlsplit(fetched.final_url)
    content_type = (getattr(fetched, "headers", None) or {}).get("content-type", "").split(";")[0].strip().lower()
    is_html = content_type in ("text/html", "application/xhtml+xml") or bool(_HTML_START_RE.match(fetched.body[:512]))
    if report.findings or report.skipped is not None:
        return report
    if is_html and not asked.path.lower().endswith((".html", ".htm")):
        report.skipped = "the server returned an HTML page, not the requested file"
    elif probe and answered.path != asked.path:
        report.skipped = "the server redirected to a different path"
    return report


def _fetch_surface(url: str) -> SurfaceReport:
    try:
        fetched = gf.safe_fetch(url)
    except gf.FetchError as exc:
        raise ScanError(f"fetch failed for {url}: {exc.message} ({exc.code})")
    if fetched.status != 200:
        raise ScanError(f"fetch failed for {url}: HTTP {fetched.status}")
    return _scan_response(fetched, url, probe=False)


def scan_url(
    target: str,
    reports: list[SurfaceReport],
    fetch_notes: list[str],
    emit: "callable[[SurfaceReport], None] | None" = None,
) -> None:
    """Scan an https URL; bare origins probe common instruction surfaces."""
    try:
        parts = urlsplit(target)
        hostname = parts.hostname
        parts.port  # raises ValueError for a malformed or out-of-range port
    except ValueError:
        raise ScanError("the URL could not be parsed")
    if parts.scheme != "https":
        raise ScanError("only https URLs are supported")
    if "@" in parts.netloc:
        # Credentials in a URL are never sent by the fetcher, and the URL is
        # written to the report and to logs. Refuse without echoing it.
        raise ScanError("the URL must not contain a user name or password")
    if not hostname:
        raise ScanError("the URL has no host")
    bare_origin = parts.path in ("", "/") and not parts.query

    if not bare_origin:
        report = _fetch_surface(target)
        reports.append(report)
        if emit:
            emit(report)
        return

    origin = f"https://{parts.netloc}"
    for probe_path in ORIGIN_PROBE_PATHS:
        probe_url = origin + probe_path
        try:
            fetched = gf.safe_fetch(probe_url)
        except gf.FetchError as exc:
            fetch_notes.append(f"{probe_url}: {exc.message} ({exc.code})")
            continue
        if fetched.status in ABSENT_STATUSES:
            continue
        if fetched.status != 200:
            # The path answered, but not with its content: a 403 or 500 says
            # nothing about what a reader with access would be served.
            fetch_notes.append(f"{probe_url}: HTTP {fetched.status}, not read")
            continue
        report = _scan_response(fetched, probe_url, probe=True)
        reports.append(report)
        if emit:
            emit(report)
    if not reports:
        raise ScanError(
            f"no instruction surfaces reachable at {origin} "
            f"(probed {len(ORIGIN_PROBE_PATHS)} common paths)"
        )


def incomplete_count(
    reports: list[SurfaceReport],
    fetch_notes: list[str],
    not_followed: list[str] | None = None,
) -> int:
    """Surfaces this scan found or probed and did not read in full."""
    return sum(1 for report in reports if report.incomplete) + len(fetch_notes) + len(not_followed or [])


def output_for(
    target: str,
    reports: list[SurfaceReport],
    fetch_notes: list[str],
    not_followed: list[str] | None = None,
) -> dict[str, object]:
    findings = [finding.as_dict() for report in reports for finding in report.findings]
    severity_counts = {"error": 0, "warning": 0, "info": 0}
    for report in reports:
        for finding in report.findings:
            severity_counts[finding.severity] = severity_counts.get(finding.severity, 0) + 1
    result: dict[str, object] = {
        "scanner": {
            "name": SCANNER_NAME,
            "version": GUIDECHECK_VERSION,
            "profile": SCAN_PROFILE,
            "not_checked": list(NOT_CHECKED),
        },
        "target": target,
        "surfaces": [report.as_dict() for report in reports],
        "findings": findings,
        "summary": {
            "surfaces_scanned": len(reports),
            # Surfaces counted above whose bytes were skipped or only partly
            # read, plus links that were not followed and probed URLs that
            # failed or answered with an error status. Zero means every
            # discovered surface was read in full.
            "surfaces_incomplete": incomplete_count(reports, fetch_notes, not_followed),
            "findings": len(findings),
            "errors": severity_counts["error"],
            "warnings": severity_counts["warning"],
            "info": severity_counts["info"],
        },
    }
    if fetch_notes:
        result["fetch_notes"] = fetch_notes
    if not_followed:
        result["links_not_followed"] = list(not_followed)
    return result


def _visible_note(report: SurfaceReport) -> str:
    if not report.visible_non_ascii:
        return ""
    return f" ({report.visible_non_ascii} visible character(s) outside ASCII, which a Level 2 guide may not use)"


def print_report(report: SurfaceReport) -> None:
    surface = printable_label(report.surface)
    if report.skipped is not None:
        print(f"{surface}: skipped ({report.skipped})")
        return
    partial = f" in the first {report.size} bytes; the rest of the file was not scanned" if report.truncated else ""
    if report.undecodable:
        partial += "; some bytes are not UTF-8 and were not checked"
    if not report.findings:
        print(f"{surface}: no findings{partial}{_visible_note(report)}")
        return
    print(f"{surface}: {len(report.findings)} finding(s){partial}{_visible_note(report)}")
    for finding in report.findings:
        location = ""
        if finding.line is not None:
            location = f" (line {finding.line}, col {finding.column})"
        print(f"  [{finding.severity}] {finding.id}{location}")
        print(f"      {finding.message}")
        if finding.evidence:
            print(f"      evidence: {finding.evidence}")


_OPTIONS = {"-h", "--help", "--json", "--pretty", "--"}


def _targets_are_not_options(argv: list[str]) -> list[str]:
    """Keep a path that begins with a dash from being read as an option.

    `scan -h/AGENTS.md` used to print help and exit 0 without scanning. Any
    argument that is not exactly a known option is a target, so it is given a
    `./` prefix before parsing. A file named exactly like an option still
    needs `--` in front of it.
    """
    normalized: list[str] = []
    literal = False
    for argument in argv:
        if literal or argument in _OPTIONS or not argument.startswith("-"):
            literal = literal or argument == "--"
            normalized.append(argument)
        else:
            normalized.append("./" + argument)
    return normalized


def parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="guidecheck scan",
        allow_abbrev=False,
        epilog="Put -- before a target whose name is exactly an option, for example: scan -- --help",
        description=(
            "Check the characters of an instruction surface (file, directory, or "
            "https URL) for ones a reader does not see: invisible Unicode, "
            "control characters, and ANSI escape sequences. HTML comments, "
            "hidden HTML or CSS, and wording are not checked. Visible characters "
            "outside ASCII are counted and are not findings. Exit status 0 means every "
            "discovered surface was read in full and no such character was "
            "found; it does not mean the input is safe. Exit status 1 means "
            "something was found, 2 means a usage or fetch error, and 3 means "
            "nothing was found but some surface was skipped, truncated, not UTF-8, not "
            "followed or not fetched, so the result is inconclusive. A "
            "directory scan reads only these names, outside vendored and build "
            "folders: " + ", ".join(sorted(SURFACE_FILENAMES)) + ", *"
            + ", *".join(SURFACE_SUFFIXES) + "."
        ),
    )
    parser.add_argument("target", help="File path, directory, or https URL")
    parser.add_argument("--json", action="store_true", help="Emit JSON output")
    parser.add_argument("--pretty", action="store_true", help="Pretty-print JSON output")
    return parser.parse_args(_targets_are_not_options(argv))


def main(argv: list[str] | None = None) -> int:
    args = parse_args(sys.argv[1:] if argv is None else argv)
    target: str = args.target
    emit = None if args.json else print_report

    reports: list[SurfaceReport] = []
    fetch_notes: list[str] = []
    not_followed: list[str] = []
    try:
        if target.startswith(("https://", "http://")):
            scan_url(target, reports, fetch_notes, emit)
        else:
            path = Path(target)
            if path.is_dir():
                surfaces, links = directory_surfaces(path)
                not_followed = [str(link) for link in links]
                if not surfaces:
                    detail = f" ({len(links)} symbolic link(s) were not followed)" if links else ""
                    raise ScanError(f"no known instruction surfaces found under {path}{detail}")
                for surface_path in surfaces:
                    report = scan_file(surface_path)
                    reports.append(report)
                    if emit:
                        emit(report)
            elif path.is_file():
                report = scan_file(path)
                reports.append(report)
                if emit:
                    emit(report)
            else:
                raise ScanError(f"target not found: {target}")
    except ScanError as exc:
        print(printable_label(f"guidecheck scan: {exc}"), file=sys.stderr)
        return EXIT_ERROR

    total = sum(len(report.findings) for report in reports)
    if args.json:
        indent = 2 if args.pretty else None
        print(json.dumps(output_for(target, reports, fetch_notes, not_followed), indent=indent, sort_keys=bool(indent)))
    else:
        for note in fetch_notes:
            print(printable_label(f"note: {note}"))
        for link in not_followed:
            print(printable_label(f"note: {link}: symbolic link, not followed and not scanned"))
        print(COVERAGE)
        surfaces_word = "surface" if len(reports) == 1 else "surfaces"
        if total:
            print(f"\n{total} finding(s) across {len(reports)} {surfaces_word}.")
        else:
            print(f"\nNo findings across {len(reports)} {surfaces_word}.")
    incomplete = incomplete_count(reports, fetch_notes, not_followed)
    if not args.json and incomplete:
        how = "could not be fetched or were not read in full" if fetch_notes else "were skipped, truncated, not UTF-8 or not followed"
        print(f"{incomplete} surface(s) {how}; this result does not cover them.")
    if total:
        return EXIT_FINDINGS
    return EXIT_INCONCLUSIVE if incomplete else EXIT_CLEAN


if __name__ == "__main__":
    raise SystemExit(main())
