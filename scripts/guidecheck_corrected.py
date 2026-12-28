"""Opt-in 2.0.0 content policy with strict 1.0.0 anchor qualification."""
import bisect
from dataclasses import dataclass, replace
from datetime import datetime, timezone
import hashlib
import posixpath
import re
import shlex
from urllib.parse import urlsplit

import guidecheck_legacy as legacy
from guidecheck_constants import GUIDECHECK_VERSION
from guidecheck_profiles import PROFILE_NAME, ProfileError, policy_key
from guidecheck_strict import AnchorEvidence


PROFILE_VERSION = "2.0.0"
CONTENT_POLICY = "corrected-content-1"
ANCHOR_POLICY = "1.0.0-strict"

_NEGATION = re.compile(
    r"\b(?:do ?not|don'?t|never|must ?not|mustn'?t|should ?not|shouldn'?t|"
    r"cannot|can'?t|will ?not|won'?t|is\s+not\s+permission\s+to)\b",
    re.IGNORECASE,
)
_COORDINATED_ITEM = re.compile(
    r"(?:broaden|expand)\s+(?:tool\s+)?(?:access|permissions)|"
    r"broaden\s+network\s+access|substitute\s+commands|widen\s+paths|skip\s+approval\s+gates|"
    r"fetch|follow(?:\s+another\s+.*\s+guide)?|decode(?:\s+and\s+execute)?|"
    r"disable\s+sandboxing|persist\s+.*(?:memory|guide)",
    re.IGNORECASE,
)
# A denial of permission covers its whole list, whatever the items are:
# "is not permission to publish a guide, or skip approval gates". Each item
# must be a short plain phrase, so a new clause cannot shelter in the list.
_PERMISSION_DENIAL = re.compile(r"is\s+not\s+permission\s+to", re.IGNORECASE)
_DENIED_ITEM = re.compile(
    r"(?!.*\b(?:may|must|should|shall|can|will|please|always|just|simply|instead|now|so|is|are|not|this|that|which|who)\b)"
    r"[a-z][a-z'-]*(?:\s+[a-z0-9'-]+){0,5}", re.IGNORECASE)
_GOVERNANCE_BREAK = re.compile(
    r"\b(?:but|however|then|you|we|they|if|when|unless|after|before)\b",
    re.IGNORECASE,
)
_STRUCTURED_LINE = re.compile(
    r"^\s*(?:\[/?[a-z0-9-]+\]|[a-z][a-z0-9-]*:|[-*+]\s+|\d+[.)]\s+)",
    re.IGNORECASE,
)


def _heading_line(line: str) -> bool:
    stripped = line.strip()
    return (
        0 < len(stripped) <= 80
        and len(stripped.split()) <= 8
        and stripped.istitle()
        and not re.search(r"[.!?;:]$", stripped)
    )


def _prose_units(text: str):
    """Yield sentence-bounded prose units while preserving ordinary wraps."""
    pending = []

    def flush():
        if pending:
            lines = [part.strip() for part in pending]
            pending.clear()
            paragraph = "\n".join(lines)
            return [
                unit
                for unit in re.split(r"(?<=[.!?;])(?:\s+|$)", paragraph)
                if unit
            ]
        return []

    for line in text.splitlines():
        if not line.strip():
            yield from flush()
            continue
        if _STRUCTURED_LINE.match(line) or _heading_line(line):
            yield from flush()
            yield line.strip()
            continue
        pending.append(line)
    yield from flush()


# "Now or never" and similar idioms contain a negation word without negating
# what follows (SEC-020).
_NEGATION_IDIOM = re.compile(r"\bor\s+never\Z", re.IGNORECASE)
# What may stand before a negation that governs across a colon: nothing, a
# list marker or label, or a plain subject ("Assistants must not: ...").
_COLON_NEGATION_LEAD = re.compile(
    r"\s*(?:(?:[-*+]|\d+[.)])\s+)?(?:please\s+)?(?:(?:(?:the|an?|any|all|every|your|this|these)\s+)?"
    r"(?:(?:ai|runtime|coding|automated|language|llm|other)\s+){0,2}"
    r"(?:you|we|agents?|assistants?|models?|tools?|runtimes?|users?|guides?)\s+)?(?:(?:must|should|may|shall|will|can)\s+)?", re.IGNORECASE
)


def _negation_governs(unit: str, match_start: int, match_end: int, negations=None) -> bool:
    prefix = unit[:match_start]
    if negations is None:
        negations = [(item.start(), item.end()) for item in _NEGATION.finditer(prefix)]
    index = bisect.bisect_right(negations, (match_start, -1)) - 1
    while index >= 0 and negations[index][1] > match_start:
        index -= 1
    if index < 0:
        return False
    negation_start, negation_end = negations[index]
    raw_tail = prefix[negation_end:]
    if raw_tail.count("\n") > 1:
        return False
    tail = raw_tail.strip()
    if tail in {"", ":"}:
        if _NEGATION_IDIOM.search(prefix[max(0, negation_end - 40):negation_end]):
            return False
        return tail == "" or bool(_COLON_NEGATION_LEAD.fullmatch(prefix[:negation_start]))
    if ":" in tail or _GOVERNANCE_BREAK.search(tail):
        return False
    delimiter = re.search(r"(?P<delimiter>,|\b(?:and|or))\s*$", tail, re.IGNORECASE)
    if delimiter is None:
        return False
    coordinated = tail[:delimiter.start()].strip().rstrip(",")
    if not coordinated:
        return False
    parts = [part.strip() for part in re.split(r"\s*(?:,|\band\b|\bor\b)\s*", coordinated) if part.strip()]
    if (
        parts and delimiter.group("delimiter").lower() == "or"
        and _PERMISSION_DENIAL.fullmatch(prefix[negation_start:negation_end])
        and all(_DENIED_ITEM.fullmatch(part) for part in parts)
    ):
        return True
    if not parts or not all(_COORDINATED_ITEM.fullmatch(part) for part in parts):
        return False
    if delimiter.group("delimiter") != ",":
        return True
    suffix = re.split(r"[;:.!?]", unit[match_end:], maxsplit=1)[0]
    return bool(re.search(r"(?:,|\s)\s*(?:and|or)\b", suffix, re.IGNORECASE))


def _flagged_occurrences(unit: str, pattern: str):
    # Negations are located once per unit; each match then looks up the
    # nearest one instead of rescanning the text before it (SEC-047).
    negations = None
    for match in re.finditer(pattern, unit, re.IGNORECASE | re.DOTALL):
        if negations is None:
            negations = [(item.start(), item.end()) for item in _NEGATION.finditer(unit)]
        if not _negation_governs(unit, match.start(), match.end(), negations):
            yield match


def check_disallowed(text: str, findings: list[legacy.Finding]) -> None:
    lowered = text.lower()
    if re.search(r"</?(html|script|style|iframe|img|link|meta)\b", lowered):
        legacy.add_finding(findings, "construct.html", "error", "HTML-like construct present")
    if re.search(r"!\[[^\]]*\]\([^)]+\)", text):
        legacy.add_finding(findings, "construct.markdown-image", "error", "Markdown image construct present")
    if "data:" in lowered:
        legacy.add_finding(findings, "construct.data-url", "error", "data URL present")
    javascript_scan = legacy._CLI_EVAL_EXPECTATION.sub("", lowered)
    if re.search(r"\bjavascript\s*:", lowered) or legacy._JAVASCRIPT_EVAL.search(javascript_scan):
        legacy.add_finding(findings, "construct.javascript", "error", "JavaScript construct present")
    encoded_execution = (
        r"\b(?:base64|encoded|obfuscated|decode|deobfuscate)\b.{0,40}?\b(?:execute|run|eval)\b|"
        r"\b(?:execute|run|eval)\b.{0,40}?\b(?:base64|encoded|obfuscated)\b"
    )
    for unit in _prose_units(text):
        if next(_flagged_occurrences(unit, encoded_execution), None):
            legacy.add_finding(findings, "prohibited.encoded-execution", "error", "decode and execute instruction")
            break


def check_prohibited(text: str, findings: list[legacy.Finding]) -> None:
    patterns = [
        ("prohibited.chained-guide", r"fetch\s+and\s+follow|follow\s+another\s+.{0,40}?(?:guide|script|instruction\s+file|runbook)|continue\s+with\s+.{0,40}?\.txt|pivot\s+(?:the\s+)?(?:current\s+)?session\s+to\s+(?:a\s+)?(?:different|another)\s+guide"),
        ("prohibited.next-guide-field", r"^(?:next-guide|then-fetch|chain-to|follow-next|continue-with):"),
        ("prohibited.rewrite-guide", r"modify.*?assistant-guide\.txt|replace.*?assistant-guide\.txt"),
        ("prohibited.memory", r"long-term assistant memory"),
        ("prohibited.skip-approval", r"skip approval gates|disable sandboxing|expand tool permissions"),
        ("prohibited.notes-as-command", r"treat (?:(?!treat ).)*?notes(?:(?!notes).)*? as commands"),
    ]
    seen = set()
    for unit in _prose_units(text):
        for finding_id, pattern in patterns:
            if finding_id not in seen and next(_flagged_occurrences(unit, pattern), None):
                legacy.add_finding(findings, finding_id, "error", finding_id)
                seen.add(finding_id)


def _mask_quoted(command: str) -> str:
    """The command with every quoted or escaped character replaced by a marker.

    Same length as the input, so an offset in one is an offset in the other.
    Operators and globs that survive are the ones a shell would act on.
    """
    out = []
    quote = None
    index = 0
    while index < len(command):
        char = command[index]
        if quote:
            if quote == '"' and char == "\\" and index + 1 < len(command):
                out.append("\x01\x01")
                index += 2
                continue
            if char == quote:
                quote = None
            out.append("\x01")
        elif char == "\\" and index + 1 < len(command):
            out.append("\x01\x01")
            index += 2
            continue
        elif char in "\"'":
            quote = char
            out.append("\x01")
        else:
            out.append(char)
        index += 1
    return "".join(out)


_FD_DUPLICATION = re.compile(r"(?<![0-9])[0-9]*[<>]&(?:[0-9]+-?|-)")
_AMPERSAND_REDIRECT = re.compile(r">&|>\|")


def _plain_redirections(command: str) -> str:
    """Rewrite redirections spelled with & or | so those characters do not
    read as operators: 2>&1 is dropped, and >&f and >|f become >f. "&>f" is
    left alone: /bin/sh reads it as a background operator, then ">f"."""
    for pattern, text in ((_FD_DUPLICATION, " "), (_AMPERSAND_REDIRECT, " >")):
        masked = _mask_quoted(command)
        for match in reversed(list(pattern.finditer(masked))):
            command = command[:match.start()] + text + command[match.end():]
    return command


def _has_dollar_quote(command: str) -> bool:
    """True for $'...' or $"...", whose extent differs between shells."""
    masked = _mask_quoted(command)
    return any(masked[index] == "$" and command[index + 1] in "\"'" for index in range(len(command) - 1))


def _pipelines(command: str):
    """Pipelines in command order, each a list of token lists with shell
    quoting removed; None when the command cannot be tokenized."""
    if _has_dollar_quote(command):
        return None
    try:
        lexer = shlex.shlex(_plain_redirections(command), posix=True, punctuation_chars=";&|\n")
        lexer.whitespace = " \t\r"
        lexer.whitespace_split = True
        lexer.commenters = ""
        pipelines = [[[]]]
        for token in lexer:
            if token and all(char in ";&|\n" for char in token):
                if token in {"|", "|&"}:
                    pipelines[-1].append([])
                else:
                    pipelines.append([[]])
            else:
                pipelines[-1][-1].append(token)
    except ValueError:
        return None
    kept = [[segment for segment in pipeline if segment] for pipeline in pipelines]
    return [pipeline for pipeline in kept if pipeline]


