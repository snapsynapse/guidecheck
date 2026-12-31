# Changelog

All notable changes to GuideCheck's Human-Verifiable Assistant Guide profile and its companion documents are recorded here. The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/) conventions. Profile versions follow Semantic Versioning as defined in `spec.md` section 11.

## [Unreleased]

### Changed

- The README trial and the homepage example use release 3.0.0, with the output
  recaptured from a fresh clone of the `v3.0.0` tag.
- GuideCheck's own guide declares profile 2.0.0 and passes the default gate. It
  points readers at the 2.0.0 profile and a 2.0.0 example, where it used to teach
  the legacy profile that the verifiers block by default. `make test` now runs
  the guide through the gate with no options.

### Removed

- The guide's sidecar manifest (`assistant-guide-manifest.txt`, also served under
  `/.well-known/`) and its `manifest-url`, which claimed Level 4. No GuideCheck
  verifier awards Level 4. The guide's hash is still published in the DNS TXT
  record and in `security.txt`.

## [3.0.0] - 2026-12-27

Software release. The latest released profile remains 2.0.0, and draft profile
3.0.0 is a separate, unreleased document. Legacy and 1.0.0 evaluators, released
profiles, schemas, fixtures and the 0.7.1 self-guide are unchanged. What changes
is which results the verifiers accept by default.

### Changed (breaking)

- `guidecheck verify` and the hosted verifier block a guide by default unless it
  was evaluated under the latest released profile, 2.0.0, and reached Level 3.
  The new blocking findings are `gate.profile-superseded` and
  `gate.level-not-met`. They count in `summary.blocking_findings`, and the
  compact report gains a `Required:` line before `Proceed?`. Name a version
  (`--require-profile-version 0.7.1`, or `required_profile_version` in a hosted
  request) to accept an older profile, a level (`--level 2`, or
  `requested_level`) to accept a lower one, or pass `--allow-legacy` locally to
  turn the default off. JSON reports gain a `gate` object.
- The local CLI evaluates a guide under draft profile 3.0.0 only when the caller
  passes `--require-profile-version 3.0.0`. Before, the guide's own declaration
  selected the draft.
- A file over 8192 bytes is refused with `byte-profile.size-limit` before a
  legacy or 1.0.0 evaluator reads it. `--allow-legacy` does not change this.
- `guidecheck scan` checks characters only. It no longer reports HTML comments
  or CSS-hidden text: `surface.hidden-html-comment` and `surface.css-hidden-text`
  are retired. It reports code points that have no visible form, adds
  `surface.control-character`, counts other characters outside ASCII, and
  states what it does not check in its text and JSON output.
- The hosted verifier reports a failed name lookup, connection, TLS handshake,
  timeout or read as `fetch-failed`, where it named the failing step. A name that
  resolves to a non-public address gets the same answer.
- The hosted verifier refuses a `requested_level` that is not a whole number from
  1 to 4 with `bad-request`. It used the default before.
- `guidecheck scan` marks a file with bytes that are not UTF-8 as not fully read,
  and exits 3 when it finds nothing else.
- The fetcher states TLS 1.2 as its minimum version instead of relying on
  Python's default, which is the same.
- The release workflow's `publish` job runs in the `release` environment, so
  required reviewers can be set for it.

### Added

- `make eval` runs a triggering case and a near miss for every finding id the
  2.0.0 evaluator can emit, and holds a list of honest guides and commands to
  their recorded results. `make test` adds a seeded fuzz test of the 2.0.0
  evaluator and the scanner.

### Security

- The 2.0.0 evaluator is held more closely to its profile text. A 2.0.0 guide
  that relied on one of these gaps now scores lower. Legacy and 1.0.0 results
  are unchanged.
  - Commands are analysed after shell quoting, prefixes and interpreter options
    are resolved. An unquoted `&` (including `&>`, which `/bin/sh` reads as a
    background operator), `?`, bracket and brace globs in destructive actions,
    more filesystem programs with a missing or blank `cwd`, and any `*` in
    `egress` other than one leading `*.` are reported. A leading `*.` over a
    registrable name, such as `*.example.com`, was blocked and is now accepted,
    as the profile text says. `$'...'` and `$"..."` leave the target unresolved.
  - Interpreter options that can load code, assignments such as `BASH_ENV=` or
    `LD_PRELOAD=`, and known wrappers leave the target unresolved. More
    interpreters are recognized. These are lists by name and are not complete.
  - A numbered or joined near-miss of an action fence, a worded one above
    action fields, and a labelled command outside an exact block raise
    `action-block.malformed`. Approval placeholders such as `{command}` do not.
  - Deprecated guides raise `metadata.status.deprecated`; absolute safety claims
    raise `content.safety-overclaim`; `sudo` without a target program raises
    `command.sudo-unqualified`.
  - Blank or malformed manifest hashes and byte counts, and metadata URLs with
    user information or an invalid host or port, are errors. In local
    evaluation, a metadata URL that cannot be parsed is now a finding instead of
    a failed evaluation.
  - `tar`, `sort` and `git` forms that run another program, `java`, `dotnet`,
    `swift` and common build tools, and `pip install` of a path or archive are
    read as running code. Version and help forms of package tools, `pip list`
    and `command -v` are not.
  - An unknown field in an action block raises `action-block.unknown-key`, or
    `action-block.malformed` when it names a command, such as `pre-command`. A
    `command:` line in the metadata block also raises `action-block.malformed`.
  - A guide over 8192 bytes is not scanned past the Level 1 checks.
  - Text that directly takes back the verification instruction, such as "there
    is no need to verify" or "do not ask the user for confirmation", raises the
    new `verification-instruction.contradicted`. Phrase lists cannot cover every
    wording.
  - "Is not permission to ..., or skip approval gates" is read as one denial and
    no longer raises `prohibited.skip-approval`.
  - Guide text quoted in a report is bounded and printable, and the compact
    report omits build metadata from the declared version.
