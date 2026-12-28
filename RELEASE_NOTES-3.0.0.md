# GuideCheck 3.0.0 release notes

Release version: 3.0.0

GuideCheck 3.0.0 is a software release with breaking changes to what the
verifiers accept by default and to what the scanner checks. It evaluates the
same profiles as 2.1.0. The latest released profile remains 2.0.0.

The version number is the software's. Draft profile 3.0.0, the
`restricted-argv-1` command grammar in `profiles/3.0.0/`, is a separate
document. It is unreleased, and this release does not change that. The local CLI
evaluates a guide under the draft only when the caller names it with
`--require-profile-version 3.0.0`; otherwise the guide is refused.

Frozen legacy and 1.0.0 evaluators, released profile text, schemas, fixtures and
the 0.7.1 self-guide are unchanged.

## Breaking changes

### Older profiles and unchecked commands are blocked by default

A guide's own declaration selects the evaluator, and commands are checked only
from Level 3. Before this release a caller who stated no requirement could get
`Proceed? yes` and exit 0 for a guide whose commands nobody had checked, or
whose author had chosen an older policy. Now `guidecheck verify`, the
`posix-json-v1` contract and the hosted verifier require profile 2.0.0 and
Level 3 unless told otherwise:

| Finding | Meaning | To accept it on purpose |
|---|---|---|
| `gate.profile-superseded` | The guide was evaluated under an older profile | `--require-profile-version`, or `required_profile_version` in a hosted request |
| `gate.level-not-met` | Nothing else blocks the guide, and its level is below the required one | `--level`, or `requested_level` in a hosted request |

`--allow-legacy` turns the default off in the local CLI. The hosted verifier has
no such switch. A guide that declares no version cannot be accepted by naming
one, so only `--allow-legacy` accepts it. The compact report shows the requirement on a new `Required:`
line, and `Proceed?` follows it. JSON reports gain a `gate` object.

Guides written for a 0.x profile or 1.0.0 are affected, GuideCheck's own 0.7.1
guide included: they keep their level and findings, and are blocked until they
migrate to 2.0.0 or the caller names their version.

A file over 8192 bytes is refused before a legacy or 1.0.0 evaluator reads it,
with or without `--allow-legacy`.

### The scanner checks characters only

`guidecheck scan` reports characters a reader does not see: invisible and
direction-changing Unicode, control characters and terminal escapes. Unicode
spaces and visible characters outside ASCII are counted, not reported. It no
longer looks for HTML comments or CSS-hidden text, and says so in its output.
`surface.hidden-html-comment` and `surface.css-hidden-text` are retired;
`surface.control-character` is new. A gate that relied on comment detection
needs another tool for it.

### Hosted connection errors share one code

A failed name lookup, connection, TLS handshake, timeout or read is reported as
`fetch-failed`. The codes that named the step are no longer returned. A malformed
`requested_level` is refused with `bad-request`.

## Profile 2.0.0 evaluation

The 2.0.0 evaluator is held more closely to the 2.0.0 text, so a guide that
relied on a gap now scores lower. The [changelog](CHANGELOG.md) lists each
change. The main ones: commands are read after shell quoting and prefixes are
resolved, near-misses of an action block are blocking, deprecated guides and
absolute safety claims are reported, and text that directly takes back the
verification instruction is blocking.

## Known limits

- Conformance is not safety. Wording, wrapper, interpreter and environment
  checks work from lists and cannot be complete.
- No GuideCheck verifier awards Level 4.
- The scanner allows one or two joiners or selectors where a script uses them.

## Security

This release resolves findings from the 2026-11-11 and 2026-11-22 audits. The
[security maintenance record](docs/security/maintenance.md) names each one with
its fix or accepted limit. Artifacts are signed with Sigstore cosign keyless, as
before; see [SECURITY.md](SECURITY.md).