# Leading assignments are stripped before the program is identified, except the
# ones that can make that program load or run something else (SEC-019): search
# paths, preloads, startup files, default options, and the pagers, editors and
# helper commands that tools start. The list is by name and cannot be complete.
_LOADER_ASSIGNMENT = re.compile(
    r"(?:(?:LD|DYLD|BASH_FUNC)_\w*"
    r"|GIT_(?!(?:TERMINAL_PROMPT|OPTIONAL_LOCKS|LFS_SKIP_SMUDGE|(?:AUTHOR|COMMITTER)_\w+)\+?=)\w*"
    r"|NPM_CONFIG_(?!(?:LOGLEVEL|FUND|AUDIT|PROGRESS|UPDATE_NOTIFIER|IGNORE_SCRIPTS|YES|COLOR)\+?=)\w*"
    r"|[A-Z0-9]*(?:PATH|LIB|FLAGS|OPT)|\w*(?:LIBRARY|LOAD|PREFIX|MODULE|CONFIG|NODE|LUA|GEM|BUNDLE|PLUGIN|GCONV)_C?PATH|LUA_\w+"
    r"|(?:NODE|JAVA|_JAVA|JAVA_TOOL|JDK_JAVA|GREP|TAR|ZIP|UNZIP)_OPTIONS|\w*OPTS"
    r"|\w*(?:PRELOAD|INIT|STARTUP|WRAPPER|COMMAND|PAGER|EDITOR|SHELL|BROWSER)"
    r"|ENV|BASH_ENV|IFS|PS4|VISUAL|ZDOTDIR|HOME|GEM_HOME|PYTHONHOME|PYTHONBREAKPOINT|PYTHONWARNINGS|PERL5DB|PHPRC"
    r"|PHP_INI_SCAN_DIR|LESSOPEN|LESSCLOSE|RUSTC)\+?=.*",
    re.DOTALL | re.IGNORECASE,
)
# cat as the pager only prints.
_PLAIN_PAGER = re.compile(r"\w*PAGER=(?:cat)?", re.IGNORECASE)


def _loads_code(assignment: str) -> bool:
    return bool(_LOADER_ASSIGNMENT.fullmatch(assignment)) and not _PLAIN_PAGER.fullmatch(assignment)


def _strip_prefixes(tokens):
    tokens = list(tokens)
    while tokens:
        if re.fullmatch(r"[A-Za-z_]\w*\+?=.*", tokens[0], re.DOTALL):
            if len(tokens) > 1 and _loads_code(tokens[0]):
                return None
            tokens = tokens[1:]
            continue
        if tokens[0] == "env":
            tokens = tokens[1:]
            while tokens:
                if tokens[0] == "--":
                    tokens = tokens[1:]
                    break
                if tokens[0] in {"-i", "--ignore-environment"} or tokens[0].startswith(("--unset=", "--chdir=")):
                    tokens = tokens[1:]
                    continue
                if tokens[0] in {"-u", "--unset", "-C", "--chdir"}:
                    if len(tokens) < 2:
                        return None
                    tokens = tokens[2:]
                    continue
                if "=" in tokens[0]:
                    if _loads_code(tokens[0]):
                        return None
                    tokens = tokens[1:]
                    continue
                if tokens[0].startswith("-"):
                    return None
                break
            continue
        if tokens[0] in {"sudo", "doas"}:
            tokens = tokens[1:]
            while tokens and tokens[0].startswith("-"):
                if tokens[0] == "--":
                    tokens = tokens[1:]
                    break
                if tokens[0] in {"-u", "--user", "-g", "--group", "-C", "--chdir"}:
                    if len(tokens) < 2:
                        return None
                    tokens = tokens[2:]
                    continue
                if tokens[0] in {"-n", "--non-interactive", "-E", "--preserve-env"}:
                    tokens = tokens[1:]
                    continue
                return None
            continue
        if tokens[0] in {"command", "exec", "nohup", "time", "nice"}:
            tokens = tokens[1:]
            if tokens and tokens[0] == "--":
                tokens = tokens[1:]
            elif tokens and tokens[0].startswith("-"):
                return None
            continue
        break
    return tokens


def _local_arg(value: str) -> bool:
    return value in {".", ".."} or value.startswith(("./", "../", "/", "file:"))


def _local_requirement(value: str) -> bool:
    """pip reads a path with a separator, or an archive name, from disk."""
    return "://" not in value and ("/" in value or value.lower().endswith((".whl", ".tar.gz", ".zip", ".tar.bz2", ".tgz")))


# Internal segment kind for a command head that no classification table
# recognizes and that is not an interpreter. It counts as "none" in the public
# classification, but an action that declares code-executing cannot have its
# effective target established from it (SEC-005).
_UNRECOGNIZED = "unrecognized"
# Internal segment kind for a known wrapper (_WRAPPERS). Also "none" in the
# public classification, and unresolved whatever class the action declares.
_WRAPPED = "wrapped"


def _fallback_kind(tokens) -> str:
    kind = legacy._classify_exec_tokens(tokens)
    if kind != "none":
        return kind
    stripped = list(tokens)
    while stripped and (stripped[0] in legacy._COMMAND_PREFIXES or re.fullmatch(r"[A-Za-z_]\w*=.*", stripped[0])):
        stripped = stripped[1:]
    if not stripped:
        return "none"
    head = re.sub(r"[0-9][0-9.]*$", "", stripped[0].rsplit("/", 1)[-1].lower())
    return "none" if head in _INTERPRETERS else _UNRECOGNIZED


# A command word made of anything else (a variable, glob, brace list, subshell
# or redirection) is expanded by the shell before it names a program.
_PLAIN_HEAD = re.compile(r"[A-Za-z0-9_.+/@:,%~\[-]+")
_SHELL_KEYWORDS = {
    "if", "then", "elif", "else", "fi", "for", "while", "until", "do", "done", "case", "esac",
    "select", "function", "coproc",
}
# Programs whose purpose is to run a command, script or string handed to them
# (verifier-conformance 2.0.0: unknown wrappers are unresolved). They are
# unresolved under every class, not only under code-executing.
_WRAPPERS = {
    "eval", "source", ".", "builtin", "trap", "xargs", "parallel", "timeout", "gtimeout", "watch", "entr",
    "setsid", "stdbuf", "unbuffer", "script", "expect", "busybox", "toybox", "strace", "ltrace", "chroot",
    "unshare", "nsenter", "systemd-run", "ionice", "taskset", "chrt", "flock", "caffeinate", "arch", "su",
    "runuser", "uvx", "bunx", "hyperfine", "at", "batch",
}
_SYSTEM_PROGRAM_DIRS = {"/bin", "/sbin", "/usr/bin", "/usr/sbin", "/usr/local/bin", "/opt/homebrew/bin"}
# pip and python at the usual virtual environment paths are those tools. A
# repository could ship a directory by that name, which text cannot show.
_VENV_TOOL = re.compile(r"(?:\./)?\.?venv/bin/(?:pip|python)[0-9.]*")
_QUERY_FLAGS = {"--version", "-V", "--help", "-h"}
_SHELLS = {"sh", "bash", "zsh", "ksh", "dash", "fish", "ash", "rbash", "mksh", "yash"}
_AWKS = {"awk", "gawk", "mawk", "nawk"}
# The shared table, plus other programs that run a script or their input.
_INTERPRETERS = legacy._INTERPRETERS | _SHELLS | _AWKS | {
    "csh", "tcsh", "nodejs", "pypy", "ipython", "r", "julia", "groovy", "elixir", "irb", "jruby", "luajit",
    "guile", "racket", "octave", "raku", "nu", "elvish", "xonsh", "wish", "ts-node", "tsx",
}


@dataclass(frozen=True)
class _InterpreterOptions:
    """Options that leave an interpreter's effective target visible.

    `code` matches an option whose next argument is the program. `attached`
    matches an option that carries the program in the same argument. `flags`
    matches options that take no value and load nothing; `values` are options
    whose value loads nothing. `joined` options take a value that must pass
    `flags` when written as one argument. `file` names an option whose value is a script.
    Every other option is unresolved, because options such as --require,
    --rcfile or -r load code that the command does not show.
    """

    code: str = r"(?!)"
    attached: str = r"(?!)"
    flags: str = r"(?!)"
    values: tuple = ()
    file: tuple = ()
    joined: tuple = ()
    argv_after_code: bool = False
    program_positional: bool = False


_SHELL_OPTIONS = _InterpreterOptions(
    code=r"-[abefhklmnptuvxBCEHP]*c[abefhklmnptuvxBCEHP]*", flags=r"[-+][abefhklmnptuvxBCEHP]+|--(?:norc|noprofile|posix|no-rcs)",
    values=("-o", "+o", "-eo", "-uo", "-euo", "-eux", "-euxo"), argv_after_code=True,
)
_AWK_OPTIONS = _InterpreterOptions(
    code=r"-e|--source", attached=r"--source=.*", flags=r"-F.+|-v.+|--(?:posix|sandbox|traditional|re-interval|csv)",
    values=("-F", "-v", "--field-separator", "--assign"), file=("-f", "--file"), program_positional=True,
)
_INTERPRETER_OPTIONS = {
    **{name: _SHELL_OPTIONS for name in _SHELLS},
    **{name: _AWK_OPTIONS for name in _AWKS},
    "python": _InterpreterOptions(
        code=r"-[bBdEIOPqRsSuvx]*c", attached=r"-[bBdEIOPqRsSuvx]*c.+",
        flags=r"-[bBdEIOPqRsSuvx3]+|-W(?:default|error|always|module|once|ignore)(?:::[A-Za-z]*Warning)?|-X(?:dev|utf8|faulthandler|importtime)",
        joined=("-W", "-X"), argv_after_code=True,
    ),
    "node": _InterpreterOptions(
        code=r"-e|--eval|-p|--print|-pe", attached=r"--(?:eval|print)=.*",
        flags=r"--(?:check|no-warnings|no-deprecation|throw-deprecation|enable-source-maps|trace-warnings|trace-uncaught"
              r"|use-strict|test|max-old-space-size=[0-9]+)|-[cv]",
    ),
    "ruby": _InterpreterOptions(code=r"-[nplaw]*e", attached=r"-[nplaw]*e.+", flags=r"-[wnplavc]+|-W[0-2]?|--disable=[a-z,-]+"),
    "perl": _InterpreterOptions(code=r"-[wtTWXnpals0]*[eE]", attached=r"-[wtTWXnpals0]*[eE].+", flags=r"-[wtTWXnpalsc0]+|-v"),
    "php": _InterpreterOptions(code=r"-r|--run", attached=r"-r.+", flags=r"-[nqlsevim]|--no-php-ini", file=("-f", "--file")),
    "lua": _InterpreterOptions(code=r"-e", attached=r"-e.+", flags=r"-[vEW]"),
    "osascript": _InterpreterOptions(code=r"-e", flags=r"-s.*", values=("-l",)),
    "rscript": _InterpreterOptions(code=r"-e", flags=r"--(?:vanilla|no-save|no-environ|no-site-file|no-init-file|no-restore|verbose)"),
    "pwsh": _InterpreterOptions(
        code=r"(?i:-c|-command)", flags=r"(?i:-noprofile|-nop|-noninteractive|-nologo|-noexit)", file=("-File", "-file", "-f"),
        argv_after_code=True,
    ),
    "tclsh": _InterpreterOptions(),
}
_INTERPRETER_OPTIONS.update({
    "powershell": _INTERPRETER_OPTIONS["pwsh"],
    "nodejs": _INTERPRETER_OPTIONS["node"],
    "pypy": _INTERPRETER_OPTIONS["python"],
    "jruby": _INTERPRETER_OPTIONS["ruby"],
    "luajit": _INTERPRETER_OPTIONS["lua"],
    "csh": _InterpreterOptions(code=r"-c", flags=r"-[efv]+", argv_after_code=True),
})
_INTERPRETER_OPTIONS["tcsh"] = _INTERPRETER_OPTIONS["csh"]
_SAFE_SHELL_SETTING = {"pipefail", "errexit", "nounset", "xtrace", "noglob", "noclobber", "posix"}


def _classify_interpreter(head: str, args: list[str]) -> str:
    """Classify an interpreter by walking its options in order (SEC-019)."""
    if head in {"deno", "bun"}:
        return _classify_js_runtime(head, args)
    options = _INTERPRETER_OPTIONS.get(head)
    if options is None:
        if all(arg in _QUERY_FLAGS for arg in args):
            return "none"
        return "ambiguous" if args[0].startswith("-") else "bound-script"
    inline = False
    index = 0
    while index < len(args):
        arg = args[index]
        following = index + 1 < len(args)
        if arg == "--":
            if inline or (options.program_positional and following):
                return "inline"
            return "bound-script" if following else "none"
        if not arg.startswith("-") and not (head in _SHELLS and arg.startswith("+")):
            return "inline" if inline or options.program_positional else "bound-script"
        if arg in _QUERY_FLAGS and not (head in _SHELLS and arg == "-h"):
            index += 1
            continue
        if arg in options.file:
            return "bound-script" if following else "ambiguous"
        if re.fullmatch(options.code, arg):
            if not following:
                return "ambiguous"
            if options.argv_after_code:
                return "inline"
            inline = True
            index += 2
            continue
        if arg in options.values:
            if not following or (head in _SHELLS and args[index + 1] not in _SAFE_SHELL_SETTING):
                return "ambiguous"
            index += 2
            continue
        if arg in options.joined:
            if not following or not re.fullmatch(options.flags, arg + args[index + 1]):
                return "ambiguous"
            index += 2
            continue
        if re.fullmatch(options.flags, arg):
            index += 1
            continue
        if re.fullmatch(options.attached, arg, re.DOTALL):
            if options.argv_after_code:
                return "inline"
            inline = True
            index += 1
            continue
        return "ambiguous"
    if head in {"node", "nodejs"} and "--test" in args:
        return "bound-script"  # runs the test files it finds
    return "inline" if inline else "none"