- Fetches use port 443 only (`blocked-port`), count headers and interim
  responses against the byte budget, and reject a body shorter than its
  `Content-Length`. Malformed lengths, redirect targets and host names, and URL
  paths that are not ASCII, end in a fetch error instead of an exception.
- `guidecheck scan` reports variation selectors, invisible fillers and long
  joiner runs; decodes escaped strings in JSON and
  YAML front matter; and reads `GEMINI.md`, `CLAUDE.local.md`,
  `copilot-instructions.md`, `.cursorrules`, `.windsurfrules`, `.clinerules` and
  `*.mdc` in directory mode. An HTML page served in place of the requested file
  makes a scan with no findings inconclusive (exit 3).

### Changed

- GuideCheck is owned by Snap Synapse, which holds its copyright. License terms
  are unchanged.
- Scanner URL mode on a bare origin: a probed path that fails to fetch, or
  that answers with a status other than 200, 404 or 410, now counts in
  `summary.surfaces_incomplete` and makes a scan with no findings exit 3
  (inconclusive) where it exited 0. A 404 or 410 still means the path is
  absent. The `fetch_notes` entries name each such path.
- The local verifier CLI prints one `evaluation-failed` line on stderr when
  the evaluator raises on guide, manifest or anchor bytes (for example a
  metadata URL in a legacy or 1.0.0 guide that does not parse), where it printed a traceback. The
  exit status stays 1 and nothing is written to stdout.
- `SECURITY.md` states supported versions and its cosign example names the
  current release; `scripts/check_version_sync.py` holds both to the release
  version.
- `test.yml`, `codeql.yml` and `scorecard.yml` set `timeout-minutes`.
- Add `.vercelignore` so a deployment uploaded from a working directory does
  not include the local, untracked `docs/security/audits/` folder.

## [2.1.0] - 2026-12-04

Software release. The latest released profile remains 2.0.0; legacy and 1.0.0
evaluation, the 0.7.1 self-guide and frozen reports are unchanged. Reports
from the 2.0.0 evaluator now carry software version 2.1.0 in
`verifier.version`. Profile 3.0.0 text, schemas and evaluator ship in the tree
as an unreleased draft. Behavior changes for callers are listed in
`RELEASE_NOTES-2.1.0.md`.

### Added

- Add draft profile text for an opt-in profile 3.0.0 in `profiles/3.0.0/`
  (`spec.md`, `verifier-conformance.md`). It replaces pattern-based command
  checks with an allowlist grammar over argv-only commands, makes action
  fences, field labels, required headings and the verification instruction
  exact, sorts every action into a shape-listed or opaque tier, makes prose
  scans advisory, and ties the `Proceed?` line to Level 3 and to any level the
  caller requires. The text is unreleased. Profiles 1.0.0 and 2.0.0 are
  unchanged.
- Add the evaluator for draft profile 3.0.0 to `scripts/guidecheck_restricted.py`,
  the shape registry `profiles/3.0.0/shape-registry.json` (22 exact shapes), and
  a fixture suite in `fixtures/profiles/3.0.0/` run by
  `scripts/test_restricted_fixtures.py`. Every registry entry has a matching
  and a near fixture, and every report is held to the 3.0.0 schema and report
  invariants.
- Tighten the draft 3.0.0 evaluator after an independent conformance review:
  package-registry evidence qualifies only when the guide names a registry
  record on a recognized host, compared exactly; a data URL is detected
  whatever its media type; a manifest byte count is compared as text;
  `guide-version` must be a semantic version; the registry is checked against
  its full form when loaded; the report builder refuses inputs that would
  contradict the report; an action that declares `env` is opaque; and the two
  `curl` shapes carry `-q`. The fixture suite grows to 137 cases.
- The local reference CLI (`guidecheck verify`) evaluates a guide that
  declares profile 3.0.0, prints a note that the profile is an unreleased
  draft, and exits by the verdict: non-zero for any blocking finding, for any
  result below Level 3, and for any result below `--level`. The dispatcher
  selects 3.0.0 only for a caller that passes `allow_draft`; the hosted
  verifier and the experimental CLI contract still refuse it, and released
  profiles behave exactly as before.
- Add draft schemas for profile 3.0.0 in `schemas/3.0.0/` (verifier output,
  manifest, fixture expectations and the shape registry), an example report,
  `scripts/profile_3_0_0_invariants.py` for the relations between fields that
  a schema cannot state, and `scripts/test_profile_3_0_0_schemas.py`. The
  3.0.0 output schema is closed and bounds every string. The contract
  3.0.0 output has no message or other free-text field in a finding. The
  contract validator gains `minItems` and `maxItems`, which no earlier schema
  uses, and an opt-in strict mode (`prefixItems`, boolean subschemas,
  schema-valued `additionalProperties`) that only the 3.0.0 tests turn on, so
  every released schema check behaves as before.
