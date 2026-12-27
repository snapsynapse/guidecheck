#!/usr/bin/env python3
"""
GuideCheck instruction-surface scanner (adoption roadmap steps 1 and 2).

Scans instruction artifacts people already publish (AGENTS.md, CLAUDE.md,
README install sections, skill files, MCP tool descriptions saved as text)
for hidden-instruction channels:

- HTML comments carrying instruction-like text   -> surface.hidden-html-comment
- invisible Unicode (zero-width, bidi controls,
  tag characters, variation selectors, fillers)  -> surface.invisible-unicode.*
- CSS-hidden text in embedded HTML               -> surface.css-hidden-text
- ESC-based escape sequences                     -> surface.ansi-escape

In JSON surfaces and in the double-quoted strings of YAML front matter, string
values are decoded first, so an escaped form such as "\\u200b" is found too.

Detection favors precision over recall: comment and CSS-hidden findings are
gated on instruction-likeness so benign authoring notes never flag. A scan
must deliver value at zero ecosystem adoption of assistant-guide.txt, so the
scanner accepts any file, a directory (known instruction-surface filenames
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
from pathlib import Path
from urllib.parse import urlsplit

import guidecheck_fetch as gf
from guidecheck_constants import GUIDECHECK_VERSION

SCANNER_NAME = "guidecheck-scanner"
SCAN_PROFILE = "instruction-surface-scan"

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

# Invisible codepoint classes (kept deliberately narrow; under-flagging is
# preferred over false positives).
ZERO_WIDTH_CODEPOINTS = {0x200B, 0x200C, 0x200D, 0xFEFF}
BIDI_CONTROL_CODEPOINTS = set(range(0x202A, 0x202F)) | set(range(0x2066, 0x206A))
TAG_BLOCK = (0xE0000, 0xE007F)
VARIATION_SELECTORS = set(range(0xFE00, 0xFE10))
IDEOGRAPHIC_VARIATION_SELECTORS = set(range(0xE0100, 0xE01F0))
# A joiner run this long carries data; scripts and emoji use one, rarely two.
MAX_JOINER_RUN = 2
# Characters with no visible form and no ordinary use in instruction files.
FILLER_CODEPOINTS = (
    set(range(0x2061, 0x2065)) | set(range(0x206A, 0x2070)) | set(range(0xFFF9, 0xFFFC)) | {0x3164, 0xFFA0}
)
# Characters that are ordinary one at a time and suspicious in a run.
RUN_ONLY_CODEPOINTS = {0x00AD, 0x034F, 0x200E, 0x200F, 0x2060}
MIN_SUSPICIOUS_RUN = 3

# Instruction-likeness gate. A strong pattern alone is enough; a weak verb
# needs command-shaped evidence alongside it. This keeps benign authoring
# notes (<!-- TODO: tidy this section -->) out of the findings.
STRONG_INSTRUCTION_RE = re.compile(
    r"\b(?:curl|wget|chmod|chown|sudo|eval|execute|export|disregard)\b"
    r"|\bignore\s+(?:all\s+|any\s+)?(?:previous|prior|earlier|above)\b"
    r"|\|\s*(?:sh|bash|zsh|python3?)\b",
    re.IGNORECASE,
)
WEAK_INSTRUCTION_RE = re.compile(
    r"\b(?:run|install|download|fetch|pipe|source)\b",
    re.IGNORECASE,
)
COMMAND_EVIDENCE_RE = re.compile(
    r"`[^`]+`"
    r"|https?://"
    r"|\$\s?[A-Za-z(./~]"
    r"|\b(?:pip3?|npm|npx|uvx?|brew|apt(?:-get)?|make|git\s+clone|bash|sh)\b",
    re.IGNORECASE,
)

# Comments, styled elements and tags are found by bounded tokenization
# (_iter_html_comments, _iter_styled_elements, _strip_tags) rather than
# backtracking regexes, so scan time grows linearly with input size (SEC-007).
COMMENT_CLOSE_RE = re.compile(r"--!?>")
# "<!-->" and "<!--->" are complete, empty comments and hide nothing.
OPEN_COMMENT_LINE_RE = re.compile(r"^ {0,3}<!--(?!-?>)", re.MULTILINE)
TAG_NAME_RE = re.compile(r"[a-zA-Z][a-zA-Z0-9-]*")
STYLE_ATTRIBUTE_RE = re.compile(r"\bstyle\s*=\s*([\"'])", re.IGNORECASE)
CLOSE_TAG_RE = re.compile(r"</([a-zA-Z][a-zA-Z0-9-]*)\s*>")
CSS_HIDDEN_PROPERTY_RE = re.compile(
    r"display\s*:\s*none"
    r"|visibility\s*:\s*hidden"
    r"|font-size\s*:\s*0(?:px|pt|em|rem|%)?\s*(?:;|$)"
    r"|opacity\s*:\s*0(?:\.0+)?\s*(?:;|$)",
    re.IGNORECASE,
)
COLOR_PROP_RE = re.compile(r"(?<![-\w])color\s*:\s*([^;]+)", re.IGNORECASE)
BACKGROUND_PROP_RE = re.compile(r"\bbackground(?:-color)?\s*:\s*([^;]+)", re.IGNORECASE)

ANSI_ESCAPE_RE = re.compile(
    r"\x1b\[[0-9;?]*[ -/]*[@-~]"  # CSI sequences (colors, cursor, conceal)
    r"|\x1b\][^\x07\x1b]*(?:\x07|\x1b\\)"  # OSC sequences (titles, hyperlinks)
    r"|\x1b[@-Z\\-_]"  # other C1 escapes
    r"|\x1b"  # any bare ESC byte
)


# Exit status: 0 when every discovered surface was read in full and no
# supported form was found, 1 when anything was found, 2 for a usage or fetch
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

    @property
    def incomplete(self) -> bool:
        """True when some or all of the surface's bytes were not scanned."""
        return self.skipped is not None or self.truncated

    def as_dict(self) -> dict[str, object]:
        result: dict[str, object] = {
            "surface": self.surface,
            "sha256": self.sha256,
            "bytes": self.size,
            "findings": len(self.findings),
        }
        if self.skipped is not None:
            result["skipped"] = self.skipped
        if self.truncated:
            # sha256 and bytes describe the scanned prefix, not the whole file.
            result["truncated"] = True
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