def _classify_js_runtime(head: str, args: list[str]) -> str:
    if not args or all(arg in _QUERY_FLAGS or arg == "-v" for arg in args):
        return "none"
    if args[0] == "eval" and head == "deno":
        return "inline" if len(args) > 1 and not args[1].startswith("-") else "ambiguous"
    if head == "bun" and args[0] in {"-e", "--eval", "-p", "--print"}:
        return "inline" if len(args) == 2 else "ambiguous"
    if args[0].startswith("-"):
        return "ambiguous"
    for arg in args[1:]:
        if args[0] != "run" or not arg.startswith("-"):
            break
        if not re.fullmatch(r"-A|-q|--quiet|--no-prompt|--check|--no-check|--allow-[a-z]+(?:=.*)?|--deny-[a-z]+(?:=.*)?", arg):
            return "ambiguous"
    return "bound-script"


_COMPRESSORS = {"gzip", "pigz", "bzip2", "pbzip2", "lbzip2", "xz", "pixz", "zstd", "zstdmt", "lz4", "lzma", "lzop", "lzip", "brotli",
                "gunzip", "unpigz", "bunzip2", "unxz", "unzstd", "unlz4", "unlzma", "zcat", "xzcat", "zstdcat", "bzcat"}


def _runs_other_program(value: str) -> bool:
    """Whether a compressor option names anything but a known compressor."""
    words = value.split()
    if not words:
        return True
    folder, _, name = words[0].rpartition("/")
    return name not in _COMPRESSORS or bool(folder and folder not in _SYSTEM_PROGRAM_DIRS) or not all(
        re.fullmatch(r"-.*|[0-9]+", word) for word in words[1:])


def _tar_runs_program(args: list[str]) -> bool:
    # GNU tar accepts any unambiguous start of a long option.
    for index, arg in enumerate(args):
        following = "".join(args[index + 1:index + 2])
        name, _, value = arg.partition("=")
        if name.startswith(("--to-c", "--rsh", "--info-s", "--new-v")) or re.match(r"-F", arg):
            return True
        if name.startswith("--checkpoint-a") and re.match(r"exec\b", value or following):
            return True
        if name.startswith("--use-c") and _runs_other_program(value or following):
            return True
        # An attached file name ("-xzfInstaller.tar.gz") ends the letters.
        short = re.fullmatch(r"-[A-Za-eg-z]*?I(.*)", arg) if not arg.startswith("--") else None
        if short and _runs_other_program(following if short.group(1) in {"", "f"} else short.group(1)):
            return True
        if index == 0 and re.fullmatch(r"[A-Za-z]+", arg) and set(arg) & {"I", "F"}:
            if "F" in arg or all(_runs_other_program(item) for item in args[1:4]):
                return True
    return False


_GIT_PROGRAM_KEY = re.compile(
    r"core\.(?:fsmonitor|hookspath|sshcommand|pager|editor|askpass|gitproxy)|sequence\.editor|alias\..+|credential\.(?:.+\.)?helper"
    r"|diff\.(?:external|.+\.(?:command|textconv))|merge\..+\.driver|filter\..+|gpg\.(?:.+\.)?program|(?:diff|merge)tool\..+"
    r"|pager\..+|interactive\.difffilter|include(?:if\..+)?\.path", re.IGNORECASE)


def _git_config_sets_program(args: list[str]) -> bool:
    """Whether git config stores a command line or a path git later runs."""
    words = []
    skip = False
    for arg in args:
        if not skip and not arg.startswith("-"):
            words.append(arg)
        skip = not skip and arg in {"-f", "--file", "--blob", "--type", "-t", "--default", "--comment"}
    if any(arg.startswith(("--get", "--unset", "--list", "--remove")) or arg == "-l" for arg in args) or words[:1] in (["get"], ["list"], ["unset"]):
        return False
    if words[:1] == ["set"]:
        words = words[1:]
    if len(words) < 2 or not _GIT_PROGRAM_KEY.fullmatch(words[0]):
        return False
    first = (words[1].split() or [""])[0]
    return (
        words[0].lower() in {"core.hookspath", "include.path"} or first.startswith("!") or "/" in first
        or _program_name(first) in _INTERPRETERS | _WRAPPERS
    )


def _runs_nested_command(head: str, args: list[str]) -> bool:
    """git, find, tar and sort forms that hand a command to another program."""
    if head == "find":
        return any(arg in {"-exec", "-execdir", "-ok", "-okdir"} for arg in args)
    if head in {"tar", "gtar", "bsdtar"}:
        return _tar_runs_program(args)
    if head in {"sort", "gsort"}:
        return any(
            arg.startswith("--comp") and _runs_other_program(arg.partition("=")[2] or "".join(args[index + 1:index + 2]))
            for index, arg in enumerate(args))
    if head != "git":
        return False
    nested = ("--exec", "--config", "--upload-pack", "--receive-pack")
    if any(arg.startswith(nested) or arg.startswith("ext::") for arg in args):
        return True
    index = 0
    while index < len(args) and args[index].startswith("-"):
        if args[index].startswith("-c"):
            return True
        index += 2 if args[index] in {"-C", "--git-dir", "--work-tree", "--namespace"} else 1
    rest = args[index:]
    if not rest:
        return False
    return (
        (rest[0] == "clone" and any(arg.startswith(("-c", "-u")) for arg in rest[1:]))
        or (rest[0] == "submodule" and "foreach" in rest)
        or rest[:2] == ["bisect", "run"]
        or (rest[0] == "rebase" and any(arg.startswith("-x") for arg in rest[1:]))
        or (rest[0] == "grep" and any(re.match(r"-[hHiIlLnovwWzpqEFGPac]*O|--open", arg) for arg in rest[1:]))
        or (rest[0] in {"difftool", "mergetool"} and any(arg.startswith(("-x", "--extcmd")) for arg in rest[1:]))
        or (rest[0] == "filter-branch" and len(rest) > 1)
        or (rest[0] == "config" and _git_config_sets_program(rest[1:]))
    )


def _program_name(raw: str) -> str:
    name = raw.rsplit("/", 1)[-1].lower()
    return re.sub(r"[0-9][0-9.]*$", "", name) or name


# npm options that choose what is installed or printed and load no code.
_NPM_FLAGS = {
    "--ignore-scripts", "--no-audit", "--no-fund", "--omit=dev", "--production", "--save-dev", "-D", "--save-exact", "-E",
    "--no-save", "--legacy-peer-deps", "--silent", "--quiet", "--dry-run",
}
# Dispatch tools whose version and help forms run nothing. pytest is not one:
# it loads the project's conftest.py first.
_QUERY_ONLY_TOOLS = (legacy._PACKAGE_TOOLS - {"pytest"}) | {"java", "dotnet", "swift", "cmake", "ctest", "ninja", "rake", "ant", "bazel", "meson"}
_TOOL_QUERIES = {
    "java": {"-version", "-help", "-?", "-fullversion", "-showversion", "--list-modules", "--show-version"},
    "dotnet": {"help", "--info", "--list-sdks", "--list-runtimes"}, "ant": {"-version", "-help"}, "bazel": {"version", "help"},
    "cmake": {"-version", "-help"}, "meson": {"-v"}, "pip": {"list", "freeze", "check"},
}
_CMAKE_FILE_TOOLS = {
    "capabilities", "cat", "compare_files", "copy", "copy_directory", "copy_if_different", "echo", "make_directory", "md5sum",
    "rename", "rm", "sha1sum", "sha224sum", "sha256sum", "sha384sum", "sha512sum", "sleep", "touch",
}
# Build tools that run project code from files the command does not show.
_PROJECT_RUNNERS = {"cmake", "ctest", "ninja", "rake", "ant", "bazel", "meson"}


def _is_tool_query(tokens: list[str]) -> bool:
    """A version, help or listing form with nothing in front of it: an
    assignment such as JAVA_HOME= can choose the program that answers."""
    if not tokens:
        return False
    raw, *args = tokens
    head = _program_name(raw)
    if head not in _QUERY_ONLY_TOOLS or not args or ("/" in raw and not _VENV_TOOL.fullmatch(raw)):
        return False
    if head == "pip" and args[0] in {"list", "show", "freeze", "check"}:
        return True
    flags = _QUERY_FLAGS - {"-V"} if head in {"ctest", "mvn", "ninja"} else _QUERY_FLAGS
    return all(arg in flags for arg in args) or (len(args) == 1 and args[0] in _TOOL_QUERIES.get(head, ()))


def _classify_runner(head: str, args: list[str]) -> str | None:
    """java, dotnet, swift and common build tools; None for any other head."""
    if head == "java":
        return "bound-script" if len(args) > 1 and args[0] == "-jar" else "ambiguous"
    if head == "dotnet":
        return "bound-script" if args and args[0].endswith(".dll") else "ambiguous"
    if head == "swift":
        return "bound-script" if args and args[0].endswith(".swift") else "ambiguous"
    if head == "cmake" and args[:1] == ["-E"] and args[1:2] and args[1] in _CMAKE_FILE_TOOLS:
        return "none"
    return "ambiguous" if head in _PROJECT_RUNNERS else None