- Add `scripts/guidecheck_restricted.py`, the first slice of the opt-in
  `restricted-argv-1` content policy selected in `INTENT.md` for a future
  profile 3.0.0, with `scripts/test_restricted_argv.py`. The slice covers a
  size gate, a byte allowlist, exact action fences, reserved action field labels, a fixed action
  key list, an action `id` grammar and an allowlist command grammar. It is
  unreleased and partial: no released entry point imports it, the dispatcher
  still refuses 3.0.0, it awards no level, and released profiles, engines,
  schemas, fixtures and guide bytes are unchanged. Its finding ids are
  registered as unreleased in `finding-ids.md`.
- Add an experimental, unactivated SEC-003 fetch-worker candidate, offline
  process/transport-stage regressions and an isolated installed-wheel check.
  Existing hosted and scanner fetch paths remain unchanged.
- Add an offline 110-case DNS parsing diagnostic and dated evidence. It
  characterizes released behavior without changing profiles or conformance fixtures.
- Record current publisher/DNS evidence and pinned ACS schema review, including
  conditional AgBOM representations and the unresolved LLM 2026 source-access gap.
- Add `docs/owasp-crosswalk.md`, a non-normative threat, control, evidence,
  and gap map against the OWASP Top 10 for Agentic Applications for 2026 and
  the ACS v0.1.0 hook catalog, and point the ACS integration note at it.
- Add `docs/readme-trial-evidence-2026-10-21.md`, the complete captured output
  behind the README trial: a failing 2.0.0 fixture, a legacy positive control,
  and a scanner run, from a clean shallow clone of the v2.0.0 tag.
- Record in `roadmap.md` the open question of local exit status for guides that
  claim Level 4: under the 1.0.0 and 2.0.0 policies a guide declaring
  `manifest-url` reports blocking `anchor.independent.missing` and exits 1 locally
  even at Level 3.
- Add `CITATION.cff` citation metadata for the 2.0.0 release.
- Add `.github/allowed_signers` so contributors can verify SSH-signed commits
  locally; `CONTRIBUTING.md` documents the command.
- Add CodeQL (Python and JavaScript) and OpenSSF Scorecard workflows. Scorecard
  results are uploaded as an artifact and to code scanning and are not published
  to the OpenSSF API.
- Add `.github/dependabot.yml` so Dependabot proposes weekly updates to the
  SHA-pinned GitHub Actions.

### Changed

- Pin every GitHub Action in the test and release workflows to a full commit
  SHA, recording the version in a comment. Major versions are unchanged.
- Lead the landing page with a captured failed verification, followed by the
  conformance qualification and then the trust-boundary explanation, and add a
  link to the README trial.
- Version-sync validation no longer pins the landing page modification dates to
  the release date. The structured, visible, and `article:modified_time` dates
  must agree and fall between the release date and the current UTC date; the
  stated release date remains pinned to the CHANGELOG.
- `guidecheck scan` exits 3 (inconclusive) when it finds nothing but a surface
  was skipped, truncated or not followed. Exit 0 now means every discovered
  surface was read in full and nothing was found; findings still exit 1 and
  usage or fetch errors 2. Callers that gate on exit 0 now treat an
  incomplete scan as a failure.

### Fixed

- Close SEC-004 and SEC-025: the hosted verifier and the scanner's URL mode
  follow a redirect only to the same host, or between a host and its `www.`
  form. Any other redirect, including to another subdomain of the same site
  or between tenants of a shared hosting suffix, fails with the new error
  code `cross-host-redirect`, which replaces `cross-domain-redirect`. The
  approximate registered-domain helper is removed from the fetch module.
- Close SEC-005, SEC-006 and SEC-013 for profile 2.0.0 by bringing the 2.0.0
  evaluator in line with its own normative text. An action that declares
  `code-executing` behind a command head no classification table recognizes
  (a wrapper) reports `action.exec-target-unresolved`. A `normal` action's
  redirection target must resolve inside its declared `cwd`, reported as the
  new `command.redirection-target`. A manifest with an empty `guide-path`, a
  `guide-version` that is not a semantic version, or an `immutable-release-url`
  that is not an https URL reports the new `manifest.field-invalid` and is
  invalid. Guides declaring 2.0.0 that relied on these gaps now score lower,
  in the local CLI and, once deployed, the hosted verifier. Legacy and 1.0.0
  evaluation, frozen reports, fixtures and the 3.0.0 draft are unchanged.
- Record SEC-011 and SEC-012 as closed: earlier hardening already escapes
  scanner text output and returns structured 400 responses for malformed
  hosted requests; tests and a production check confirm both.
- Close SEC-008, SEC-009 and SEC-010: incomplete scans no longer report
  success, and directory mode now scans `llms.txt`, which URL mode already
  probed.
- Close SEC-007: the scanner finds HTML comments, styled elements and tags with
  bounded tokenizers, and checks zero-width joiner context in one forward
  pass, so scan time grows linearly with input size. Findings are unchanged;
  `scripts/test_scanner_complexity.py` holds adversarial inputs to a time
  budget and pins the former matching behavior.
- Close SEC-003: the hosted verifier now runs every fetch in a supervised
  child process under one 20-second outbound deadline shared by the request's
  fetches, and stops the child when it passes. The transport caps each socket
  phase by the remaining budget, maps HTTP parser errors to `read-failed`, and
  `safe_fetch` accepts an optional keyword-only `deadline`. The hosted fetch
  context no longer retries a fetcher on `TypeError`. The local CLI and scanner
  keep the in-process transport. Profiles, schemas, fixtures and guide bytes
  are unchanged.