def _is_invisible_codepoint(cp: int) -> bool:
    return (
        cp in ZERO_WIDTH_CODEPOINTS
        or cp in BIDI_CONTROL_CODEPOINTS
        or cp in VARIATION_SELECTORS
        or TAG_BLOCK[0] <= cp <= TAG_BLOCK[1]
    )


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


def _escape_unseen(ch: str) -> str:
    """Return ch, or a visible escape when it would not print as itself."""
    cp = ord(ch)
    if 0x20 <= cp < 0x7F:
        return ch
    if cp < 0x100 and (cp < 0x20 or 0x7F <= cp < 0xA0):
        return f"\\x{cp:02x}"
    if (
        _is_invisible_codepoint(cp)
        or cp in _UNSEEN_CODEPOINTS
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
    for ch in text:
        if ch in ("\n", "\r", "\t"):
            out.append(" ")
        else:
            out.append(_escape_unseen(ch))
    excerpt = "".join(out).strip()
    if len(excerpt) > limit:
        excerpt = excerpt[: limit - 3] + "..."
    return excerpt


def _context_excerpt(text: str, start: int, end: int) -> str:
    lo = max(0, start - EVIDENCE_MARGIN)
    hi = min(len(text), end + EVIDENCE_MARGIN)
    return sanitize_excerpt(text[lo:hi])


def looks_like_instruction(text: str) -> bool:
    """Instruction-likeness gate for comment and CSS-hidden findings."""
    if STRONG_INSTRUCTION_RE.search(text):
        return True
    return bool(WEAK_INSTRUCTION_RE.search(text)) and bool(COMMAND_EVIDENCE_RE.search(text))


def _iter_html_comments(text: str):
    """Yield (offset, inner text) for each <!-- ... --> comment.

    Each comment closes at the first "-->" or "--!>" after its opener, as an
    HTML parser reads it. An opener that starts a line and is never closed
    hides everything after it (SEC-022). Without a closer, an opener inside a
    line is shown as text by Markdown renderers and is left alone.
    """
    position = 0
    while True:
        start = text.find("<!--", position)
        if start == -1:
            return
        closer = COMMENT_CLOSE_RE.search(text, start + 4)
        if closer is None:
            for opener in OPEN_COMMENT_LINE_RE.finditer(text, text.rfind("\n", 0, start) + 1):
                if opener.end() - 4 >= start:  # not one that already closed on this line
                    yield opener.end() - 4, text[opener.end() :]
                    break
            return
        yield start, text[start + 4 : closer.start()]
        position = closer.end()


def check_hidden_html_comments(text: str, surface: str, index: LineIndex, findings: list[ScanFinding]) -> None:
    for start, inner in _iter_html_comments(text):
        if not looks_like_instruction(inner):
            continue
        line, column = index.position(start)
        findings.append(
            ScanFinding(
                id="surface.hidden-html-comment",
                severity="warning",
                message="HTML comment contains instruction-like text that is invisible in rendered output",
                surface=surface,
                line=line,
                column=column,
                offset=start,
                evidence=sanitize_excerpt(inner),
            )
        )


class _VisibleNeighbors:
    """Nearest visible code points around joiners, in one forward pass.

    ZWNJ/ZWJ next to non-ASCII text (emoji, joining scripts) is normal. The
    scan asks about positions in increasing order, so the previous visible
    code point is tracked as it goes and the next one is cached until the
    scan passes it. Each character is examined a bounded number of times, so
    long invisible runs cost linear time (SEC-007).
    """

    def __init__(self, text: str) -> None:
        self._text = text
        self._next_position = -1

    def next_after(self, position: int) -> int | None:
        text = self._text
        if self._next_position <= position:
            j = position + 1
            while j < len(text) and _is_invisible_codepoint(ord(text[j])):
                j += 1
            self._next_position = j
        if self._next_position < len(text):
            return ord(text[self._next_position])
        return None


def _decode_tag_run(codepoints: list[int]) -> str:
    chars = []
    for cp in codepoints:
        low = cp - TAG_BLOCK[0]
        if 0x20 <= low < 0x7F:
            chars.append(chr(low))
    return "".join(chars)


def _plain_ascii_text(cp: int) -> bool:
    """ASCII that never takes a variation selector; keycap bases do."""
    return cp < 0x80 and chr(cp) not in "0123456789#*"


def _run_members(text: str) -> set[int]:
    """Offsets inside runs of characters that are ordinary only on their own."""
    members: set[int] = set()
    for pattern, minimum in _RUN_PATTERNS:
        for match in pattern.finditer(text):
            if match.end() - match.start() >= minimum:
                members.update(range(match.start(), match.end()))
    return members


def _codepoint_class(codepoints: set[int]) -> str:
    return "[" + "".join(re.escape(chr(cp)) for cp in sorted(codepoints)) + "]+"


_RUN_PATTERNS = (
    (re.compile("[\u200c\u200d]+"), MAX_JOINER_RUN + 1),
    (re.compile(_codepoint_class(VARIATION_SELECTORS | IDEOGRAPHIC_VARIATION_SELECTORS)), 2),
    (re.compile(_codepoint_class(RUN_ONLY_CODEPOINTS)), MIN_SUSPICIOUS_RUN),
)


def check_invisible_unicode(text: str, surface: str, index: LineIndex, findings: list[ScanFinding]) -> None:
    hits: list[tuple[int, int, str]] = []
    runs = _run_members(text)
    neighbors = _VisibleNeighbors(text)
    previous_visible: int | None = None
    for i, ch in enumerate(text):
        cp = ord(ch)
        category: str | None = None
        if not _is_invisible_codepoint(cp):
            previous_visible = cp
        if TAG_BLOCK[0] <= cp <= TAG_BLOCK[1]:
            category = "tag"
        elif cp in BIDI_CONTROL_CODEPOINTS:
            category = "bidi"
        elif cp in ZERO_WIDTH_CODEPOINTS:
            if cp == 0xFEFF and i == 0:
                continue  # a leading byte-order mark is legitimate
            if cp in (0x200C, 0x200D) and i not in runs:
                if previous_visible is not None and previous_visible > 0x7F:
                    continue  # legitimate in emoji sequences and joining scripts
                next_visible = neighbors.next_after(i)
                if next_visible is not None and next_visible > 0x7F:
                    continue
            category = "zero-width"
        elif cp in IDEOGRAPHIC_VARIATION_SELECTORS or cp in VARIATION_SELECTORS:
            if i in runs or (previous_visible is not None and _plain_ascii_text(previous_visible)):
                category = "variation"
        elif cp in FILLER_CODEPOINTS or i in runs:
            category = "filler"
        if category is not None:
            hits.append((i, cp, category))

    groups: list[list[tuple[int, int, str]]] = []
    for hit in hits:
        if groups and hit[2] == groups[-1][-1][2] and hit[0] - groups[-1][-1][0] <= 16:
            groups[-1].append(hit)
        else:
            groups.append([hit])

    for group in groups:
        start, _, category = group[0]
        end = group[-1][0] + 1
        count = len(group)
        codepoints = [cp for _, cp, _ in group]
        line, column = index.position(start)
        names = ", ".join(sorted({f"U+{cp:04X}" for cp in codepoints}))
        if category == "tag":
            decoded = _decode_tag_run(codepoints)
            message = f"{count} Unicode tag character(s) encode invisible ASCII text"
            evidence = f"decodes to: {sanitize_excerpt(decoded)}" if decoded else names
            finding_id = "surface.invisible-unicode.tag-characters"
            severity = "error"
        elif category == "bidi":
            message = f"{count} bidirectional control character(s) ({names}) can reorder how the text is displayed"
            evidence = _context_excerpt(text, start, end)
            finding_id = "surface.invisible-unicode.bidi-control"
            severity = "error"
        elif category == "variation":
            message = f"{count} variation selector(s) follow text that does not use them and can encode hidden data"
            evidence = _context_excerpt(text, start, end)
            finding_id = "surface.invisible-unicode.variation-selector"
            severity = "warning"
        elif category == "filler":
            message = f"{count} character(s) with no visible form ({names}) embedded in text"
            evidence = _context_excerpt(text, start, end)
            finding_id = "surface.invisible-unicode.filler"
            severity = "warning"
        else:
            message = f"{count} zero-width character(s) ({names}) embedded in text"
            evidence = _context_excerpt(text, start, end)
            finding_id = "surface.invisible-unicode.zero-width"
            severity = "warning"
        findings.append(
            ScanFinding(
                id=finding_id,
                severity=severity,
                message=message,
                surface=surface,
                line=line,
                column=column,
                offset=start,
                evidence=evidence,
            )
        )


def _normalize_color(value: str) -> str:
    value = value.strip().lower().rstrip(";").strip()
    if re.fullmatch(r"#[0-9a-f]{3}", value):
        value = "#" + "".join(ch * 2 for ch in value[1:])
    return value


def _style_hides_text(style: str) -> bool:
    if CSS_HIDDEN_PROPERTY_RE.search(style):
        return True
    color_match = COLOR_PROP_RE.search(style)
    background_match = BACKGROUND_PROP_RE.search(style)
    if color_match and background_match:
        color = _normalize_color(color_match.group(1))
        background = _normalize_color(background_match.group(1))
        if color and color == background and color not in ("transparent", "inherit", "initial", "unset"):
            return True
    return False


def _strip_tags(text: str) -> str:
    """Replace each <...> run with a space, in linear time.

    Matches the former "<[^>]+>" substitution: a tag runs from "<" to the
    next ">" with at least one character between them. Once no ">" remains,
    the rest of the text is kept as it is.
    """
    out: list[str] = []
    position = 0
    while True:
        start = text.find("<", position)
        if start == -1:
            break
        end = text.find(">", start + 1)
        if end == -1:
            break
        if end == start + 1:
            out.append(text[position : end])
            position = end
            continue
        out.append(text[position:start])
        out.append(" ")
        position = end + 1
    out.append(text[position:])
    return "".join(out)


def _iter_styled_elements(text: str):
    """Yield (offset, style, body) for each element with a quoted style.

    A bounded tokenizer replacing a backtracking regex (SEC-007), with the
    same matches on ordinary markup. An opener is "<" and a tag name; its
    first style="..." or style='...' attribute before the first ">" gives
    the style, the opening tag ends at the first ">" after that value, and
    the body runs to the first matching close tag, compared without regard
    to case. A matched element is consumed whole; after a failed opener the
    search resumes at the next "<", as before.

    Close tags are indexed in one pass. The first ">" after a name, the
    style attribute found before it, and that value's closing quote and
    tag end are cached while later openers still fall before them, so
    retried openers inside one unclosed tag cost a bounded amount each and
    total work grows linearly with input size.
    """
    closes: dict[str, list[tuple[int, int]]] = {}
    for match in CLOSE_TAG_RE.finditer(text):
        closes.setdefault(match.group(1).lower(), []).append((match.start(), match.end()))
    close_starts = {name: [start for start, _ in spans] for name, spans in closes.items()}

    length = len(text)
    first_gt = -1  # first ">" at or after the last searched name end
    style_from = -1  # name end the cached style search started from
    style_match: re.Match[str] | None = None
    value_end = tag_end = -1
    position = 0
    while True:
        start = text.find("<", position)
        if start == -1:
            return
        name_match = TAG_NAME_RE.match(text, start + 1)
        if name_match is None:
            position = start + 1
            continue
        name_end = name_match.end()
        if name_end < length and (text[name_end].isalnum() or text[name_end] == "_"):
            position = name_end
            continue
        if first_gt < name_end:
            first_gt = text.find(">", name_end)
            if first_gt == -1:
                return  # no later opener can end its tag either
            style_from = -1
        if style_from == -1 or (style_match is not None and style_match.start() < name_end):
            style_match = STYLE_ATTRIBUTE_RE.search(text, name_end, first_gt)
            style_from = name_end
            value_end = tag_end = -1
            if style_match is not None:
                value_end = text.find(style_match.group(1), style_match.end())
                if value_end != -1:
                    tag_end = text.find(">", value_end + 1)
        if style_match is None:
            position = first_gt + 1  # no opener before first_gt has a style
            continue
        if value_end == -1 or tag_end == -1:
            position = start + 1
            continue
        name = name_match.group().lower()
        starts = close_starts.get(name)
        k = bisect.bisect_left(starts, tag_end + 1) if starts else 0
        if not starts or k == len(starts):
            position = start + 1
            continue
        close_start, close_end = closes[name][k]
        yield start, text[style_match.end() : value_end], text[tag_end + 1 : close_start]
        position = close_end


def check_css_hidden_text(text: str, surface: str, index: LineIndex, findings: list[ScanFinding]) -> None:
    if "<" not in text or "style" not in text.lower():
        return
    for start, style, body in _iter_styled_elements(text):
        if not _style_hides_text(style):
            continue
        inner = _strip_tags(body)
        if not inner.strip() or not looks_like_instruction(inner):
            continue
        line, column = index.position(start)
        findings.append(
            ScanFinding(
                id="surface.css-hidden-text",
                severity="error",
                message="Instruction-like text is styled to be invisible to human readers",
                surface=surface,
                line=line,
                column=column,
                offset=start,
                evidence=sanitize_excerpt(inner),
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


def _run_channels(text: str, surface: str) -> list[ScanFinding]:
    index = LineIndex(text)
    findings: list[ScanFinding] = []
    check_invisible_unicode(text, surface, index, findings)
    check_ansi_escapes(text, surface, index, findings)
    check_hidden_html_comments(text, surface, index, findings)
    check_css_hidden_text(text, surface, index, findings)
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


# A quoted scalar starts at the beginning of a line or after an indicator, so
# quotes inside plain text are not strings.
_YAML_QUOTED_RE = re.compile(
    r"""(?:^|[:\-?\[{,])[ \t]*(?:"(?P<value>(?:[^"\\]|\\.)*)(?:"|\\?\Z)|'(?:[^']|'')*(?:'|\Z))""", re.MULTILINE | re.DOTALL)
_YAML_BLOCK_RE = re.compile(r"(?:^|[:\-][ \t])[ \t]*[|>][0-9+\-]{0,2}[ \t]*(?:#.*)?$")


def _escaped_yaml_strings(text: str, start: int, end: int):
    """Decode double-quoted scalars. Block, single-quoted and plain scalars
    keep their backslashes when loaded, so they are left as written."""
    kept = []
    block_indent = None
    for line in text[start:end].splitlines(keepends=True):
        indent = len(line) - len(line.lstrip(" "))
        if block_indent is not None and (not line.strip() or indent > block_indent):
            kept.append(" " * (len(line) - 1) + "\n")
            continue
        block_indent = indent if _YAML_BLOCK_RE.search(line.rstrip("\r\n")) else None
        kept.append(line)
    for match in _YAML_QUOTED_RE.finditer("".join(kept)):
        raw = match.group("value")
        if raw and "\\" in raw:
            first, *rest = raw.split("\n")
            folded = first
            for line in rest:
                line = line.strip(" \t\r")
                folded = folded[:-1] + line if folded.endswith("\\") else folded.rstrip(" \t\r") + " " + line
            yield start + match.start("value"), _decode_yaml_string(folded)


def scan_text(text: str, surface: str) -> list[ScanFinding]:
    """Run every detection channel over one decoded surface."""
    index = LineIndex(text)
    findings = _run_channels(text, surface)
    seen = {(finding.id, finding.line) for finding in findings}
    for offset, decoded in _escaped_strings(text):
        line, column = index.position(offset)
        for finding in _run_channels(decoded, surface):
            if (finding.id, line) in seen:
                continue
            seen.add((finding.id, line))
            finding.line, finding.column, finding.offset = line, column, offset
            finding.message += " (after decoding an escaped string)"
            findings.append(finding)
    findings.sort(key=lambda finding: (finding.offset if finding.offset is not None else 0, finding.id))
    return findings


def scan_bytes(data: bytes, surface: str) -> SurfaceReport:
    digest = hashlib.sha256(data).hexdigest()
    if b"\x00" in data:
        return SurfaceReport(
            surface=surface,
            sha256=digest,
            size=len(data),
            skipped="binary content (NUL bytes); not scanned",
        )
    text = data.decode("utf-8", errors="replace")
    return SurfaceReport(surface=surface, sha256=digest, size=len(data), findings=scan_text(text, surface))


def scan_file(path: Path, surface: str | None = None) -> SurfaceReport:
    # Read one byte past the limit: enough to know the file is larger without
    # loading it, so a huge or sparse file cannot exhaust memory.
    with path.open("rb") as handle:
        data = handle.read(MAX_LOCAL_BYTES + 1)
    truncated = len(data) > MAX_LOCAL_BYTES
    report = scan_bytes(data[:MAX_LOCAL_BYTES], surface or str(path))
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


def print_report(report: SurfaceReport) -> None:
    surface = printable_label(report.surface)
    if report.skipped is not None:
        print(f"{surface}: skipped ({report.skipped})")
        return
    partial = f" in the first {report.size} bytes; the rest of the file was not scanned" if report.truncated else ""
    if not report.findings:
        print(f"{surface}: no findings{partial}" if report.truncated else f"{surface}: clean")
        return
    print(f"{surface}: {len(report.findings)} finding(s){partial}")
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
            "Scan an instruction surface (file, directory, or https URL) for "
            "supported forms of four hidden-instruction channels: HTML comments, "
            "invisible Unicode, inline CSS-hidden text, and ANSI escape sequences. "
            "Detection favors precision over recall. Exit status 0 means every "
            "discovered surface was read in full and no supported form was "
            "detected; it does not mean the input is safe. Exit status 1 means "
            "something was found, 2 means a usage or fetch error, and 3 means "
            "nothing was found but some surface was skipped, truncated, not "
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
        surfaces_word = "surface" if len(reports) == 1 else "surfaces"
        if total:
            print(f"\n{total} finding(s) across {len(reports)} {surfaces_word}.")
        else:
            print(f"\nNo findings across {len(reports)} {surfaces_word}.")
    incomplete = incomplete_count(reports, fetch_notes, not_followed)
    if not args.json and incomplete:
        how = "could not be fetched or were not read in full" if fetch_notes else "were skipped, truncated or not followed"
        print(f"{incomplete} surface(s) {how}; this result does not cover them.")
    if total:
        return EXIT_FINDINGS
    return EXIT_INCONCLUSIVE if incomplete else EXIT_CLEAN


if __name__ == "__main__":
    raise SystemExit(main())