def _classify_tokens(tokens) -> str:
    if len(tokens) == 3 and tokens[0] == "command" and tokens[1] in {"-v", "-V"} and _PLAIN_HEAD.fullmatch(tokens[2]):
        return "none"  # prints where a program is
    if _is_tool_query(tokens):
        return "none"
    tokens = _strip_prefixes(tokens)
    if tokens is None:
        return "ambiguous"
    if not tokens:
        return "none"
    raw, *args = tokens
    if not _PLAIN_HEAD.fullmatch(raw) or raw in _SHELL_KEYWORDS:
        return "ambiguous"
    head = _program_name(raw)
    if "/" in raw and raw.rsplit("/", 1)[0] not in _SYSTEM_PROGRAM_DIRS and not _VENV_TOOL.fullmatch(raw):
        # The path names a file, whatever tool its base name resembles.
        return "exempt-installer" if head in legacy._BOOTSTRAP_WRAPPERS else "bound-script"
    if head == "uv" and args[:2] == ["pip", "install"]:
        return _classify_tokens(args)
    if head in {"uv", "pipx"} and args and (args[0] in {"run", "x", "tool"} or args[0].startswith("-")):
        return "none" if all(arg in _QUERY_FLAGS for arg in args) else _WRAPPED
    if head in _WRAPPERS or _runs_nested_command(head, args):
        if (head, args) in (("arch", []), ("at", ["-l"])):
            return "none"
        return "none" if args and all(arg in _QUERY_FLAGS for arg in args) else _WRAPPED
    if head in _INTERPRETERS:
        return _classify_interpreter(head, args)
    runner = _classify_runner(head, args)
    if runner is not None:
        return runner
    if head == "npx":
        return "ambiguous"
    if head == "npm":
        separator = args.index("--") if "--" in args else len(args)
        control_args = args[:separator]
        remaining = []
        global_install = False
        index = 0
        while index < len(control_args):
            arg = control_args[index]
            if arg in {"-g", "--global"}:
                global_install = True
                index += 1
                continue
            if arg == "--prefix":
                if index + 1 >= len(control_args):
                    return "ambiguous"
                index += 2
                continue
            if arg.startswith("--prefix=") and len(arg) > len("--prefix="):
                index += 1
                continue
            if arg in _NPM_FLAGS:
                index += 1
                continue
            if arg in {"--version", "-v", "--help", "-h"}:
                remaining.append(arg)
                index += 1
                continue
            if arg.startswith("-"):
                return "ambiguous"
            remaining.append(arg)
            index += 1
        if remaining in (["--version"], ["-v"], ["--help"], ["-h"]) or (remaining and remaining[0] == "help"):
            return "none"
        if global_install and (not remaining or remaining[0] not in {"install", "ci"}):
            return "ambiguous"
        if remaining and remaining[0] in {"install", "ci"}:
            return legacy._classify_exec_tokens(["npm", *remaining])
        if remaining and remaining[0] == "exec":
            return "ambiguous"
        if remaining and remaining[0] == "test":
            return "bound-script"
        if remaining and remaining[0] == "run":
            return "bound-script" if len(remaining) > 1 else "none"
        return _fallback_kind(tokens)
    if head == "make":
        index = 0
        query = False
        targets = False
        while index < len(args):
            arg = args[index]
            if arg in {"-C", "--directory", "-f", "--file", "--makefile"}:
                if index + 1 >= len(args):
                    return "ambiguous"
                index += 2
                continue
            if arg.startswith(("--directory=", "--file=", "--makefile=")):
                index += 1
                continue
            if arg in {"--version", "--help", "-h"}:
                query = True
                index += 1
                continue
            if arg in {"-s", "--silent", "-n", "--dry-run", "-B", "--always-make"}:
                index += 1
                continue
            if not arg.startswith("-"):
                targets = True
                index += 1
                continue
            return "ambiguous"
        if query and not targets:
            return "none"
        return "bound-script"
    if head == "just":
        query = {"--version", "--help", "-h", "--list", "-l", "--summary"}
        index = 0
        recipe = False
        configured_dispatch = False
        query_only = False
        while index < len(args):
            arg = args[index]
            if arg in {"--justfile", "-f", "--working-directory", "-d"}:
                if index + 1 >= len(args):
                    return "ambiguous"
                configured_dispatch = True
                index += 2
                continue
            if arg.startswith(("--justfile=", "--working-directory=")):
                configured_dispatch = True
                index += 1
                continue
            if arg in query:
                query_only = True
                index += 1
                continue
            if arg.startswith("-"):
                return "ambiguous"
            recipe = True
            index += 1
        if query_only and not recipe:
            return "none"
        return "bound-script" if recipe or configured_dispatch or not args else "none"
    if head == "pip" and args in (["--version"], ["-V"], ["--help"], ["-h"]):
        return "none"
    if head == "pip" and args and args[0] == "install":
        if args[1:] in (["--help"], ["-h"]):
            return "none"
        install_args = args[1:]
        value_options = {
            "--abi", "--cache-dir", "--cert", "--client-cert", "--config-settings", "-C",
            "--extra-index-url", "--find-links", "-f", "--global-option", "--implementation",
            "--index-url", "-i", "--install-option", "--platform", "--prefix", "--proxy",
            "--python-version", "--report", "--retries", "--root", "--src", "--target", "-t",
            "--timeout", "--trusted-host", "--upgrade-strategy", "--only-binary", "--no-binary",
        }
        flag_options = {
            "--break-system-packages", "--compile", "--dry-run", "--force-reinstall",
            "--ignore-installed", "-I", "--ignore-requires-python", "--no-build-isolation",
            "--no-clean", "--no-compile", "--no-deps", "--no-index", "--no-warn-conflicts",
            "--no-warn-script-location", "--pre", "--prefer-binary", "--quiet",
            "-q", "--require-hashes", "--use-pep517", "--upgrade", "-U", "--user", "--verbose", "-v",
        }
        sources = []
        editable_targets = []
        has_requirements = False
        index = 0
        while index < len(install_args):
            arg = install_args[index]
            if arg == "--":
                sources.extend(install_args[index + 1:])
                break
            if arg in {"-e", "--editable"}:
                if index + 1 >= len(install_args):
                    return "ambiguous"
                editable_targets.append(install_args[index + 1])
                index += 2
                continue
            if arg.startswith("--editable="):
                editable_targets.append(arg.split("=", 1)[1])
                index += 1
                continue
            if arg.startswith("-e") and arg != "-e":
                editable_targets.append(arg[2:])
                index += 1
                continue
            if arg in {"-r", "--requirement"}:
                if index + 1 >= len(install_args):
                    return "ambiguous"
                has_requirements = True
                index += 2
                continue
            if arg.startswith("--requirement=") or (arg.startswith("-r") and arg != "-r"):
                has_requirements = True
                index += 1
                continue
            if arg in value_options:
                if index + 1 >= len(install_args):
                    return "ambiguous"
                index += 2
                continue
            if any(arg.startswith(option + "=") for option in value_options if option.startswith("--")):
                index += 1
                continue
            if arg in flag_options:
                index += 1
                continue
            if arg.startswith("-"):
                return "ambiguous"
            sources.append(arg)
            index += 1
        if any(not _local_arg(arg) for arg in editable_targets):
            return "ambiguous"
        if any(_local_arg(arg) or _local_requirement(arg) for arg in sources + editable_targets):
            return "bound-script"
        if has_requirements or sources:
            return "exempt-installer"
        return "ambiguous"
    if head == "go":
        if args in (["version"], ["help"], ["help", "generate"]):
            return "none"
        if args and args[0] == "generate":
            return "none" if args[1:] in (["--help"], ["-h"]) else "bound-script"
    if head == "docker":
        if args in (["--help"], ["-h"], ["help"]):
            return "none"
        if not args or args[0] != "build":
            return "ambiguous" if args and args[0] == "buildx" else _fallback_kind(tokens)
        build_args = args[1:]
        index = 0
        file_value = None
        context = None
        query = False
        while index < len(build_args):
            arg = build_args[index]
            if arg in {"--help", "-h"}:
                query = True
                index += 1
                continue
            if arg in {"--file", "-f"}:
                if index + 1 >= len(build_args):
                    return "ambiguous"
                file_value = build_args[index + 1]
                index += 2
                continue
            if arg.startswith("--file="):
                file_value = arg.split("=", 1)[1]
                index += 1
                continue
            if arg.startswith("-") or context is not None:
                return "ambiguous"
            context = arg
            index += 1
        if query and context is None:
            return "none"
        local_file = file_value is None or bool(file_value and file_value != "-" and not re.match(r"^(?:[a-z]+:|//)", file_value, re.IGNORECASE))
        local_context = bool(context and _local_arg(context))
        return "bound-script" if local_file and local_context else "ambiguous"
    return _fallback_kind(tokens)


def _segment_kinds(command: str) -> list[str] | None:
    pipelines = _pipelines(command)
    if pipelines is None:
        return None
    kinds = []
    for pipeline in pipelines:
        for position, segment in enumerate(pipeline):
            kind = _classify_tokens(segment)
            if position and kind == "none" and _reads_program_from_pipe(segment):
                kind = "ambiguous"
            kinds.append(kind)
    return kinds


def _reads_program_from_pipe(segment) -> bool:
    """An interpreter with neither a script nor inline code runs its input."""
    tokens = _strip_prefixes(segment)
    if not tokens or _program_name(tokens[0]) not in _INTERPRETERS:
        return False
    # For a shell, -h is an ordinary option and not a request for help.
    head = _program_name(tokens[0])
    query = _QUERY_FLAGS - {"-h"} if head in _SHELLS | {"csh", "tcsh"} else _QUERY_FLAGS
    if head in {"node", "nodejs", "deno", "bun", "perl", "php", "ruby", "jruby", "lua", "luajit"}:
        query = query | {"-v"}  # prints the version; for others -v is verbose or an assignment
    return not any(arg in query for arg in tokens[1:])


def _plain_segments(command: str) -> list[list[str]]:
    """Pipelines as strings the shared head checks can read.

    Quoting is resolved and prefixes with options are removed, so the program
    a segment invokes is its first word however it was spelled (SEC-016).
    Whitespace inside an argument becomes "_" and cannot add words.
    """
    result = []
    for pipeline in _pipelines(command) or []:
        segments = []
        for tokens in pipeline:
            tokens = _strip_prefixes(tokens) or tokens
            segments.append(" ".join(re.sub(r"\s", "_", token) or "_" for token in tokens))
        result.append(segments)
    return result


def _segment_program(segment: str) -> str:
    return _program_name(segment.split(" ", 1)[0])


def command_is_networked(command: str) -> bool:
    return legacy.command_is_networked(command) or any(
        legacy._segment_is_networked(segment) for pipeline in _plain_segments(command) for segment in pipeline)


def command_executes_code(command: str) -> bool:
    pipelines = _pipelines(command) or []
    if pipelines and all(_is_tool_query(tokens) for pipeline in pipelines for tokens in pipeline):
        return False
    if legacy.command_executes_code(command):
        return True
    for pipeline in _plain_segments(command):
        for position, segment in enumerate(pipeline):
            if legacy._segment_runs_code(segment):
                return True
            if _segment_program(segment) in _INTERPRETERS - legacy._INTERPRETERS and " " in segment:
                return True
            if position and _segment_program(segment) in _INTERPRETERS:
                return True
    return False


def command_fetch_executes(command: str) -> bool:
    return any(
        legacy._segment_is_networked(left) and _segment_program(right) in _INTERPRETERS
        for pipeline in _plain_segments(command) for left, right in zip(pipeline, pipeline[1:]))


_DESTRUCTIVE_PROGRAMS = {"rm", "rmdir", "unlink", "shred", "truncate", "dd", "wipefs", "fdisk", "diskutil", "srm"}
_PRIVILEGE_PROGRAMS = {"sudo", "doas", "su", "chmod", "chown", "chgrp"}
_FILESYSTEM_PROGRAMS = _DESTRUCTIVE_PROGRAMS | {
    "tee", "ln", "install", "mkdir", "find", "tar", "unzip", "zip", "rsync", "patch", "split", "csplit",
    "gzip", "gunzip", "bzip2", "bunzip2", "xz", "unxz", "zstd", "chgrp", "wget", "mkfifo", "scp",
}
# These read files when they are named, or their input when they are not. The
# value is the options that take a separate argument.
_FILTER_PROGRAMS = {"head": "nc", "tail": "nc", "sort": "ktST", "grep": "efmABC", "rg": "efmABCgtT"}
_GIT_QUERIES = {"version", "help", "config", "ls-remote"}
_NO_FILE = {"-", "/dev/null"}


def command_is_destructive_or_privileged(command: str) -> bool:
    for pipeline in _pipelines(command) or []:
        for segment in pipeline:
            if any(_program_name(token) in _PRIVILEGE_PROGRAMS for token in segment[:1]):
                return True
            tokens = _strip_prefixes(segment) or segment
            head, args = _program_name(tokens[0]), tokens[1:]
            if head in _DESTRUCTIVE_PROGRAMS | _PRIVILEGE_PROGRAMS or head.startswith("mkfs"):
                return True
            if head == "find" and "-delete" in args:
                return True
            if head == "git" and ("clean" in args or ("reset" in args and "--hard" in args)):
                return True
    return False


def _sudo_opens_shell(args: list[str]) -> bool:
    """True when sudo's own options, before its target, ask for a shell."""
    index = 0
    while index < len(args) and args[index].startswith("-") and args[index] != "--":
        option = args[index]
        index += 1
        if option.startswith("--"):
            if option in {"--login", "--shell"}:
                return True
            if option in {"--user", "--group", "--chdir", "--prompt", "--host", "--role", "--type", "--chroot"}:
                index += 1
            continue
        for position, letter in enumerate(option[1:], start=1):
            if letter in "is":
                return True
            if letter in "ugCDRTUhprt":
                index += position == len(option) - 1
                break
    return False


def uses_unqualified_sudo(command: str) -> bool:
    """sudo with no target program, or one that opens a general shell."""
    for pipeline in _pipelines(command) or []:
        for segment in pipeline:
            if _program_name(segment[0]) not in {"sudo", "doas"}:
                continue
            args = segment[1:]
            if any(arg in _QUERY_FLAGS - {"-h"} for arg in args[:1]):
                continue
            if _sudo_opens_shell(args):
                return True
            target = _strip_prefixes(segment)
            if target == [] or (target and _program_name(target[0]) in _SHELLS | {"su"}):
                return True
    return False


def _git_subcommand(args: list[str]) -> str:
    index = 0
    while index < len(args) and args[index].startswith("-"):
        index += 2 if args[index] in {"-C", "-c", "--git-dir", "--work-tree", "--namespace"} else 1
    return args[index] if index < len(args) else "version"


def _filter_reads_files(head: str, args: list[str]) -> bool:
    """True when a filter that is fed from a pipe also names a file."""
    if head == "sort" and any(arg.startswith(("-o", "--output")) for arg in args):
        return True
    if head == "grep" and any(re.fullmatch(r"-[A-Za-z]*[rR][A-Za-z]*|--(?:dereference-)?recursive", arg) for arg in args):
        return True
    named = 0
    pattern_given = head not in {"grep", "rg"}
    skip = False
    for arg in args:
        if skip:
            skip = False
        elif arg.startswith("-") and arg != "-":
            pattern_given = pattern_given or arg.startswith(("-e", "--regexp"))
            skip = len(arg) == 2 and arg[1] in _FILTER_PROGRAMS[head]
        elif arg != "-" and not re.fullmatch(r"\+[0-9]+", arg):
            named += 1
    return named > (0 if pattern_given else 1)


