# CLAUDE.md

Agent guidance for working in this repository.

## Purpose

GuideCheck is a trust-boundary standards project: the Human-Verifiable
Assistant Guide profile for `assistant-guide.txt`. It defines a constrained,
plain-text, ASCII-only instruction surface that a human can fully review
before an AI assistant acts on it, closing the gap between "instructions a
human approved" and "instructions an agent actually executes." It also ships
a reference verifier and (since 0.7.x) an instruction-surface scanner that
checks existing files (AGENTS.md, CLAUDE.md, README, SKILL, llms.txt,
assistant-guide.txt) for characters a reader does not see (invisible Unicode,
control characters, ANSI escapes). Since 3.0.0 it checks characters only.

Canonical site: https://guidecheck.org/ · Verifier: https://guidecheck.org/verify

## Tech stack

- Python 3.10+ (reference verifier, scanner, CLI, eval/test harness) — no
  external runtime dependencies beyond the standard library for the core
  tools; packaging uses `setuptools` via `pyproject.toml`.
- Plain-text/Markdown for the normative spec and companion docs.
- JSON Schema (`schemas/`) for the manifest, verifier output, and fixture
  contracts.
- Static HTML/CSS for the public site under `docs/` (served, not built by a
  framework).
- GitHub Actions for CI/CD; Sigstore/cosign for release artifact signing.

## Directory layout

- `spec.md` — normative Human-Verifiable Assistant Guide profile.
- `verifier-conformance.md` — normative profile for tools that verify guides.
- `design-rationale.md`, `operator-guide.md`, `threat-register.md` — explanatory/
  non-normative companions that must stay consistent with the normative docs.
- `ADOPTION.md` — practical on-ramp: conformance ladder, level-by-level path,
  guide-author checklist.
- `INTENT.md` — standards-level strategy, invariants, recalibration gates.
- `roadmap.md` — future actions and undecided questions (not normative).
- `finding-ids.md` — registry for fixture-required and emitted verifier
  finding ids (normative per `CONTRIBUTING.md`).
- `CHANGELOG.md` — profile and companion-document change history (Keep a
  Changelog format, SemVer).
- `docs/` — public site (`index.html`, `.well-known/` surface, integration
  notes: `acs-integration.md`, `mcp-integration.md`, `a2a-integration.md`;
  Level 5 planning notes: `level-5-runtime-conformance.md`,
  `level-5-implementation-plan.md`, `pre-level-5-readiness.md`).
- `scripts/` — Python tools:
  - `guidecheck_profiles.py` selects an explicitly supported policy from guide
    bytes; caller profile assertions never reinterpret those bytes.
  - `guidecheck_legacy.py` and `guidecheck_legacy_constants.py` preserve the
    3ceb30a evaluator and 0.7.1 report contract; frozen artifact digests and full
    report replays guard compatibility.
  - `guidecheck_strict.py` implements the opt-in 1.0.0 provenance policy.
  - `guidecheck_corrected.py` implements the opt-in 2.0.0 corrected-content policy.
  - `guidecheck_restricted.py` is the evaluator for the unreleased
    `restricted-argv-1` policy (draft profile 3.0.0): size gate, exact fences,
    command grammar, shape registry tiers, pins, field grammars, metadata,
    headings, levels, and a report in the 3.0.0 schema. The dispatcher selects
    3.0.0 only for a caller that passes `allow_draft`; the local CLI
    (`guidecheck_verify.py`) is the only one, and passes it only when the user
    names 3.0.0 with `--require-profile-version`. The hosted verifier, the CLI
    contract and every other caller still refuse it; `test_restricted_cli.py`
    asserts that. The registry travels in `guidecheck_restricted_registry.py`,
    held byte-equal to `profiles/3.0.0/shape-registry.json`. It reuses only the anchor text parsers of the legacy engine.
    `test_restricted_fixtures.py` runs it over `fixtures/profiles/3.0.0/`.
  - `guidecheck_gate.py` is the default gate: the local CLI, the CLI contract
    and `api/verify.py` apply it to a finished report. It adds
    `gate.profile-superseded` and `gate.level-not-met`; evaluators never do.
    Frozen replays compare the report before the gate.
  - `guidecheck_verify.py` — local-file reference verifier CLI (Levels 1-3,
    plus internal-consistency checks on Level 4 sidecar manifests/anchors).
  - `guidecheck_scan.py` / `guidecheck_cli.py` — instruction-surface scanner
    (`guidecheck scan <url-or-file-or-dir>`), added in 0.7.x.
    `test_scanner_channels.py` covers detection, `test_scanner_hardening.py`
    how untrusted input is read and printed.
  - `guidecheck_fetch.py`, `guidecheck_hosted_anchors.py` — fetch/anchor
    support for hosted verifier checks.
  - `guidecheck_constants.py` — single source of truth for the version
    string; checked by `check_version_sync.py`.
  - `eval_guidecheck.py` — regression harness over fixtures + generated edge
    cases (not the normative verifier).
  - `eval_profile_2_0_0.py` holds a triggering case and a near miss for every
    finding id the 2.0.0 evaluator can emit, and fails on an id without a pair.
    `check_accepted_guides.py` holds honest guides and commands to the exact
    results in `evals/accepted-2.0.0.json`; edit that list only on purpose.
    `test_fuzz_robustness.py` runs seeded hostile input for crashes and stalls.
  - `check_reference_verifier.py`, `validate_contracts.py`,
    `check_guide_artifacts.py`, `check_version_sync.py`, and the
    `test_*.py` files — CI-run checks invoked via `make test`.
