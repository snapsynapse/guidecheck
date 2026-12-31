# Project Context

## What this project is

GuideCheck is an open standard owned by Snap Synapse: the
Human-Verifiable Assistant Guide profile. It defines `assistant-guide.txt`, a constrained,
ASCII-only, size-capped plain-text artifact for assistant-facing install,
implementation, remediation, migration, and operational instructions — one
that a human can review in full before an AI agent is allowed to act on it.
The core claim is "review integrity": the instruction surface a human
approves and the instruction surface an agent executes should be one bounded
artifact, closing the gap that hidden HTML comments, invisible Unicode,
CSS-hidden text, or runtime-fetched payloads can otherwise exploit.

Companion tooling: a reference verifier (Levels 1-3, locally and via
the hosted checker) and, as of 0.7.x, `guidecheck scan`, a standalone
instruction-surface scanner that checks existing files people already
publish (AGENTS.md, CLAUDE.md, README, SKILL files, llms.txt,
assistant-guide.txt) for characters a reader does not see — designed as a
zero-adoption-cost front door into the standard.

Explicitly out of scope / not claimed: conformance to the profile does not
mean a guide is safe, that its publisher is trustworthy, or that an assistant
may skip ordinary security practice. The profile verifies form; a human
still verifies meaning.

## Audience

- AI governance practitioners needing evidence guidance was reviewable
  before an assistant acted on it.
- Security engineers working on prompt injection and hidden-instruction
  channels.
- AI platform / MLOps engineers operationalizing assistant workflows.
- MCP server authors and host implementers needing reviewable install,
  configuration, tool, resource, and approval boundaries.
- A2A implementers evaluating trust boundaries for delegated tasks and
  remote-agent instructions.
- Technical policy / compliance professionals working on evidence and
  control design.
- Anyone taking basic precautions against prompt injection when using AI
  agents to install software or take autonomous action.

## Style / tone

Formal, precise, standards-document register throughout README and the
normative specs — dense, declarative sentences, minimal hedging, heavy use of
defined terms ("conformance," "profile," "anchor," "finding id"). Explanatory
docs (design-rationale, operator-guide, roadmap) are more discursive but stay
technical and unembellished. No marketing language; claims are consistently
qualified ("Conformance is not safety," "preview," "not a commitment").
Changelog and commit messages favor full sentences explaining rationale, not
just what changed. This is house style for GuideCheck specifically — treat it
as the model for any new content in this repo (site copy, docs, release
notes), rather than a default for other projects.

## Key URLs

- Canonical site: https://guidecheck.org/
- Hosted verifier: https://guidecheck.org/verify
- Repository: https://github.com/snapsynapse/guidecheck
- Owner: https://snapsynapse.com/
- Referenced external incident write-up (motivates the 0.7.0 bounded-execution
  work): https://0din.ai/blog/clone-this-repo-and-i-own-your-machine

## Current status

The current release is 3.0.0, which evaluates the latest released profile,
2.0.0, and blocks older profiles and guides below Level 3 by default; 1.0.0 remains supported as a prior profile (see
`CHANGELOG.md`). Scanner foundation:
`guidecheck scan`, an instruction-surface scanner for pre-existing
AGENTS.md/CLAUDE.md/README/SKILL/llms.txt-style files (2026-07-07).
Undecided/open items live in
`roadmap.md` and `INTENT.md`: a possible second independent verifier
implementation (language undecided), the Level 5 runtime-conformance fixture
suite design, and a possible higher provenance tier. Release and conformance-
kit signing is settled on Sigstore cosign keyless for 0.6.0 and later. Current
maintenance evidence and local integration/parser closeout are recorded in
`docs/maintenance-evidence-2026-10-03.md`; the 2026-10-03
documentation tranche is on `main` (34331b9) and the receipt distinguishes the
deployed source from that documentation work. The README leads with a captured
failed verification and a source-checkout trial (2026-10-21); the roadmap
records the open question of local exit status for guides that declare
`manifest-url`. See
`CLAUDE.md` for technical/agent-facing detail.

## Version-aware release (2026-09-05)

Version-aware dispatch and opt-in 1.0.0 anchor qualification ship in release
1.0.0. The published self-guide stayed at 0.7.1 until 2026-12-30, when it moved to
2.0.0. Legacy reports and anchor semantics are
preserved. The 1.0.0 profile documents live in `profiles/1.0.0/`; validation evidence
and delivery limits are in `docs/anchor-dispatch-validation.md`.

Local bounded-execution findings are implemented in the shared verifier. Pins
remain unverified, including through hosted callers. See roadmap.md for pending
hosted fetching and independence decisions. Legacy profile behavior remains pinned to the pre-dispatch baseline.

## Corrected-content release (2026-09-07)

The 2.0.0 release adds an explicitly selected `corrected-content-1` policy
while retaining the `1.0.0-strict` anchor policy. Legacy and 1.0.0 profiles,
and their reports remain frozen. Release scope is
recorded in `RELEASE_NOTES-2.0.0.md` and
`docs/corrected-content-policy-2026-09-07.md`. The experimental POSIX CLI
selector `--contract posix-json-v1` is independent of the guide-declared
profile selector; see `docs/cli-contract.md`.