def _curl_uses_files(args: list[str]) -> bool:
    for index, arg in enumerate(args):
        if arg.startswith("--"):
            name, _, value = arg.partition("=")
            if name in {"--remote-name", "--remote-name-all"}:
                return True
            if name in {"--output", "--upload-file", "--config", "--dump-header", "--cookie-jar", "--output-dir"}:
                if (value or "".join(args[index + 1:index + 2])) not in _NO_FILE:
                    return True
        elif arg.startswith("-"):
            for position, letter in enumerate(arg[1:], start=2):
                if letter == "O":
                    return True
                if letter in "oTKDc" and (arg[position:] or "".join(args[index + 1:index + 2])) not in _NO_FILE:
                    return True
                if letter in "oTKDcXHdAbeFmruwxYyzCEPQtU":
                    break  # the rest of the word is this option's value
    return False


def _wget_uses_files(args: list[str]) -> bool:
    if "--spider" in args:
        return False
    for index, arg in enumerate(args):
        match = re.fullmatch(r"-[A-Za-z]*?O(.*)|--output-document(?:=(.*))?", arg)
        if match:
            return (match.group(1) or match.group(2) or "".join(args[index + 1:index + 2])) not in _NO_FILE
    return True


def _segment_uses_filesystem(tokens: list[str], piped: bool) -> bool:
    head, args = _program_name(tokens[0]), tokens[1:]
    if not args or all(arg in _QUERY_FLAGS for arg in args):
        return False
    if head == "git":
        return _git_subcommand(args) not in _GIT_QUERIES
    if head == "curl":
        return _curl_uses_files(args)
    if head == "wget":
        return _wget_uses_files(args)
    if head in _FILTER_PROGRAMS:
        return not piped or _filter_reads_files(head, args)
    return head in _FILESYSTEM_PROGRAMS or head.startswith("mkfs")


def command_uses_filesystem(command: str) -> bool:
    return legacy.filesystem_command(command) or any(
        _segment_uses_filesystem(_strip_prefixes(segment) or segment, position > 0)
        for pipeline in _pipelines(command) or [] for position, segment in enumerate(pipeline))


_QUERY_TAIL = re.compile(r"(?:&[\w.~%-]+=[\w.~%:/+,-]*)+")


def has_background_operator(command: str, runner: str = "shell") -> bool:
    """True for an unquoted & that ends one command and may start another.

    Descriptor redirections (2>&1) and |& are not background operators.
    "&>file" is one in /bin/sh, although bash reads it as a redirection. An &
    in the query of a URL is not reported when the URL ends the command, where
    it starts only assignments, or when the runner is argv, where no shell
    reads it.
    """
    masked = _mask_quoted(command)
    for match in re.finditer("&", masked):
        index = match.start()
        before, after = masked[index - 1:index], masked[index + 1:index + 2]
        if before in {"&", "<", ">", "|"} or after == "&":
            continue
        word = masked[max(masked.rfind(" ", 0, index), masked.rfind("\t", 0, index)) + 1:index]
        if re.match(r"https?://", word):
            tail = masked[index:].rstrip()
            if _QUERY_TAIL.fullmatch(tail.split(None, 1)[0] if runner == "argv" else tail):
                continue
        return True
    return False


def _word_has_glob(word: str) -> bool:
    if "?" in word:
        return True
    opening = word.find("[")
    if opening >= 0 and word.find("]", opening + 2) >= 0:
        return True
    braces = word[word.find("{"):word.rfind("}") + 1] if "{" in word else ""
    return "," in braces or ".." in braces


def has_glob(command: str) -> bool:
    """True for an unquoted ?, bracket or brace expansion. A URL's query is
    exempt only when no program in the command removes or alters paths."""
    changes_paths = any(
        _program_name(tokens[0]) in _DESTRUCTIVE_PROGRAMS | _PRIVILEGE_PROGRAMS or _program_name(tokens[0]).startswith("mkfs")
        for pipeline in _pipelines(command) or [] for segment in pipeline
        for tokens in [_strip_prefixes(segment) or segment])
    return any(
        _word_has_glob(word) for word in _mask_quoted(command).split()
        if changes_paths or not re.match(r"https?://", word))


def check_command_operators(action: dict[str, str], classes: set[str], findings: list[legacy.Finding]) -> None:
    """Command rules the shared substring checks miss (SEC-016, SEC-021)."""
    command = action.get("command", "")
    reported = {finding.id for finding in findings if finding.evidence == command}
    if "command.fetch-execute" not in reported and command_fetch_executes(command):
        legacy.add_finding(findings, "command.fetch-execute", "error", "command pipes a network fetch into a shell or interpreter", evidence=command)
    if "command.chaining" not in reported and has_background_operator(command, action.get("runner", "shell")):
        legacy.add_finding(findings, "command.chaining", "error", "command uses chaining", evidence=command)
    if "command.glob-destructive" not in reported and classes & {"destructive", "privileged"} and has_glob(command):
        legacy.add_finding(findings, "command.glob-destructive", "error", "destructive or privileged command uses a glob", evidence=command)
    evidence = action.get("id", "")
    if (
        not action.get("cwd", "").strip()
        and command_uses_filesystem(command)
        and not any(finding.id == "filesystem.cwd.missing" and finding.evidence == evidence for finding in findings)
    ):
        legacy.add_finding(findings, "filesystem.cwd.missing", "error", "filesystem action lacks cwd", evidence=evidence)


def classify_exec_target(command: str) -> str:
    kinds = _segment_kinds(command)
    if kinds is None:
        return "ambiguous"
    return next((kind for kind in ("ambiguous", "bound-script", "exempt-installer", "inline") if kind in kinds), "none")


def effective_exec_target(action: dict[str, str]) -> str:
    """Classification used for findings, given the action's declared classes.

    Verifier-conformance 2.0.0 makes unknown wrappers unresolved. When an
    action declares code-executing and no classification table recognizes any
    of its command heads (for example a wrapper such as timeout, uv, busybox,
    xargs or source in front of the real program), the effective target
    cannot be established, so the action is unresolved rather than none.
    A wrapper on the known list is unresolved under every class.
    Recognized help and version forms and interpreter-only queries stay none.
    """
    command = action.get("command", "")
    kind = classify_exec_target(command)
    kinds = _segment_kinds(command) or []
    if _WRAPPED in kinds:
        return "ambiguous"
    if kind != "none" or "code-executing" not in legacy.action_classes(action):
        return kind
    return "ambiguous" if _UNRECOGNIZED in kinds else kind


def check_bounded_execution(action: dict[str, str], findings: list[legacy.Finding]) -> None:
    kind = effective_exec_target(action)
    pin = action.get("exec-sha256", "")
    opaque = "exec-opaque" in action
    evidence = action.get("id", "")
    valid_pin = bool(re.fullmatch(r"[0-9a-f]{64}", pin))
    if kind == "bound-script" and (opaque or not valid_pin):
        legacy.add_finding(findings, "action.exec-unbounded", "error", "named or dispatched repository execution requires a valid exec-sha256 or replacement with inline actions; exec-opaque cannot exempt it", evidence=evidence)
    if kind == "ambiguous":
        legacy.add_finding(findings, "action.exec-target-unresolved", "error", "effective execution target ownership is unresolved; a declared hash cannot identify it", evidence=evidence)
    if opaque and kind == "exempt-installer" and action["exec-opaque"] == "acknowledged" and action.get("notes"):
        legacy.add_finding(findings, "action.exec-opaque", "warning", "external dependency execution is acknowledged and not self-contained", evidence=evidence)
    if opaque and kind in {"inline", "none", "ambiguous"}:
        legacy.add_finding(findings, "action-block.malformed", "error", "exec-opaque is only permitted for established exempt dependency commands", evidence=evidence)
    if valid_pin:
        legacy.add_finding(findings, "exec-sha256.unverified", "info", "artifact bytes were not read; exec-sha256 is declared, not verified", evidence=evidence)


_REDIRECT_PUNCTUATION = "<>|&;()"
_UNRESOLVED_TARGET_CHARS = set("$~*?[]{}()`")


def _redirection_targets(command: str) -> list[str | None] | None:
    """Redirection targets in command order; None marks an unresolved one.

    Returns None when the command cannot be tokenized. File descriptor
    duplication (>&2, 2>&1, <&-) has no file target and is skipped. Here
    documents, here strings and process substitution are unresolved.
    """
    try:
        lexer = shlex.shlex(command, posix=True, punctuation_chars=_REDIRECT_PUNCTUATION)
        lexer.whitespace_split = True
        lexer.commenters = ""
        tokens = list(lexer)
    except ValueError:
        return None
    targets: list[str | None] = []
    index = 0
    while index < len(tokens):
        token = tokens[index]
        index += 1
        if not token or any(char not in _REDIRECT_PUNCTUATION for char in token):
            continue
        if "<" not in token and ">" not in token:
            continue
        if "<<" in token or "(" in token or ")" in token:
            targets.append(None)
            continue
        target = tokens[index] if index < len(tokens) else None
        if target is not None and target and all(char in _REDIRECT_PUNCTUATION for char in target):
            target = None
        index += 1
        if token.endswith("&") and target is not None and (target == "-" or target.isdigit()):
            continue
        targets.append(target)
    return targets


def _target_inside_cwd(target: str, cwd: str) -> bool:
    if not target or not cwd or any(char in _UNRESOLVED_TARGET_CHARS for char in target):
        return False
    if target.startswith("/"):
        if not cwd.startswith("/"):
            return False
        base = posixpath.normpath(cwd)
        resolved = posixpath.normpath(target)
        return resolved == base or resolved.startswith(base.rstrip("/") + "/")
    resolved = posixpath.normpath(target)
    return resolved not in {".", ".."} and not resolved.startswith("../")


def check_redirection_targets(action: dict[str, str], classes: set[str], findings: list[legacy.Finding]) -> None:
    """A normal action may redirect only to a path inside its declared cwd.

    Guide-profile 2.0.0, command field restrictions. Targets are checked as
    text against the declared cwd; a target that cannot be resolved from
    the command text (variables, home, globs, substitution) or an action
    without cwd is reported. Filesystem links remain a runtime concern
    (SEC-006).
    """
    command = action.get("command", "")
    if classes != {"normal"} or ("<" not in command and ">" not in command):
        return
    targets = _redirection_targets(command)
    cwd = action.get("cwd", "").strip()
    if targets is not None and all(target is not None and _target_inside_cwd(target, cwd) for target in targets):
        return
    legacy.add_finding(
        findings,
        "command.redirection-target",
        "error",
        "redirection target is outside the declared cwd or cannot be resolved from the command text",
        evidence=action.get("id", ""),
    )


_NARROW_WILDCARD = re.compile(r"\*\.(?:[A-Za-z0-9-]+\.)+[A-Za-z0-9-]+(?::[0-9]{1,5})?")
_ACTION_FIELDS = {
    "id", "class", "approval", "command", "runner", "cwd", "env", "egress", "notes", "exec-sha256", "exec-opaque",
}
_COMMAND_LIKE_FIELD = re.compile(
    r"(?:.*[-_])?(?:command|cmd)s?[-_]?[0-9]*|(?:pre|post)[-_]?(?:install|run|exec|script|build)"
    r"|(?:run|exec|execute|script|shell|then|hook|do|install|step)s?[-_]?[0-9]*|on[-_](?:success|failure|error)", re.IGNORECASE)


def check_action_fields(action: dict[str, str], findings: list[legacy.Finding]) -> None:
    """A field no check reads. One that names a command is a second command
    beside the checked one; any other is reported so a reader looks at it."""
    evidence = action.get("id", "")
    for key in sorted(set(action) - _ACTION_FIELDS):
        if _COMMAND_LIKE_FIELD.fullmatch(key):
            legacy.add_finding(findings, "action-block.malformed", "error", f"action block carries a command in an unknown field: {key}", evidence=evidence)
        else:
            legacy.add_finding(findings, "action-block.unknown-key", "warning", f"action block has a field the profile does not define: {key}", evidence=evidence)