- `profiles/` — versioned normative profile documents (`1.0.0/`, `2.0.0/`),
  each with `spec.md`, `verifier-conformance.md`, and `example-report.json`.
  `3.0.0/` holds draft, unreleased text for the `restricted-argv-1` profile:
  `spec.md`, `verifier-conformance.md` and a hand-written `example-report.json`,
  with draft schemas in `schemas/3.0.0/` (output, manifest, fixture
  expectations, shape registry). The schemas are closed and bound every
  string. `scripts/profile_3_0_0_invariants.py` holds the rules a schema
  cannot state (verdict, derived compact report, refusal shape, registry
  overlap, manifest text form); `scripts/test_profile_3_0_0_schemas.py`
  covers both and pins the inventory of schema bounds.
  `shape-registry.json` there lists the exact invocation shapes; every entry
  has a matching and a near fixture under `fixtures/profiles/3.0.0/`.
- `decisions/` — AI decision records (currently AIDR-0001, same-control-plane
  repository anchors).
- `api/` — `verify.py`, the hosted verifier function behind
  `https://guidecheck.org/verify`.
- `handoffs/`: temporary session queues, ignored by git; empty once processed.
- `research/` and `docs/security/audits/`: local, ignored by git, never
  published from here. `docs/` is the public site root, so a draft goes public
  only by placing a reviewed copy there on Sam's instruction.
- `fixtures/` — verifier conformance test corpus (static, pinned).
- `schemas/` — JSON Schema for manifest / verifier output / fixture contracts.
- `examples/` — sample conforming guides and a sample manifest.
- `evals/` — local eval documentation.
- `assistant-guide.txt` — this repo's own guide (dogfooding); a canonical
  copy is published at `docs/.well-known/assistant-guide.txt` and must stay
  byte-identical to the repo root copy.
- `archive/` — historical/genesis documents; not edited.
- `.github/workflows/` — `test.yml` (CI on push/PR to `main`), `release.yml`
  (tag-triggered release build + Sigstore signing).

## Conventions

- Normative documents (`spec.md`, `verifier-conformance.md`) drive behavior;
  explanatory docs (`design-rationale.md`, `threat-register.md`) must be kept
  consistent with them, not the other way around.
- Software, engine, released-profile, and self-guide versions are separate in
  `scripts/guidecheck_constants.py`. The legacy engine has frozen constants.
  `scripts/check_version_sync.py` checks the 3.0.0 release surfaces (and
  profile 2.0.0 surfaces against `LATEST_RELEASED_PROFILE_VERSION`) while
  legacy surfaces remain 0.7.1. The self-guide declares 2.0.0 and has its own
  version; release work must not rewrite it, because its hash is also published
  in DNS, which Sam updates by hand. `scripts/test_self_guide.py` holds it to the
  default gate.