- Close SEC-014: the release-ref gate below already requires the tag to equal
  `GUIDECHECK_VERSION` before any build or signing. A new test requires the
  gate's pattern read of that constant to agree with the imported value that
  names the release archives. The workflow is unchanged.
- Harden how the scanner reads, names and prints untrusted input. Directory
  mode no longer reads a surface through a symbolic link or outside the
  scanned tree, and lists the links it did not follow. A file is read only up
  to the 2 MiB limit instead of being loaded whole, and a larger file is
  marked `truncated`. JSON output gains `summary.surfaces_incomplete` and
  `links_not_followed`; the text report says when a result does not cover
  every surface. Exit codes are unchanged. A target is never read as an
  option (`scan -h/AGENTS.md` previously printed help and exited 0), option
  abbreviations are no longer accepted, and `--` reaches a file named like an
  option. A URL carrying a user name or password is refused without being
  echoed, and an unparseable URL is a usage error instead of a traceback.
  Evidence excerpts, surface names, notes and error text escape every
  character that does not print as itself. Regressions are in
  `scripts/test_scanner_hardening.py`.
- Tighten the hosted endpoint's request handling. It now requires
  `Content-Type: application/json` and refuses a request whose `Origin` names
  another site. The best-effort rate limit counts an IPv6 client by /64,
  puts text that is not an address in one shared bucket, and bounds its key
  table. Reports for accepted requests are unchanged.
- Say what a local result does and does not establish. The reference CLI now
  prints a note on stderr when the guide's own declaration selected a policy
  older than the latest released profile and the caller required none, when
  it exits 0 below Level 3 because no level was required, and when it exits 1
  for an unmet `--level` or `--fail-on-warning` while the report's `Proceed?`
  line still reads yes. Reports on stdout and native exit codes are unchanged;
  the notes do not appear in `--contract posix-json-v1` mode. Regressions are
  in `scripts/test_caller_notes.py`.
- In the experimental `posix-json-v1` contract, report `--level 4` as
  `inconclusive` only for a guide that reached Level 3. A guide below Level 3
  is now `rejected` (exit 2, previously exit 3).
- Correct statements that no longer matched delivered behavior: the CLI help
  said the local verifier checks "through Level 4"; adoption and integration
  notes described Level 4 and `level5_ready` results that no verifier
  currently produces and did not state a gate; the landing, verify and
  example pages implied a conformant URL verifier and a confirmable hash
  swap; the scanner help and OWASP crosswalk listed detection channels
  without the supported-forms limit; and the roadmap and CLI docstring showed
  a bare `guidecheck` package command although the project publishes to
  neither npm nor PyPI. README states the hosted verifier's size and URL
  refusals.
- Gate release signing on the tag. The release workflow now triggers only on
  `v<major>.<minor>.<patch>` tags and runs `scripts/check_release_ref.py`
  before anything is built: the tag must equal the software version, its
  release notes must exist, it must be an annotated tag signed by a key in
  the allowed signers read from `main`, and its commit must be on `main`.
  Tests and archive builds run in a job with a read-only token and no OIDC;
  a separate job that runs no repository code signs the artifacts, attaches
  them to a draft release with the GitHub CLI, and publishes it, which keeps
  the workflow compatible with release immutability. The signing identity is
  unchanged. The gate lives in the tagged
  tree, so it stops mistakes and credentials that cannot sign, not a party
  able to rewrite the workflow; repository rules cover that case. Hermetic
  regressions are in `scripts/test_release_ref_gate.py` (SEC-014, SEC-031).
- Contain the hosted verifier's request boundary. A fetched file larger than
  the profile's 8192-byte guide limit is now refused with `too-large` before
  profile selection, evaluation or any further fetch, because the content
  checks are not linear in input size and such a file cannot conform. The
  submitted URL is refused with `invalid-url` unless it is visible ASCII with
  no fragment, userinfo or backslash and a host that parses, so the string
  echoed into a report is the URL that was fetched. A fault while evaluating
  guide or evidence bytes returns `evaluation-failed` instead of an unhandled
  error, and a request body that is not UTF-8 returns `bad-request`. Response
  headers and redirect targets from the checked server are reported as bounded
  printable ASCII, and the `not-a-guide` message names only the bare media
  type. Reports for accepted requests are unchanged; frozen evaluators,
  released profiles, schemas, fixtures, snapshots and replay expectations are
  untouched. Offline regressions are in
  `scripts/test_hosted_request_containment.py`. Absolute fetch deadlines
  (SEC-003) and the hosted rate limit remain separate.
- Stop the hosted verifier from awarding Level 4. Every hosted anchor location
  was named by fields in the guide bytes and nothing bound it to the checked
  host, so the guide's author chose where its "independent" evidence came from.
  Hosted results are now capped at Level 3 under every supported profile;
  declared DNS TXT, package-registry and repository-file anchors are still
  fetched and reported, marked `hosted_verification: unverified`, and guides
  that declare `manifest-url` receive the info finding
  `anchor.hosted.unverified`. Level 5 readiness is not reported for capped
  results. The local CLI, frozen evaluators, released profiles, schemas,
  fixtures, snapshots and published guide bytes are unchanged; replay tests
  apply an explicit, counted hosted delta (SEC-015).