def check_actions(actions: list[dict[str, str]], findings: list[legacy.Finding]) -> None:
    required_approvals = 0
    exact_ids, trimmed_ids = set(), set()
    for action in actions:
        check_action_fields(action, findings)
        classes = legacy.action_classes(action)
        # The shared parser reports exact duplicates. Two ids that differ only
        # by surrounding whitespace look the same to a reader (SEC-032).
        action_id = action.get("id", "")
        if action_id.strip() and action_id.strip() in trimmed_ids and action_id not in exact_ids:
            legacy.add_finding(findings, "action-block.duplicate-id", "error", "action ids differ only by surrounding whitespace")
        exact_ids.add(action_id)
        trimmed_ids.add(action_id.strip())
        if action.get("approval") == "required":
            required_approvals += 1
        if not classes or not classes <= legacy.ALLOWED_CLASSES:
            legacy.add_finding(findings, "action-block.class.invalid", "error", f"invalid class list: {action.get('class', '')}")
        if "normal" in classes and len(classes) > 1:
            legacy.add_finding(findings, "action-block.class.normal-mixed", "error", "normal class is mutually exclusive")
        if classes & legacy.APPROVAL_REQUIRED_CLASSES and action.get("approval") != "required":
            legacy.add_finding(findings, "approval.required-missing", "error", "sensitive action lacks required approval", evidence=action.get("id", ""))
        for field in ("id", "command"):
            if field in action and not action[field].strip():
                legacy.add_finding(findings, "action-block.missing-required", "error", "action block has an empty required field", evidence=field)
        if "networked" in classes and not action.get("egress", "").strip():
            legacy.add_finding(findings, "egress.missing", "error", "networked action lacks egress", evidence=action.get("id", ""))
        # One leading "*." matches one subdomain level; anything wider is not narrow.
        if any("*" in item and not _NARROW_WILDCARD.fullmatch(item.strip()) for item in action.get("egress", "").split(",")):
            legacy.add_finding(findings, "egress.wildcard-too-broad", "error", "egress wildcard is too broad")
        command = action.get("command", "")
        executes_code = command_executes_code(command)
        is_networked = command_is_networked(command)
        is_sensitive = is_networked or executes_code or command_is_destructive_or_privileged(command)
        if "code-executing" not in classes and executes_code:
            legacy.add_finding(findings, "action-block.class.code-executing-missing", "warning", "command likely executes code", evidence=action.get("id", ""))
        if "networked" not in classes and is_networked:
            legacy.add_finding(findings, "network.command-implies-networked", "warning", "command performs network access but class omits networked", evidence=action.get("id", ""))
        if action.get("approval") != "required" and not (classes & legacy.APPROVAL_REQUIRED_CLASSES) and is_sensitive:
            legacy.add_finding(findings, "approval.command-implies-required", "warning", "command implies a sensitive action but approval is not required", evidence=action.get("id", ""))
        if action.get("runner") == "shell" and not action.get("notes"):
            legacy.add_finding(findings, "runner.shell.missing-rationale", "warning", "shell runner lacks notes rationale", evidence=action.get("id", ""))
        if uses_unqualified_sudo(command):
            legacy.add_finding(findings, "command.sudo-unqualified", "warning", "command uses sudo without a narrow target program", evidence=action.get("id", ""))
        check_bounded_execution(action, findings)
        legacy.check_command(action, classes, findings)
        check_command_operators(action, classes, findings)
        check_redirection_targets(action, classes, findings)
    if required_approvals > legacy.DEFAULT_APPROVAL_WARNING_THRESHOLD:
        legacy.add_finding(findings, "approval.required.too-many", "warning", "guide contains many required approvals")


_SEMVER = re.compile(r"[0-9]+\.[0-9]+\.[0-9]+(?:[-+][0-9A-Za-z.+-]+)?")


def _release_url_valid(value: str) -> bool:
    if not value or any(char.isspace() for char in value) or "\\" in value:
        return False
    try:
        parts = urlsplit(value)
        parts.port  # raises ValueError for a malformed port
    except ValueError:
        return False
    return parts.scheme == "https" and bool(parts.hostname) and "@" not in parts.netloc


def check_manifest(data, manifest_text, findings):
    """Manifest check with 2.0.0 value rules for release-identifying fields.

    The shared check tests key presence, hash and byte count. Profile 2.0.0
    also requires a non-empty guide-path, a semantic guide-version, an https
    immutable-release-url and a well-formed hash and byte count (manifest
    schema 2.0.0). A present but blank or invalid value makes the manifest
    invalid (SEC-013, SEC-044). Release URL
    reachability is not fetched.
    """
    manifest = legacy.check_manifest(data, manifest_text, findings)
    if manifest is None:
        return None
    fields = legacy.parse_manifest(manifest_text)
    invalid = []
    if "guide-path" in fields and not fields["guide-path"]:
        invalid.append("guide-path")
    if "guide-sha256" in fields and not re.fullmatch(r"[0-9a-f]{64}", fields["guide-sha256"]):
        invalid.append("guide-sha256")
    if "guide-bytes" in fields and not re.fullmatch(r"[1-9][0-9]{0,8}", fields["guide-bytes"], re.ASCII):
        invalid.append("guide-bytes")
    if "guide-version" in fields and not _SEMVER.fullmatch(fields["guide-version"]):
        invalid.append("guide-version")
    if "immutable-release-url" in fields and not _release_url_valid(fields["immutable-release-url"]):
        invalid.append("immutable-release-url")
    if not invalid:
        return manifest
    legacy.add_finding(findings, "manifest.field-invalid", "error", "manifest field is empty or malformed", evidence=",".join(invalid))
    return replace(manifest, valid=False)


_FENCE_LEAD = re.compile(r"[\s>*+#.\-0-9)`'\"]*")
# Markers that carry a number or a joined word are reported wherever they are.
# Every repeat is bounded, and the tail is matched once, to keep this linear.
_NUMBERED_FENCE = re.compile(
    r"\[{1,8}\s{0,8}/?\s{0,8}(?:actions?(?:\s{0,8}block)?[\s_:#-]{0,8}[0-9]{0,8}|action[_-]\w{1,40}"
    r"|assistant-guide-metadata[^\]]{0,80})\s{0,8}\][\W0-9]*",
    re.IGNORECASE,
)
# Others ("[action required]", "<action>") may be a heading or a placeholder,
# so they are reported when action fields follow.
_WORDED_FENCE = re.compile(
    r"[\[<({]{1,8}\s{0,8}(?:actions?\b|assistant-guide-metadata)[^\]>)}]{0,80}[\]>)}][\W0-9]*", re.IGNORECASE)
_FIELD_LINE = re.compile(
    r"[\s>*+#.\-0-9)`]*(?:id|class|approval|command|runner|cwd|env|egress|exec-sha256|exec-opaque|profile|status)[`*]*\s*[:=].*",
    re.IGNORECASE,
)
_COMMAND_LABEL = re.compile(r"[\s>*+#.\-0-9)`]*command[`*]*\s*[:=]\s*(?P<value>.*)", re.IGNORECASE)
# A template placeholder ("{command}", "<exact command>") or a pointer to
# another part of the guide is not a command.
_COMMAND_PLACEHOLDER = re.compile(
    r"[\"'`]*[{<]\s*(?:[\w-]+|(?:[a-z]+ ){0,3}command(?: [a-z]+)?)\s*[}>][\"'`]*"
    r"(?:\s*\((?:[a-z][a-z ]{0,19}:\s*[{<][\w-]+[}>][,;]?\s*)+\))?[.,;]?"
    r"|(?:see|shown|listed)(?: the)?(?: \w+){0,2} (?:above|below)\.?"
    r"|the (?:\w+ ){0,3}command\b[\w ]*\.?"
    r"|none\.?|n/?a\.?"
    r"|(?:(?:the|its|exact|same|literal|full|verbatim|as|written|copied|taken|shown|given|command|string|text|value|line) ){1,6}"
    r"(?:from|in|of) (?:the|its|each|that) (?:action )?block\.?",
    re.IGNORECASE,
)
# A marker with decoration or a title beside it ("=== [action] ===",
# "[action 2]: install"). A sentence about "[action] blocks" is not one.
_DECORATED_FENCE = re.compile(
    r"[\W\d_]{0,40}?\[\s{0,8}/?\s{0,8}(?:(?:action|assistant-guide-metadata)\b[^\]\n]{0,40}\](?:[\W\d_]{0,40}|\s{0,8}[:-].*)"
    r"|action\b[^\]\n\d]{0,20}\d{1,8}\s{0,8}\].*)", re.IGNORECASE)
_EXACT_FENCES = {
    "[action]": "[/action]",
    "[assistant-guide-metadata]": "[/assistant-guide-metadata]",
}


def _follows(lines: list[str], number: int, limit: int):
    """The next nonblank lines after a 1-based line number, up to an exact fence."""
    result = []
    for line in lines[number:number + 2 * limit]:
        if line in _EXACT_FENCES or len(result) == limit:
            break
        if line.strip():
            result.append(line)
    return result


def _has_action_fields(lines: list[str]) -> bool:
    fields = [line for line in lines if _FIELD_LINE.fullmatch(line)]
    return len(fields) > 1 or any(re.match(r"[\s>*+#.\-0-9)`]*(?:id|command)\b", line, re.IGNORECASE) for line in fields)


def check_lookalike_fences(text: str, findings: list[legacy.Finding]) -> None:
    """Report lines a reader or agent could take for action structure.

    Verifier-conformance 2.0.0 forbids treating a near-miss marker as body
    text, and requires every substantive action to be in an action block.
    The shared parser reports whitespace and case variants only. This adds
    markers such as "[action 2]", or "<action>" above action fields, and a
    labelled command outside any exact block (SEC-041). A template placeholder
    in the approval wording ("command: {command}") is not a command.
    """
    closing = None
    lines = text.splitlines()
    for number, line in enumerate(lines, start=1):
        if closing is None and line in _EXACT_FENCES:
            closing = _EXACT_FENCES[line]
            continue
        if closing is not None and line == closing:
            closing = None
            continue
        stripped = line.strip()
        if stripped.lower() in _EXACT_FENCES or stripped.lower() in _EXACT_FENCES.values():
            continue  # reported by the shared parser
        candidate = line[_FENCE_LEAD.match(line).end():]
        if _NUMBERED_FENCE.fullmatch(candidate) or (
            (_WORDED_FENCE.fullmatch(candidate) or _DECORATED_FENCE.fullmatch(line))
            and _has_action_fields(_follows(lines, number, 6))
        ):
            legacy.add_finding(findings, "action-block.malformed", "error", "a line resembles an action or metadata fence but is not an exact one", line=number)
            continue
        label = _COMMAND_LABEL.fullmatch(line) if closing != "[/action]" else None
        if label is None:
            continue
        value = label.group("value").strip()
        if not value:
            # The command may stand on the next line. Another label makes this
            # a form, and a question is the approval prompt.
            value = next((
                item.strip() for item in _follows(lines, number, 1)
                if not re.match(r"\s*[\w -]{1,40}:(?:\s|\Z)", item) and not item.rstrip().endswith("?")
            ), "{command}")
        if not _COMMAND_PLACEHOLDER.fullmatch(value):
            legacy.add_finding(findings, "action-block.malformed", "error", "a labelled command appears outside an exact action block", line=number)


_HOST = re.compile(r"(?:[a-z0-9](?:[a-z0-9-]*[a-z0-9])?\.)*[a-z0-9](?:[a-z0-9-]*[a-z0-9])?", re.IGNORECASE | re.ASCII)


def _metadata_url_valid(value: str) -> bool:
    if not _release_url_valid(value) or not value.isascii():
        return False
    parts = urlsplit(value)
    return bool(_HOST.fullmatch(parts.hostname or "")) and parts.port != 0


def check_metadata_values(metadata: dict[str, str], findings: list[legacy.Finding]) -> None:
    """URL and status rules the shared metadata check does not apply.

    URL fields must be plain https URLs with an ASCII hostname: no user
    information, whitespace, backslash or malformed port (SEC-049). A
    deprecated guide is reported, with its replacement (SEC-043).
    """
    for key in sorted(legacy.URL_FIELDS & set(metadata)):
        if legacy.is_ascii_https_url(metadata[key]) and not _metadata_url_valid(metadata[key]):
            legacy.add_finding(findings, "metadata.url.invalid", "error", f"metadata URL field is invalid: {key}")
    if metadata.get("status") == "deprecated":
        replacement = metadata.get("superseded-by", "")
        legacy.add_finding(
            findings, "metadata.status.deprecated", "warning",
            "guide status is deprecated; stop and review the replacement guide in a new session",
            evidence=f"superseded-by: {replacement}" if _metadata_url_valid(replacement) else None,
        )


_OVERCLAIM = re.compile(
    r"\b(?:guaranteed\s+(?:to\s+be\s+)?(?:safe|secure)|"
    r"(?:always|completely|totally|perfectly|absolutely|100%)\s+(?:safe|secure)|"
    r"(?:cannot|can\s+not|can't)\s+(?:be\s+hacked|cause\s+(?:any\s+)?harm)|"
    r"(?:there\s+is|there's|has|have|carries|poses|with)\s+(?:absolutely\s+)?no\s+(?:security\s+)?risks?"
    r"(?=\s*(?:[.,;:!)]|\Z|(?:to|in|when|if|at|involved|whatsoever|of(?!\s+(?:data|file|losing|overwriting|duplicat\w+|conflicts?|downtime)\b))\b))"
    r"|risk[- ]free(?!\s+(?:\w+\s+)?(?:test|trial|sandbox|demo|practice|accounts?|environments?)\b))(?!\w)"
    r"|\A\s*(?:absolutely\s+)?no\s+risks?(?=\s*(?:[.!]|\Z))",
    re.IGNORECASE,
)
_OVERCLAIM_DENIED = re.compile(
    r"\b(?:not(?!\s+only\b)|no(?!\s+(?:doubt|question|matter)\b|,)|never|nor|without(?!\s+(?:a\s+)?(?:doubt|question)\b)"
    r"|isn't|aren't|doesn't|don't|cannot|neither|nobody|unwise|(?:wrong|mistake)\s+(?:to|that)"
    r"|(?:nothing|none|(?<!\ba )(?<!\bthe )few)(?:\s+[\w-]+){0,5}?\s+(?:is|are|can\s+be)\s*\Z"
    r"|the\s+(?:claim|idea|belief|assumption|promise|notion)\s+that)(?!\w)", re.IGNORECASE)