- `finding-ids.md` is the normative registry for finding ids; new finding ids
  used by fixtures or emitted by verifiers/scanner must be registered there
  (see `CONTRIBUTING.md`).
- Root and `.well-known` copies of `assistant-guide.txt` must be byte-
  identical (`spec.md` section 6); `check_version_sync.py` checks this.
- Fixtures pin exact expected findings/warnings (`warnings_exact`,
  `forbidden_warning_ids`) so false positives fail tests, not just true
  negatives.
- Commits in this repo follow Conventional-ish free-text summaries with a
  detailed body explaining rationale; recent commits include a
  `Co-Authored-By: Claude <model> <noreply@anthropic.com>` trailer (the model
  name varies) when an agent contributed.
- Roadmap/INTENT items are explicitly non-binding until resolved and moved
  into `spec.md`/`verifier-conformance.md`; don't treat roadmap language as
  normative.

## Build / test (from docs — do not execute without explicit instruction)

```text
make eval              # regression suite: fixtures + generated edge cases
make verify-fixtures   # static fixture check for the reference verifier
make validate-contracts
make test              # full local verification suite (everything above plus
                        # contract schema validation, parser edge cases,
                        # guide-artifact checks, version sync, fetch-safety,
                        # hosted-anchor/API tests, fetch-replay, CLI contract,
                        # scanner tests)
make release-archive   # source archive for a GitHub release
make conformance-kit   # standalone fixtures+schemas archive for independent
                        # verifier implementations
```

Reference verifier direct invocation:
```text
python3 scripts/guidecheck_verify.py assistant-guide.txt --pretty
```

CI (`.github/workflows/test.yml`) runs on every push to `main` and on pull
requests, on Python 3.10 and 3.12: `make test test-verify-ui`,
`python3 scripts/build_public_contracts.py`, and
`python3 scripts/test_package_consumer.py` (installed wheel verified outside
the checkout). `release.yml` runs on `v<major>.<minor>.<patch>` tags in two
jobs. The read-only `build` job runs `scripts/check_release_ref.py` (tag equals
the software version, release notes exist, signed annotated tag, commit on
`main`), then `make test test-verify-ui` and `build_public_contracts.py`, and
builds the release + conformance-kit artifacts. The `publish` job runs in the
`release` environment, holds the write and OIDC permissions, runs no repository code, and Sigstore-signs and
uploads those artifacts. `codeql.yml` (Python and JavaScript) and
`scorecard.yml` (OpenSSF Scorecard, `publish_results: false`) run on push to
`main` and weekly; CodeQL also runs on pull requests. All Actions are pinned by full commit SHA. Commit signatures
verify locally against `.github/allowed_signers`; citation metadata is in
`CITATION.cff`.

## Current state

- The current release is 3.0.0 (prepared 2026-12-27), a software release that
  evaluates the latest released profile, 2.0.0. It is unrelated to draft profile
  3.0.0. It blocks older profiles and guides below Level 3 by default
  (`--allow-legacy` opts out), always refuses files over 8192 bytes, and reduces the scanner to a character
  check. Profile 1.0.0 remains
  supported as a prior release (see `CHANGELOG.md`). `verifier.version` in
  2.0.0 reports is the software version; profile identity is in
  `profile_selection`. Release 2.1.0 closed the 2026-10-26 audit
  (SEC-001 to SEC-014): supervised hosted fetch worker with a shared 20-second
  deadline, linear-time scanner, scanner exit 3 for inconclusive scans,
  2.0.0 evaluation held to its profile text, and exact-host redirects
  (`cross-host-redirect`, with a one-step `www.` exception).