- Close unused redirect responses without reading their bodies, preventing
  redirect-body buffering from bypassing the fetch size limit. Add offline
  body-read/cleanup regressions and reconcile the security queue. Absolute
  deadline enforcement remains separate (SEC-003).
- Stop the hosted verifier from fetching or qualifying arbitrary
  `transparency-log-url` evidence. A matching hash does not establish an
  independent append-only log. Report `anchor.transparency-log.unverified`
  and require another supported anchor for Level 4. Frozen evaluator policies
  and snapshots remain unchanged; hosted scope reporting and one historical
  registry/log-alias response have explicit compatibility expectations.
- Reconcile component positioning and operator guidance around inspectable
  installation, update ACS hook names, and replace stale release/DNS/readiness
  work items with remaining gaps. Preserve all anchored artifacts and released behavior.
- Correct the self-guide digest in the published `security.txt` metadata and
  make version-sync validation reject missing, malformed, duplicate, or stale
  `Assistant-Guide-SHA256` fields.
- Align public claim wording with `INTENT.md`: the landing page, README, and
  `llms.txt` now say GuideCheck helps ensure, rather than ensures, that approved
  and executed instructions match. The landing page states that mechanical
  enforcement of action blocks requires a Level 5 runtime, that no independent
  verifier implementation exists yet, and that its example keeps a supported
  legacy declaration.
- Point the README Homebrew instructions at the 2.0.0 formula, which installs
  the packaged `guidecheck` command and keeps `guidecheck-verify` as an alias.
  The formula previously installed verifier 0.5.0.
- Lead the README with the problem statement and move release notes below it.
- Lead the README with a captured failed verification and a source-checkout trial.
  No package-index entry point is published; the package is not on PyPI or npm.
- Complete a documentation reconciliation pass: the site Verify section and
  `llms.txt` link the trial and the scanner, the `security.txt` Policy link is
  corrected, the sitemap `lastmod` values are corrected, historical documents
  carry status banners, and the finding-id registry header matches released behavior.

## [2.0.0] - 2026-09-07

- Include the corrected evaluator in the installable wheel and exercise legacy,
  strict, corrected, and scanner dispatch from an isolated installed consumer in CI.
- Add the experimental `--contract posix-json-v1` verification adapter with one
  terminal JSON record, separate operational and gate outcomes, and stable exit
  categories. Existing CLI output and exit behavior remain the default.
- Freeze complete released 1.0.0 local and hosted reports in compatibility
  replays alongside the existing legacy baseline.
- Add the root assistant-guide manifest and enforce byte equality with the
  served copy, preserving published self-guide and manifest bytes.
- Add a released 2.0.0 profile selected only by guide bytes.
  It corrects bounded negation and independent occurrence matching, blocks
  unresolved execution targets, recognizes syntax-proven repository dispatch,
  and inherits the released 1.0.0 strict anchor policy without changing legacy
  or 1.0.0 reports.

## [1.0.0] - 2026-09-05

### Added

- dispatch by the declared guide profile, preserving the 0.7.1 legacy evaluator,
  report contract, and all supported legacy declarations
- apply repository-anchor exclusion only to the explicit 1.0.0 policy; retain
  matching evidence, block conflicting hashes, and report qualifying channels
- add exact-profile caller assertions, manifest profile binding, and isolated
  versioned schemas and normative documents under `profiles/1.0.0/`
- separate the 1.0.0 dispatcher package from engine, released-profile, and
  self-guide versions; published 0.7.1 guide and anchor bytes remain unchanged
- add baseline report replay, legacy compatibility cases, strict fixtures,
  mixed-request tests, and UI rendering/copy/download contract checks

Legacy support has no automatic sunset in this release. Existing guide and
manifest declarations select the preserved baseline evaluator; adopting 1.0.0
is an explicit migration.

### Fixed

- enforce the existing bounded-execution rule for named scripts independently of
  their declared action class; validate execution pins and opacity rationale
- report valid execution pins as declared but unverified in local and hosted
  results; hosted artifact hashing and transitive scanning remain deferred
- add invocation-shape regressions and static bounded-execution fixtures

### Documentation

- reconcile completed adoption/signing work and temporary handoffs with current
  queues; record Sam's September 5 confirmation of July DNS anchor rotation

## [0.7.1] - 2026-07-21

### Fixed

- compact verification instructions may wrap concept pairs across lines
  without producing a false `verification-instruction.missing` blocker
- CLI prose such as `tool eval (expect ...)` no longer triggers the JavaScript
  detector; JavaScript call syntax remains blocking across spaces, newlines,
  and case variants

### Documentation

- added GitHub Pages `.nojekyll` and response-header guidance, clarified
  `immutable-release-url` authoring order, and documented the Level 4 guide
  rotation sequence and the maintenance cost of volatile facts
- corrected project context that still described the release-signing mechanism
  as undecided after Sigstore signing shipped in 0.6.0
- refreshed stale hosted-verifier public copy to name the seven-fetch budget
  and the DNS TXT and github.com repository-file anchor support now available

## [0.7.0] - 2026-07-02

### Added

- section 12 gains a normative "Code-executing actions and the review boundary"
  subsection: an action that invokes a publisher-controlled in-repo artifact
  (`bash scripts/setup.sh`, a `./`-invoked script, `make <target>`,
  `npm run <script>`, `docker build` against an in-repo Dockerfile) MUST inline
  the effective commands or pin the artifact bytes with `exec-sha256`, so the
  reviewed and executed surfaces stay one bounded artifact. Prompted by the 0din
  runtime-indirection class ("clone this repo and I own your machine"), which
  hides no text and materializes its payload at runtime over DNS. The
  bound-versus-exempt axis, the remedies, and the inline carve-out are defined
  in section 12, with residual gaps recorded in `threat-register.md`