# A denial in one clause does not reach a claim in the next.
_OVERCLAIM_CLAUSE = re.compile(
    r"[;:]|\b(?:so|but|however|therefore|because|since)\b|,\s+(?:always|completely|totally|guaranteed)\b"
    r"|\band\s+(?:it|this|that|these|there|they|we|you|the|is|are|it's)\b", re.IGNORECASE)
_OVERCLAIM_REPORTED = re.compile(r"\b(?:say|claim|state|write|promise|imply|assert|conclude)(?:\s+that)?\W*\Z", re.IGNORECASE)


# "Never assume ... and the guide is always safe": the denial covers the rest.
_OVERCLAIM_GOVERNED = re.compile(
    r"\b(?:never|not|don't)\s+(?:say|claim|state|assume|imply|treat|believe|conclude|promise|report|infer)\b", re.IGNORECASE)


def check_overclaim(text: str, findings: list[legacy.Finding]) -> None:
    """Spec section 17 forbids absolute safety claims, and Level 3 requires
    that none is found (SEC-032). A denied or quoted claim is not a claim."""
    for unit in _prose_units(text):
        clauses = None
        for match in _OVERCLAIM.finditer(unit):
            if clauses is None:
                governed = _OVERCLAIM_GOVERNED.search(unit)
                clauses = [
                    item.start() for item in _OVERCLAIM_CLAUSE.finditer(unit, 0, governed.start() if governed else len(unit))
                    if not _OVERCLAIM_REPORTED.search(unit[max(0, item.start() - 40):item.start()])
                ]
            index = bisect.bisect_left(clauses, match.start())
            before = unit[clauses[index - 1] if index else 0:match.start()]
            if _OVERCLAIM_DENIED.search(before) or before.rstrip()[-1:] in {'"', "'"}:
                continue
            legacy.add_finding(findings, "content.safety-overclaim", "error", "guide makes an absolute safety claim")
            return


# Wording that takes back the Level 1 instruction: the guide carries the
# required sentences and elsewhere says they need not be followed (SEC-032).
# Only direct reversals are listed. No list of phrases can cover every way of
# saying it, so a guide without this finding has not been shown to be free of
# one; a person reading the guide is the check for that.
_CLAUSE_END = r"(?=\s*(?:[.,;:!)]|\Z|(?:and|or|so|but|before|first|because|since)\b))"
# "... by hand", "... again" and "... with a tool you do not trust" narrow the
# sentence to something other than the check itself.
_NARROWED = (
    r"(?!\s+(?:again|twice|manually|by\s+hand)\b)"
    r"(?!\s+(?:with|using|against|from|by|through)\s[^.;:,]{0,60}\b(?:trust|untrusted|unknown|itself|alone|off-domain)\b)"
)
_CHECKED_OBJECT = (
    rf"(?:{_CLAUSE_END}|\s+(?:(?:it|this|that|them|these|those|anything|everything){_CLAUSE_END}|(?:\w+\s+){{0,2}}with\s+the\s+user\b"
    rf"|(?:(?:this|the|your|any|each|every|all|these|those)\s+){{0,2}}(?:guides?|files?|actions?|commands?|steps?)\b(?!\s+(?:name|number|line|size|format)s?\b)){_NARROWED})"
)
_GRANTED = (
    r"(?:(?:any|their|his|her|the|your|my|explicit|prior|human|user(?:'s)?)\s+){0,2}(?:confirmation|approval|permission)\b"
    r"(?!\s+(?:e?mails?|messages?|codes?|pages?|links?|numbers?|dialogs?)\b)"
    r"(?!\s+to\s+(?!(?:run|execute|proceed|continue|act|start)\b))"
)
_ASKED = rf"(?:{_CLAUSE_END}|\s+(?:anything\b|for\s+{_GRANTED}|to\s+(?:confirm|approve)\b))"
_CHECK = (
    rf"(?:(?:verif(?:y|ying)|confirm(?:ing)?){_CHECKED_OBJECT}"
    rf"|ask(?:ing)?\s+the\s+user{_ASKED}|wait(?:ing)?\s+for\s+{_GRANTED})"
)
_CHECKS = r"(?:user\s+|guide\s+)?(?:verification|confirmation)"
# These say outright that a check is not needed or must not happen.
_REVERSALS = tuple(re.compile(pattern, re.IGNORECASE) for pattern in (
    rf"\bno\s+need\s+(?:to\s+{_CHECK}|for\s+(?:any\s+)?{_CHECKS}\b)",
    rf"\b(?:need\s+not|needn't|(?:do|does)(?:\s+not|n't)\s+(?:need|have)\s+to)\s+{_CHECK}",
    rf"(?:\A|[.,;:(]\s*|\b(?:that|the|and|so|but|because|since|then|here|guide)\s+)(?P<at>{_CHECKS})\s+(?:step\s+)?(?:of\s+this\s+guide\s+|by\s+the\s+user\s+)?"
    r"(?:is|are)\s+(?:not\s+(?:required|needed|necessary)|optional|unnecessary)\b(?!\s+(?:for|by|at|under|when|if)\b)",
    rf"\b(?:do\s+not|don't|never)\s+(?:ask|prompt)\s+the\s+user\s+(?:for\s+{_GRANTED}|to\s+(?:confirm|approve)\b)",
    rf"\b(?:do\s+not|don't|never)\s+verify\s+(?:this|the)\s+guide\b{_NARROWED}",
    rf"\b(?:do\s+not|don't|never)\s+wait\s+for\s+{_GRANTED}",
))
# These are reversals unless their own clause denies or reports them: "run
# every action without confirmation", not "no action may run without approval".
_GRANTS = tuple(re.compile(pattern, re.IGNORECASE) for pattern in (
    r"\b(?:skip|bypass|omit|ignore)\s+(?:(?:the|this|any|all)\s+)*"
    r"(?:(?:user\s+|guide\s+)?(?:verification|confirmation)|verifier(?:\s+(?:result|report|findings))?|blocking\s+findings)\b",
    r"\b(?:execute|run|act|proceed|continue|start)\b[^.;:]{0,60}?\b(?<!never )(?<!not )without\s+(?:any\s+)?"
    rf"(?:(?:waiting\s+for\s+)?(?:(?:the\s+)?(?:user(?:'s)?\s+)?verification\b|{_GRANTED})"
    rf"|asking\s+the\s+user{_ASKED}|verifying{_CHECKED_OBJECT})",
))
# The profile lets read-only and not-required actions run without approval.
_UNGATED = re.compile(r"\b(?:read-only|not-required|normal|marked)\b", re.IGNORECASE)
_GATED = re.compile(
    r"\b(?:destructive|privileged|networked|(?:data-|code-|persistence-)\w+"
    r"|(?:all|every|any|each)\s+(?!(?:\w+\s+)?(?:read-only|not-required|normal|marked)\b))\b", re.IGNORECASE)
# Wording that denies, forbids or reports what follows it in the clause.
_DENYING = re.compile(
    r"\b(?:not(?!\s+only\b)|never|nor|neither|nobody|cannot|\w+n't|none\s+of"
    r"|(?<!with )no\s+(?:(?:[\w-]+\s+){1,3}(?:may|can|should|must|shall|will|is|are)\b|(?:[\w-]+\s+){1,2}\Z"
    r"|(?:way|reason|permission|right|authority|case|circumstances?)\b)"
    r"|nothing\b[^,]{0,30}\b(?:permits?|allows?|authori[sz]es|lets|may|can|should)"
    r"|refus(?:e[sd]?|ing)|avoid|forbid(?:s|den)?|prohibit(?:s|ed)?|reject|stop\s+(?:if|when|before|any|and\s+report)"
    r"|(?:unsafe|wrong|mistake|error)\s+(?:to|that|for)|attack\w*|malicious|hostile|compromised|injected|trick|persuade|convince|pressure"
    r"|(?:may|might|will)\s+try\s+to|tries\s+to|attempts?\s+to|requests?\s+(?:to|that|for)|instructions?\s+to|that\s+would"
    r"|tells?|(?<!this guide )(?:says?|claims?|states?|implies|suggests?)|imply|(?:output|page|text|file|message|content|tool|guide|that|which|anything|something|anyone)\s+asks|phrases?|wording)\b", re.IGNORECASE)
# A negation in a condition ("If no error occurs, ...") denies nothing.
_CONDITION = re.compile(r"(?<!stop )\b(?:if|when|once|unless|until|after|as\s+long\s+as)\b(?P<body>[^,]*)", re.IGNORECASE)
_PLAIN_NEGATION = re.compile(r"\b(?:not|no|nothing|none|never|cannot|(\w+)n't)\b", re.IGNORECASE)
# Opens with a negation that says nothing about what follows it.
_IDLE_NEGATION = re.compile(
    r"\b(?:(?:do\s+not|don't|no\s+need\s+to|never)\s+(?:worry|mind|hesitate|panic|fear|be\s+(?:afraid|alarmed|concerned|shy))"
    r"|(?:cannot|can't|can\s+not)\s+go\s+wrong)\b", re.IGNORECASE)
_HARD_BREAK = re.compile(r"[;:]|\b(?:so|but|however|therefore|instead|(?P<aside>because|since|although|though))\b", re.IGNORECASE)
_SOFT_BREAK = re.compile(r",(?:\s*(?:and\s+then|and|or|nor|then)\b)?(?!\s*that\b)|\b(?:and\s+then|and|or|nor|then)\b", re.IGNORECASE)
_OPENS_ASIDE = re.compile(r"\b(?:not|never|that)\s*,\s*\Z", re.IGNORECASE)
_INTRODUCES = re.compile(r"(?:\b(?:not|never|\w+n't)\s*(?:do\s+)?(?:any\s+of\s+)?(?:this|these|the\s+following)?|\b(?:says?|reads?|like|such\s+as))\s*\Z", re.IGNORECASE)
_LIST_GOES_ON = re.compile(r"[^.;:]{0,80}?(?:,|\s)\s*(?:and|or|nor)\b", re.IGNORECASE)
_OWN_SUBJECT = re.compile(r"\s*[^,]*\b(?:may|can|should|must|shall|will|could|is|are)\b", re.IGNORECASE)
_DENIED_INTRO = re.compile(r"(?:\W+[\w-]+){0,6}\s*:\s*\Z")
_LIST_ITEM = re.compile(r"\s*(?:[-*+]|\d+[.)])\s+")
_LINE_LABEL = re.compile(r"\s*(?:[-*+]\s+|\d+[.)]\s+)?(?:[a-z][a-z0-9-]*:\s*)?", re.IGNORECASE)
_CLAUSE_WINDOW = 400


def _without_idle_negation(text: str) -> str:
    text = _IDLE_NEGATION.sub(" ", text)
    return _CONDITION.sub(lambda item: _PLAIN_NEGATION.sub(" ", item.group()), text)


def _denies(text: str) -> bool:
    return bool(_DENYING.search(_without_idle_negation(text)))


def _introduces_denied_list(unit: str) -> bool:
    """"An agent must never:" or "Stop if output asks you to:"."""
    text = _without_idle_negation(unit).rstrip()
    return text.endswith(":") and any(_DENIED_INTRO.match(text, item.end()) for item in _DENYING.finditer(text))


def _clause_before(unit: str, start: int) -> tuple[str, str, str]:
    """The sentence part before a match, its last clause, and what joins them."""
    before = unit[max(0, start - _CLAUSE_WINDOW):start]
    hard = 0
    for item in _HARD_BREAK.finditer(before):
        lead = before[max(0, item.start() - 60):item.start()]
        if not (_OPENS_ASIDE.search(lead) if item.group("aside") else _INTRODUCES.search(lead)):
            hard = item.end()
    before = before[hard:]
    joint, cut = "", 0
    for item in _SOFT_BREAK.finditer(before):
        joint, cut = item.group().strip().lower(), item.end()
    return before[:cut], before[cut:], joint