- Scanner foundation (2026-07-07): added `guidecheck scan`, a standalone
  instruction-surface scanner for existing files (AGENTS.md/CLAUDE.md/
  README/SKILL/llms.txt/assistant-guide.txt) that flags characters a reader
  does not see, independent of full assistant-guide.txt conformance — framed as
  "adoption steps 1-2," the low-friction front door ahead of full profile
  adoption. Packaged via `pyproject.toml`. It is installable from a source
  checkout (for example `uvx --from . guidecheck scan`) or through the
  Homebrew tap; it is not published to PyPI or npm.
- For DNS, integration or parser follow-up, read
  `docs/maintenance-evidence-2026-10-03.md` and the current roadmap queue.
  The 2026-10-03 documentation tranche is on `main` (34331b9); the receipt
  distinguishes the deployed source from that documentation work.
- The README leads with a captured failed verification and a source-checkout
  trial that repairs the same guide under 2.0.0 (evidence in
  `docs/readme-trial-evidence-2026-12-27.md`, held by
  `scripts/test_readme_trial.py`), and `docs/index.html` links the trial.
  The trial checks out release tag `v3.0.0`, captured from a fresh GitHub
  clone on 2026-12-27. Local exit status for 1.0.0 and 2.0.0 guides that declare
  `manifest-url` is an open roadmap question.
- For security remediation or delivery status, read
  `docs/security/maintenance.md`; `roadmap.md` owns the wider work queue.
  `handoffs/` contains only unprocessed temporary queues. Keep the original
  security audit untracked.
- Release and conformance-kit signing is settled: 0.6.0 and later use Sigstore
  cosign keyless in the tag-triggered release workflow; SHA256SUMS remains the
  integrity reference for 0.5.0 and earlier. Open items tracked in `roadmap.md`
  and `INTENT.md` include whether to build a second independent verifier
  implementation (Go vs Rust undecided) or recruit an external one, Level 5
  runtime-conformance fixture-suite design, and a possible higher provenance
  tier above Level 4/5.
- The hosted verifier at guidecheck.org/verify is explicitly a preview: its
  conformance fixture suite is incomplete and it has not been shown to pass
  it; signed `security.txt` anchors are not yet fetched by the hosted path.
  Since 2026-11-12 it awards no Level 4 under any profile and reports declared
  anchors as unverified (see `docs/security/maintenance.md`). It does not
  evaluate profile 3.0.0.

## Format over tool (2026-11-11)

Sam selected four directions and a work order; `INTENT.md` section "Format over
tool" is the single source. Order: security containment, then the Level 3
restricted command grammar as an opt-in profile, then promotion planning.
Containment shipped 2026-11-12 (`1377fcc`); the 3.0.0 draft merged unreleased
2026-11-24 (`e8bf9a9`). Promotion has a brief in `handoffs/`. The scanner
reduction shipped in software 3.0.0. No released profile has changed.

## Version-aware release (2026-09-05)

The approved version-aware dispatcher is released as 1.0.0. Legacy profiles retain the isolated 0.7.1 behavior; explicit
1.0.0 guides use strict repository-anchor exclusion. The 1.0.0 text
and examples live in `profiles/1.0.0/`, with schemas in `schemas/1.0.0/`.
Root normative documents and published guide bytes remain the legacy contract.
See `docs/anchor-dispatch-validation.md` for evidence and remaining release gates.
`make test` remains Python-only; `make test-verify-ui` requires Node 18+ and runs
the deterministic DOM contract separately. CI runs both.

Local bounded-execution findings are implemented in the shared verifier. Pins
remain unverified, including through hosted callers. See roadmap.md for pending
hosted fetching and independence decisions. Legacy profile behavior remains pinned to the pre-dispatch baseline.

## Corrected-content release (2026-09-07)

The opt-in 2.0.0 release selects `corrected-content-1` while retaining the
`1.0.0-strict` anchor policy. See `docs/corrected-content-policy-2026-09-07.md`
and `RELEASE_NOTES-2.0.0.md`. It does not migrate or reinterpret
legacy, 1.0.0, or self-guide bytes. The experimental POSIX CLI selector
`--contract posix-json-v1` is independent of the guide-declared profile
selector; see `docs/cli-contract.md`.