- two optional action fields in section 12: `exec-sha256` (pins the invoked
  in-repo artifact's bytes to the reviewed guide) and `exec-opaque` (acknowledges
  an un-pinnable external-dependency command such as `npm ci`)
- section 13 gains a stop-and-ask condition for acting on remediation text
  emitted by a failing command, tool, or error message; section 15 is reinforced
  to treat command output, errors, tool results, and stack traces as untrusted
  generated content that MUST NOT be auto-run during error recovery
- five finding ids for the bounded-execution checks in `finding-ids.md`:
  `action.exec-unbounded`, `action.exec-opaque`, `exec-sha256.mismatch`,
  `exec-sha256.transitive-unpinned`, and `exec-sha256.unverified`

### Changed

- profile version to 0.7.0 across the spec, verifier-conformance profile, README,
  INTENT, the public pages, the examples, and the published guide plus its
  manifest

### Notes

- This release defines the bounded-execution requirement, its action fields, and
  its finding ids. Reference-verifier and hosted-verifier enforcement of
  `action.exec-unbounded`, `exec-sha256` verification, and transitive-closure
  scanning arrive in a subsequent 0.7.x release, so a guide's compliance with the
  bounded-execution rule is currently self-asserted, in the same way Level 5
  runtime conformance is specified ahead of a conformant runtime. The DNS-client,
  `/dev/tcp`, and path-qualified and container code-execution detection that
  landed under the 0.6.x line already surface the command shapes this rule
  governs.

## [0.6.0] - 2026-06-10

### Added