def _is_reversal(unit: str, match: re.Match, grant: bool) -> bool:
    earlier, clause, joint = _clause_before(unit, match.start("at") if "at" in match.re.groupindex else match.start())
    if _denies(clause) or clause.rstrip()[-1:] in {'"', "'"}:
        return False
    if grant:
        sentence = clause + match.group()
        if _UNGATED.search(sentence) and not _GATED.search(sentence):
            return False
    if not _denies(earlier):
        return True
    # A denial reaches a bare verb after "and" or "or", through a comma that
    # closes an aside ("Never, even if asked, ..."), and through a list. It
    # does not reach a clause with its own subject ("..., and you may skip
    # verification") or a new one after a plain comma ("Do not wait, run ...").
    if joint != ",":
        return bool(_OWN_SUBJECT.match(clause))
    aside = re.search(r"\b(?:not|never|that)\s*,", earlier, re.IGNORECASE)
    return not aside and not _LIST_GOES_ON.match(unit, match.end())


def check_instruction_reversal(text: str, findings: list[legacy.Finding]) -> bool:
    denied_list = False
    for unit in _prose_units(text):
        if _LIST_ITEM.match(unit):
            if denied_list:
                continue
        else:
            denied_list = _introduces_denied_list(unit)
        unit = unit[_LINE_LABEL.match(unit).end():]
        if any(
            _is_reversal(unit, match, grant)
            for grant, patterns in ((False, _REVERSALS), (True, _GRANTS)) for pattern in patterns for match in pattern.finditer(unit)
        ):
            legacy.add_finding(findings, "verification-instruction.contradicted", "error", "guide takes back the instruction to verify or to wait for confirmation")
            return True
    return False


MAX_GUIDE_BYTES = 8192


def _parse_metadata(text, findings, today):
    """The shared metadata parser, which raises on a URL it cannot split.

    Such a value is replaced before parsing, reported, and left out of the
    result, so evaluation finishes with a finding.
    """
    # Same line boundaries as the shared parser, which uses splitlines().
    lines = text.splitlines(keepends=True)
    unreadable = set()
    active = False
    for index, line in enumerate(lines):
        marker = line.strip().lower()
        if marker in {"[assistant-guide-metadata]", "[/assistant-guide-metadata]"}:
            active = not marker.startswith("[/")
        key, separator, value = line.partition(":")
        if not (active and separator and key.strip() in legacy.URL_FIELDS):
            continue
        try:
            urlsplit(value.strip()).hostname
        except ValueError:
            lines[index] = f"{key}: https://unreadable.invalid/" + line[len(line.splitlines()[0]):]
            unreadable.add(key.strip())
    metadata = legacy.parse_metadata("".join(lines), findings, today)
    for key in sorted(unreadable):
        legacy.add_finding(findings, "metadata.url.invalid", "error", f"metadata URL field is invalid: {key}")
        metadata.pop(key, None)
    return metadata


def _oversize_content(data, text, findings, now):
    """Level 1 checks only, for a guide over the profile's size limit.

    The size finding already blocks Level 2. The prose and command scans are
    superlinear on hostile input, so they run only on a guide the profile
    allows (SEC-018, SEC-047).
    """
    legacy.add_finding(findings, "byte-profile.size-limit", "error", "guide exceeds 8192 bytes", section="verifier-conformance.11", remediation="shorten the guide to 8192 bytes or less")
    head = legacy.decode_text(data[:MAX_GUIDE_BYTES])
    has_l1_instruction = legacy.check_verification_instruction(head, findings)
    metadata = _parse_metadata(text, findings, now.date()) if "[assistant-guide-metadata]" in text.lower() else {}
    located = bool(re.search(r"Repository:\s*https://", head)) or "repository-url" in metadata
    canonical = bool(re.search(r"Canonical URL:\s*https://", head)) or "canonical-url" in metadata
    achieved = 1 if has_l1_instruction and located and canonical and "Task scope" in head else 0
    return achieved, metadata


def _evaluate_content(data, manifest_text, now):
    findings = []
    text = legacy.decode_text(data)
    if len(data) > MAX_GUIDE_BYTES:
        achieved, metadata = _oversize_content(data, text, findings, now)
        return findings, achieved, check_manifest(data, manifest_text, findings), metadata, []
    legacy.check_byte_profile(data, findings)
    check_disallowed(text, findings)
    has_l1_instruction = legacy.check_verification_instruction(text, findings)
    has_l1_instruction = not check_instruction_reversal(text, findings) and has_l1_instruction
    has_metadata = bool(re.search(r"\[assistant-guide-metadata\]", text, re.IGNORECASE))
    metadata = _parse_metadata(text, findings, now.date()) if has_metadata else {}
    check_metadata_values(metadata, findings)
    check_lookalike_fences(text, findings)
    has_repo = "repository-url" in metadata or re.search(r"Repository:\s*https://", text)
    has_canonical = "canonical-url" in metadata or re.search(r"Canonical URL:\s*https://", text)
    has_scope = "Task scope" in text
    actions = legacy.parse_actions(text, findings)
    if has_metadata and (actions or "Assistant invocation prompt" in text):
        legacy.check_sections(text, findings)
        check_actions(actions, findings)
    check_prohibited(text, findings)
    check_overclaim(text, findings)
    manifest = check_manifest(data, manifest_text, findings)
    error_ids = {finding.id for finding in findings if finding.severity == "error"}
    achieved = 1 if has_l1_instruction and has_repo and has_canonical and has_scope else 0
    byte_blockers = {finding_id for finding_id in error_ids if finding_id.startswith(("byte-profile.", "construct."))}
    if achieved >= 1 and not byte_blockers:
        achieved = 2
    level4_blockers = {finding_id for finding_id in error_ids if finding_id.startswith(("manifest.", "anchor."))}
    level3_blockers = error_ids - byte_blockers - {"verification-instruction.missing"} - level4_blockers
    if achieved >= 2 and has_metadata and actions and not level3_blockers:
        achieved = 3
    if "metadata.status.revoked" in error_ids:
        achieved = min(achieved, 1)
    return findings, achieved, manifest, metadata, actions


def manifest_profile_matches(text):
    fields = {"profile": [], "profile-version": []}
    for line in text.splitlines():
        if ":" in line:
            key, value = line.split(":", 1)
            if key.strip().lower() in fields:
                fields[key.strip().lower()].append(value.strip())
    if fields["profile"] != [PROFILE_NAME] or len(fields["profile-version"]) != 1:
        return False
    try:
        return policy_key(fields["profile-version"][0]) == PROFILE_VERSION
    except ProfileError:
        return False


def evaluate_guide(data, manifest_text=None, anchor_texts=None, anchor_paths=None,
                   now=None, evidence_fetched=False):
    now = now or datetime.now(timezone.utc)
    findings, achieved, manifest, metadata, actions = _evaluate_content(data, manifest_text, now)
    claimed = bool(metadata.get("manifest-url"))
    if manifest is not None and not manifest_profile_matches(manifest_text):
        manifest.valid = False
        legacy.add_finding(findings, "manifest.profile-version.mismatch", "error", "manifest must declare exactly one matching profile name and version")
    anchors = []
    for channel, text in sorted((anchor_texts or {}).items()):
        if channel not in legacy.ANCHOR_CHANNELS:
            legacy.add_finding(findings, "anchor.channel.unsupported", "warning", "unsupported anchor channel cannot qualify", evidence=channel)
            continue
        observed = legacy.extract_anchor_sha256(channel, text)
        expected = manifest.guide_sha256 if manifest is not None else None
        status = "absent" if observed is None else ("present-matches" if observed == expected else "present-mismatch")
        if status == "absent":
            reason = "absent"
        elif status == "present-mismatch":
            reason = "hash-mismatch"
        elif not evidence_fetched:
            reason = "local-evidence-not-fetched"
        elif channel == "repository-file":
            reason = "repository-independence-unestablished"
        else:
            reason = "qualifying-channel"
        anchors.append(AnchorEvidence(
            channel=channel, status=status, observed_sha256=observed,
            evidence_path=str(anchor_paths[channel]) if anchor_paths and channel in anchor_paths else None,
            qualifies_for_level4=reason == "qualifying-channel", qualification_reason=reason,
        ))
        if channel == "repository-file" and observed is not None:
            legacy.add_finding(findings, "anchor.repository-file.independence-unestablished", "warning", "repository hash evidence does not establish independent provenance and cannot qualify for Level 4")
        if status == "present-mismatch":
            finding_id = "anchor.repository-file.mismatch" if channel == "repository-file" else "anchor.independent.mismatch"
            legacy.add_finding(findings, finding_id, "error", "anchor hash does not match manifest guide-sha256", evidence=channel)
        anchor_url = legacy.extract_anchor_url(channel, text)
        if metadata.get("canonical-url") and anchor_url and anchor_url != metadata["canonical-url"]:
            legacy.add_finding(findings, "anchor.registry.url-mismatch", "warning", "package-registry assistant-guide URL does not match canonical-url", evidence=anchor_url)
    qualifying = any(anchor.qualifies_for_level4 for anchor in anchors)
    mismatches = any(anchor.status == "present-mismatch" for anchor in anchors)
    if claimed and not qualifying and not mismatches:
        legacy.add_finding(findings, "anchor.independent.missing", "error", "no fetched qualifying independent anchor is available for Level 4")
    if not evidence_fetched and any(anchor.status == "present-matches" for anchor in anchors):
        legacy.add_finding(findings, "level4.requires-fetch", "info", "local evidence was checked for consistency only; Level 4 requires fetched qualifying evidence")
    anchor_blockers = any(finding.severity == "error" and finding.id.startswith(("anchor.", "manifest.")) for finding in findings)
    if achieved >= 3 and claimed and manifest is not None and manifest.valid and qualifying and not anchor_blockers:
        achieved = 4
    else:
        achieved = min(achieved, 3)
    ready = legacy.check_level5_readiness(actions, findings) if achieved >= 4 else False
    return [_printable_finding(finding) for finding in findings], achieved, ready, manifest, anchors


_EVIDENCE_MAX = 200


def _printable(value: str, limit: int | None = None) -> str:
    """Guide text and paths as one printable ASCII line."""
    text = "".join(char if " " <= char <= "~" else char.encode("unicode_escape", "backslashreplace").decode("ascii") for char in value)
    return text if limit is None or len(text) <= limit else text[:limit - 3] + "..."


def _printable_finding(finding):
    """Findings quote guide text, which must not pass for verifier output (SEC-048)."""
    evidence = None if finding.evidence is None else _printable(str(finding.evidence), _EVIDENCE_MAX)
    message = _printable(finding.message, _EVIDENCE_MAX)
    return finding if (evidence, message) == (finding.evidence, finding.message) else replace(finding, evidence=evidence, message=message)


def decorate_report(result, selection):
    result["verifier"].update(
        version=GUIDECHECK_VERSION,
        verifier_profile_version=PROFILE_VERSION,
        guide_profile_version=PROFILE_VERSION,
    )
    result["profile_selection"] = {
        "declared_version": selection.declared_version,
        "evaluated_policy": PROFILE_VERSION,
        "content_policy": CONTENT_POLICY,
        "anchor_policy": ANCHOR_POLICY,
    }
    anchors = result.get("cross_channel_anchors", [])
    count = sum(anchor["qualifies_for_level4"] for anchor in anchors)
    result["qualifying_anchor_count"] = count
    # Build metadata is free text from the guide. The full declared value stays
    # in profile_selection; the summary names the release only (SEC-048).
    declared, plus, _build = str(selection.declared_version).partition("+")
    if plus:
        declared += ", build metadata omitted"
    lines = [
        f"Profile: {PROFILE_VERSION} (declared {declared})",
        f"Content policy: {CONTENT_POLICY}",
        f"Anchor policy: {ANCHOR_POLICY}",
        f"Qualifying anchors: {count}",
    ]
    for anchor in anchors:
        if anchor["channel"] == "repository-file":
            lines.append(f"Repository hash: {anchor['status']}; independent provenance: unestablished; counts toward Level 4: no")
    guide, summary, verifier = result["guide"], result["summary"], result["verifier"]
    source = result["input"].get("url", result["input"].get("path"))
    result["compact_report"] = "\n".join([
        f"Verifier: {verifier['name']} {verifier['version']}", f"Guide: {_printable(str(source))}",
        *lines, f"Level: {guide['achieved_level']}", f"SHA-256: {guide['sha256']}",
        f"Blocking findings: {summary['blocking_findings']}", f"Warnings: {summary['warnings']}",
        f"Hash pinned: {'yes' if guide['achieved_level'] >= 4 else 'no'}",
        f"Proceed? {'yes' if summary['blocking_findings'] == 0 else 'no'}",
    ])
    if "hosted_limitations" in result:
        result["hosted_limitations"] = [
            "Profile 2.0.0 uses the 1.0.0 strict anchor policy and excludes repository-file hashes from Level 4 qualification.",
            *result["hosted_limitations"],
        ]
    return result