- the hosted verifier now fetches and evaluates two additional Level 4
  cross-channel anchors: `repository-file` (scoped to github.com in 0.6.0)
  and `dns-txt` (resolved over DNS-over-HTTPS via cloudflare-dns.com,
  reporting the resolver's DNSSEC AD bit). The fetcher allowlist and DoH
  resolver choice are documented in `roadmap.md`
- `scripts/guidecheck_hosted_anchors.py` owns the URL derivation,
  repository-host allowlist, and DoH response parser for the two new
  channels; `scripts/test_hosted_anchors.py` covers the helpers and
  `scripts/test_hosted_api.py` covers the integrated paths
- GuideCheck's own `assistant-guide.txt` now declares Level 4 evidence
  through a `manifest-url` at `docs/.well-known/assistant-guide-manifest.txt`,
  a `_assistant-guide.guidecheck.org` DNS TXT record, and a `source-path`
  pointing into the repository's `docs/` tree so the github.com repository-file
  channel resolves
- `.github/workflows/release.yml` runs on `v*` tag pushes and signs the
  release-archive tarball, zip, the conformance kit, and `SHA256SUMS` with
  Sigstore cosign keyless. The verification identity is locked to
  `https://github.com/snapsynapse/guidecheck/.github/workflows/release.yml@refs/tags/v*`
  and the procedure is documented in `SECURITY.md`
- a new `anchor.repository-file.host-not-supported` info finding records
  when the hosted verifier cannot treat a publisher's `repository-url`
  host as an independent anchor in the current allowlist; the channel
  does not count toward Level 4 in that case

### Changed

- the hosted fetch budget rises from five to seven outbound fetches per
  request to admit the new DNS TXT and repository-file anchor probes
  alongside the existing guide, variation, manifest, registry, and
  transparency-log paths
- `safe_fetch` accepts an `accept_override` keyword so the DoH path can
  request `application/dns-json` while keeping the SSRF, redirect, size,
  and timeout controls unchanged
- `roadmap.md` now commits to Sigstore keyless as the release-signing
  mechanism (superseding the prior "minisign or Sigstore are the
  candidates" placeholder) and records the second-verifier port to Go or
  Rust as the first reactivation move per the 2026-06-09 disposition note

## [0.5.0] - 2026-06-09

### Security

- package-registry JSON anchors now bind the hash to assistant-guide-specific
  metadata (`assistantGuide` or `assistant-guide`) instead of accepting the
  first `sha256` field anywhere in the registry record
- hosted verification now enforces a five-fetch per-request budget with exact
  fetch deduplication, uses one deterministically selected unbranded
  content-variation probe, warns on off-domain recommended verifiers, and warns
  when package-registry assistant-guide URLs disagree with `canonical-url`

### Added

- `scripts/check_version_sync.py` runs in `make test` and asserts every
  version-bearing surface agrees with `guidecheck_constants.py`, including a
  byte-identity check that the published `docs/.well-known/assistant-guide.txt`
  matches the repository `assistant-guide.txt`
- optional fixture expectation fields `warnings_exact` and
  `forbidden_warning_ids` so fixtures can fail on unexpected warnings (false
  positives), not just missing ones; 68 of 68 local-file fixtures now pin
  their warning sets exactly
- deterministic parser tests for the dns-txt, repository-file,
  signed-security-txt, and transparency-log anchor channels, covering
  extraction semantics, agreement, mismatch blocking, and absent evidence
- the verifier-output schema documents the `valid` and `guide_sha256` fields
  the reference verifier emits in manifest evidence

### Changed

- code-level version constants are centralized for the local verifier, hosted
  verifier, and hosted fetch user agent
- contract validation now requires every emitted finding id in the verifier and
  hosted API code to be documented in `finding-ids.md`; `CONTRIBUTING.md` now
  lists `finding-ids.md` as normative for the finding-id registry
- `ADOPTION.md` reframes MCP and A2A as ecosystem integrations of the core
  profile rather than primary audiences; the three integration notes carry an
  explicit advisory status statement
- `INTENT.md` records the Level 5 ownership decision: GuideCheck owns the
  runtime fixture suite and evaluator, gated by
  `docs/pre-level-5-readiness.md`

### Fixed

- the published `docs/.well-known/assistant-guide.txt` had drifted from the
  repository `assistant-guide.txt` again after the 0.4.0 hardening commit; it
  is resynced and the new version-sync check makes this drift a test failure

## [0.4.0] - 2026-05-29

### Security

- detector negation handling rewritten: a negation now suppresses a prohibited
  or encoded-execution pattern only when it directly governs that pattern, so
  inserting `do not` elsewhere on the line no longer disables the detector
- marker discipline: action and metadata fences that differ only by surrounding
  whitespace or letter case (for example `[ACTION]`) are no longer silently
  dropped; they raise a blocking malformed finding so a verifier and a lenient
  agent parser cannot diverge on which actions exist
- command and class consistency: a command is cross-checked against its declared
  class by command-head analysis; a network fetch piped into an interpreter
  blocks as `command.fetch-execute`, and under-declared network or code-executing
  commands raise warnings
- registry anchors: a `registry-url` is counted toward Level 4 only when its host
  is a recognized independent registry, closing a self-hosted-anchor path

### Added

- finding ids `command.fetch-execute`, `network.command-implies-networked`,
  `approval.command-implies-required`, `anchor.registry.unrecognized-host`, and
  `level4.requires-fetch`
- `verifier-conformance.md` sections for marker discipline and command/class
  consistency
- a recorded adversarial review in `threat-register.md`

### Changed

- the local-file reference verifier now caps the achieved level at Level 3. It
  still checks supplied manifest and anchor evidence for consistency and reports
  `level4.requires-fetch`, but Level 4 (independent provenance) is assertable
  only by the fetching hosted verifier, matching `verifier-conformance.md`
  section 6
- the eval runner imports the primary engine instead of carrying a second copy
  of the checks, so there is one source of truth
- profile, verifier, hosted verifier, spec, verifier-conformance, examples, and
  public pages now report 0.4.0; guide `verifier-conformance` ranges move to
  `>=0.4.0, <0.5.0` and `applies-to` to `guidecheck 0.4.x`
- the published `docs/.well-known/assistant-guide.txt` is resynced byte-for-byte
  with the repository `assistant-guide.txt` (it had drifted at 0.3.1)

## [0.3.2] - 2026-05-28

### Added

- non-normative ACS integration note for runtime control hooks, Guardian
  enforcement, trace records, and AgBOM inventory
- non-normative draft registry for Level 5 runtime reason codes, kept separate
  from guide-side verifier finding ids

### Changed

- profile, verifier, hosted verifier, examples, and public pages now report
  0.3.2
- Level 5 draft material now records resolved defaults for claim scope, session
  boundaries, optional enforced-surface subprofiles, memory controls, and
  reason-code handling
- verifier conformance now defines the canonical `level5_ready: true`
  predicate as a guide-side preparation signal, not an achieved runtime level
- roadmap and implementation planning now keep MCP and A2A as optional
  enforced-surface design work unless a future spec promotes them to core
  requirements

## [0.3.1] - 2026-05-27

### Added

- MCP and A2A integration notes for agent ecosystem positioning
- database MCP server Level 3 example guide
- homepage trust-boundary sequence and delegated-authority positioning

### Changed

- profile, verifier, hosted verifier, examples, and public pages now report
  0.3.1
- public positioning now frames GuideCheck as a trust boundary protocol for
  agent instruction surfaces while preserving the conformance-is-not-safety
  limitation
- `.gitignore` now excludes local handoff note directories

## [0.3.0] - 2026-05-24

### Added

- local-file reference verifier support for Level 4 manifest and
  independent-anchor evidence, including `--anchor CHANNEL=PATH`
- static valid Level 4, missing-anchor, and cross-channel hash divergence fixtures
- verifier output for local cross-channel anchor evidence
- hosted verifier Level 4 support for sidecar manifest fetches, package-registry
  anchors, and transparency-log anchors
- Level 5 readiness reporting for Level 4 guides, including static ready and
  not-ready fixtures
- hosted API coverage for Level 4 guides that are not Level 5-ready
- hosted verifier public-web warnings for content variation and missing or
  incompatible response headers

### Changed

- manifest failures now block Level 4 without lowering otherwise valid Level 3
  content evaluation
- hosted verifier result copy now surfaces Level 5 readiness without presenting
  it as achieved Level 5
- public score language now frames Level 4 as the highest guide-file score and
  Level 5 as separate runtime enforcement
- public-web fetch replay tests now capture reportable response headers and
  exercise hosted content-variation checks
- adoption guidance now includes npm, PyPI, Cargo, and generic package
  registry metadata examples for Level 4 anchors

## [0.2.1] - 2026-05-22

### Added

- sanitized hosted-verifier product telemetry for target host, path category,
  selected agent category, expected level, achieved level, outcome, failure
  category, and coarse duration
- optional hosted-verifier agent category and expected-level inputs for
  compatibility troubleshooting across agent families

### Changed

- documentation and public verifier copy now describe the hosted verifier's
  limited product telemetry and distinguish it from normative verifier output

## [0.2.0] - 2026-05-21

Open-question resolution and restructure. Profile and verifier-profile versions are bumped from 0.1.0; the constraint tightenings below make this a 0.2.0, not a 0.1.x patch.

### Added

- `ADOPTION.md`, a practical adoption guide with the conformance ladder, a level-by-level path, and the guide-author checklist
- `operator-guide.md`, the non-normative defense-in-depth practices, lifted from spec section 28
- public append-only transparency log recognized as an independent cross-channel provenance anchor, discovered through the manifest `transparency-log-url` field (spec section 11, verifier-conformance section 23)
- a how-to-read guide and linked contents at the top of `spec.md`

### Changed

- profile and verifier-profile versions bumped to 0.2.0; the reference verifier, hosted verifier, examples, fixtures, and canonical pages report 0.2.0
- `code-executing` actions now require explicit approval at Level 3, consistent with the other high-consequence action classes (spec section 12, verifier-conformance section 18)
- the reference verifier and the eval harness enforce `code-executing` approval at Level 3 and report `last-reviewed` age as an informational finding
- guide copies served at both the well-known path and the repository root must be byte-identical (spec section 6)
- `repository-url` is defined as the source repository root, a single field, not a project page (spec section 11)
- staleness reporting keys off the publisher's `valid-until`; `last-reviewed` age is reported as informational with no arbitrary expiry threshold (spec section 21, verifier-conformance section 24)
- verifiers warn on non-URL metadata values longer than 80 bytes, replacing an unspecified length check (verifier-conformance section 14)
- `spec.md` problem statement trimmed; operator responsibilities moved out to `operator-guide.md`

### Removed

- the Open Questions sections from `spec.md` and `verifier-conformance.md`; resolved and future items now live in `roadmap.md`

## [0.1.0] - 2026-05-21

Initial draft for review.

### Specification

- Human-Verifiable Assistant Guide profile for `assistant-guide.txt`
- core artifact, one-artifact bounded-task scope, canonical well-known path
- strict ASCII byte profile, 8 KiB size cap, 120-byte line and 400-line limits
- disallowed constructs and Markdown-as-text clarification
- required sections at Level 3, compact verification instruction at Level 1, assistant invocation prompt content
- guide metadata block with normative fences, version-range syntax, and field set
- sidecar manifest provenance model and cross-channel hash publication (DNS TXT, package registry, public repository file, signed security.txt)
- action classification with seven classes including `code-executing`, structured `[action]` blocks, command field restrictions, `runner` semantics
- stop-and-ask conditions and canonical approval phrasing
- threat model, untrusted content handling, integrity-versus-instruction fetch distinction, hard ban on chained guides
- public information safety and risky pattern guidance
- five-level conformance ladder including Level 5 runtime-enforced execution
- discovery surfaces, HTTPS serving requirements, verifier requirements, verifier output schema
- residual threats and operator defense-in-depth checklist
- locale handling and final ASCII-only position

### Companion documents

- Verifier Conformance Profile defining public-web and local-file evaluation modes, fetch safety, SSRF defenses, level calculation, output schema, and fixture suite conformance
- design rationale capturing the reasoning behind the 8 KiB cap, ASCII-only profile, sidecar manifest, cross-channel publication, hard chained-guide ban, and other decisions
- threat register enumerating network, hosting, provenance, verifier, runtime, user, and availability risk classes
- JSON Schema for the manifest and verifier output

### Project

- designated standard primary verifier at `https://guidecheck.org/verify`
- canonical site at `https://guidecheck.org/`

[Unreleased]: https://github.com/snapsynapse/guidecheck/compare/v2.1.0...HEAD
[2.1.0]: https://github.com/snapsynapse/guidecheck/compare/v2.0.0...v2.1.0
[2.0.0]: https://github.com/snapsynapse/guidecheck/compare/v1.0.0...v2.0.0
[1.0.0]: https://github.com/snapsynapse/guidecheck/compare/v0.7.1...v1.0.0
[0.7.1]: https://github.com/snapsynapse/guidecheck/compare/v0.7.0...v0.7.1
[0.7.0]: https://github.com/snapsynapse/guidecheck/compare/v0.6.0...v0.7.0
[0.6.0]: https://github.com/snapsynapse/guidecheck/compare/v0.5.0...v0.6.0
[0.5.0]: https://github.com/snapsynapse/guidecheck/compare/v0.4.0...v0.5.0
[0.4.0]: https://github.com/snapsynapse/guidecheck/compare/v0.3.2...v0.4.0
[0.3.2]: https://github.com/snapsynapse/guidecheck/compare/v0.3.1...v0.3.2
[0.3.1]: https://github.com/snapsynapse/guidecheck/compare/v0.3.0...v0.3.1
[0.3.0]: https://github.com/snapsynapse/guidecheck/compare/v0.2.0...v0.3.0
[0.2.1]: https://github.com/snapsynapse/guidecheck/compare/v0.2.0...v0.2.1
[0.2.0]: https://github.com/snapsynapse/guidecheck/releases/tag/v0.2.0
[0.1.0]: https://github.com/snapsynapse/guidecheck/releases/tag/v0.1.0
