# GuideCheck Adoption Guide

## Version-aware adoption

Existing supported legacy guides keep their evaluation: the same findings and
the same level. Since release 3.0.0 the verifiers no longer accept that result
by default. A guide evaluated under a profile older than 2.0.0 is blocked with
`gate.profile-superseded` unless the caller names its version, so publishers
who want a default pass should migrate to 2.0.0. The current release is [3.0.0](RELEASE_NOTES-3.0.0.md),
which evaluates the latest released profile,
[2.0.0](https://github.com/snapsynapse/guidecheck/blob/v2.0.0/profiles/2.0.0/spec.md);
[1.0.0](https://github.com/snapsynapse/guidecheck/blob/v1.0.0/profiles/1.0.0/spec.md) and legacy profiles remain supported.

Deliberately adopting 1.0.0 requires matching guide/manifest profile declarations
and another qualifying anchor when the repository was the only source of
provenance. Repository hash matches remain useful corroboration, but cannot
qualify for 1.0.0 Level 4. Retain legacy declarations until deliberately migrating.
Consumers that require 1.0.0 can use the `required_profile_version` API field or
`--require-profile-version` local CLI assertion. These reject an incompatible
guide rather than reinterpret its bytes. Local evaluation still caps at Level 3.
Under the 1.0.0 and 2.0.0 policies, a guide that declares `manifest-url` also
reports blocking `anchor.independent.missing` and exits 1 locally even at
Level 3; see [the roadmap](roadmap.md) for this open question.

Deliberately adopting 2.0.0 requires matching guide and manifest profile
declarations. Its `corrected-content-1` policy is opt-in and its
`1.0.0-strict` anchor policy still excludes repository-file evidence from Level
4 qualification. It does not migrate existing reports. The experimental POSIX
CLI selector, `--contract posix-json-v1`, is independent of the guide-declared
profile selector; see [the CLI contract](docs/cli-contract.md).

The guidance below describes the published legacy profile. See the
[compatibility contract](docs/anchor-policy-compatibility.md),
[corrected-content policy](docs/corrected-content-policy-2026-09-07.md), and
[release notes](RELEASE_NOTES-2.0.0.md) for selection and status. Release 2.1.0
and later hold 2.0.0 evaluation to the profile text: a 2.0.0 guide that declares
`code-executing` behind an unrecognized wrapper, redirects a `normal` action
outside its `cwd`, or ships a manifest with an empty `guide-path`, a
non-semantic `guide-version` or a non-https `immutable-release-url` now scores
lower; see the [2.1.0](RELEASE_NOTES-2.1.0.md) and
[3.0.0](RELEASE_NOTES-3.0.0.md) release notes.

Current verifier status, 2026-11-22: no GuideCheck verifier awards Level 4. The
local CLI caps at Level 3 and the hosted verifier reports declared anchors as
fetched but unverified. The Level 4 steps and checklist below therefore
describe how to publish the evidence, not a result a verifier confirms today.
`level5_ready` is evaluated only for a Level 4 result, so no verifier reports
it as true.

When a verifier result gates anything, state the gate: locally,
`--require-profile-version 2.0.0 --level 3`. Since release 3.0.0 both verifiers
apply that gate by default and the report's `Proceed?` line reflects it; in
earlier releases the guide's own declaration chose the checks and a guide below
Level 3 could pass. State the gate anyway, so a later release cannot move it,
and gate on the exit status.

This is the practical on-ramp to GuideCheck. It explains what an
`assistant-guide.txt` artifact is, what the conformance ladder means in
operational terms, and how to publish a conforming guide one level at a time.
For the exact normative requirements, `spec.md` is authoritative; this guide
points into it.

GuideCheck is a trust boundary protocol for agent instruction surfaces. It
helps ensure the instructions humans approve are the same instructions agents
execute.

## Who this is for

Adopt GuideCheck if you publish instructions an AI assistant will act on:

- AI-assisted install, setup, or local-development guides
- migration and upgrade runbooks
- remediation and incident playbooks
- support and operations runbooks
- agent skill installation guidance

It is relevant to maintainers who ship those guides, to security and platform
engineers who review them, and to verifier authors building tooling.

### Ecosystem integrations

GuideCheck also composes with agent protocols whose setup and operating
guidance crosses the same trust boundary. These are integrations of the core
profile, not additional audiences or separate profiles: an MCP server's
installation and tool-review guidance, or an A2A companion note for delegated
tasks and remote-agent operating boundaries, is published as an ordinary
`assistant-guide.txt` and verified the same way. The non-normative notes in
`docs/mcp-integration.md`, `docs/a2a-integration.md`, and
`docs/acs-integration.md` map those surfaces onto the profile.

## Why this exists

An AI-assisted guide reaches an assistant through HTML, rendered Markdown,
PDFs, docs sites, copied terminal output, and screenshots. Each of those
surfaces can carry text a model ingests but a human never sees. A tool-using
assistant then runs those instructions with the operator's authority: it
executes commands, edits files, installs packages, and calls APIs.

That is a review-integrity problem. The human may approve one instruction
surface while the assistant executes another. In operational terms, the
failure can look like credential exposure, a destructive command, a malicious
dependency install, disabled safeguards, broader MCP tool access, or a remote
agent returning instructions that were never reviewed as executable guidance.

GuideCheck removes the presentation layer. It defines one artifact, a
plain-text file named `assistant-guide.txt`, small enough and strict enough
that the text a human reviews is the text the assistant runs. See `spec.md`
section 3, and `design-rationale.md` for the reasoning.

## The conformance ladder

The ladder is additive and honest. Each level states what it has checked and
what it has not. A higher level adds structure and provenance; it never adds a
safety claim.

| Level | What it establishes | What you publish |
|---|---|---|
| 0 | Instructions are only available through surfaces that can hide or transform text | nothing yet |
| 1 | A plain-text guide exists, is reachable, and carries the compact verification instruction | a `.txt` guide |
| 2 | Strict ASCII byte profile, size limits, no disallowed constructs | the same guide, within the byte profile |
| 3 | A full assistant safety contract: required sections, action blocks, explicit approval gates | a structured guide |
| 4 | Verifiable provenance: a sidecar manifest plus a cross-channel hash on an independent control plane | guide, manifest, one anchor |
| 5 | A conformant assistant runtime mechanically enforces the execution contract | guide plus runtime |

## Choosing a target level

- Level 1 to 2 is the right first commitment for most publishers. It is
  plain-text work and removes the presentation-layer attack surface
  immediately.
- Level 3 is the recommended target for any guide that drives real
  operational actions. It is the first level at which a verifier checks that
  approval gates are declared; enforcing them is a Level 5 runtime duty.
- Level 4 suits high-consequence guides where the publisher can host a
  manifest and publish a hash on an independent channel.
- Level 5 is a joint guide-plus-runtime claim. A guide author reaches Level 4;
  Level 5 is asserted by a conformant runtime, not by a file.

A guide is not obliged to reach Level 3 in one step. Publishing at Level 1 or
2 first is a valid and useful state. The verifiers block such a guide by default
since release 3.0.0. Include a metadata block that declares profile 2.0.0, so a
caller can accept it with `--level` or `requested_level`; a guide that declares no
version can be accepted only with the local `--allow-legacy`.

For teams seeking the highest guide-file score, the target is Level 4 of 4.
If verifier output also says `level5_ready: true`, the guide is prepared for a
Level 5 runtime check. The checker should not present this as `Level 4 of 5`
or as a missing point.

## How to reach each level

For a worked example with verifier output after each step, from an empty file to Level 3 under 2.0.0, see [docs/first-guide.md](docs/first-guide.md).

### Level 1: plain text available

1. Write the task instructions as a plain `.txt` file named
   `assistant-guide.txt`.
2. State the task scope and the canonical project or repository URL.
3. Add the compact verification instruction before any action instructions.
   Canonical wording is in `spec.md` section 10.2.
4. Make it reachable from a canonical surface: serve it at
   `/.well-known/assistant-guide.txt`, place it at the repository root, or
   both. When both are served, keep them byte-identical (`spec.md` section 6).

On GitHub Pages, add an empty `docs/.nojekyll` file when publishing from
`docs/`; otherwise Jekyll processing may omit the `.well-known` directory.

### Level 2: human-verifiable byte profile

1. Restrict the file to the byte profile: ASCII printable bytes plus LF, no
   tabs, no carriage returns, no control or invisible characters (`spec.md`
   section 8).
2. Stay within the limits: 8192 bytes, 120 bytes per line, 400 lines.
3. Remove disallowed constructs: HTML, CSS, JavaScript, images, remote
   embeds, data URLs, escape sequences, encoded command blobs (`spec.md`
   section 9).
4. Serve it with `Content-Type: text/plain; charset=utf-8` and
   `X-Content-Type-Options: nosniff` (`spec.md` section 20).

GitHub Pages does not provide project-level control over response headers, so
publishers cannot add `X-Content-Type-Options` or `Strict-Transport-Security`
there. These headers are profile SHOULDs. Record the limitation rather than
spending effort on an unavailable Pages setting or overstating the result.

### Level 3: assistant safety contract

1. Add the metadata block with all required fields (`spec.md` section 11).
2. Add the required sections, each restated in the guide's own prose: title,
   scope, invocation prompt, safety rules, threat model, action classification,
   untrusted content handling, authority statement, and disclaimer (`spec.md` section 10.1).
3. Express every substantive action as a structured `[action]` block with
   `id`, `class`, `approval`, and `command` (`spec.md` section 12).
4. Set `approval: required` on every `privileged`, `destructive`,
   `persistence-changing`, `data-accessing`, or `code-executing` action.
5. Add stop-and-ask conditions and an acceptance checklist (`spec.md`
   sections 13 and 22).

### Level 4: verifiable provenance

1. Publish a sidecar manifest at a stable URL with `guide-sha256`,
   `guide-bytes`, and `immutable-release-url`; name it in the `manifest-url`
   metadata field (`spec.md` section 11).
2. Cross-publish the same `guide-sha256` on at least one independent control
   plane: a DNS TXT record, package registry metadata, a public repository
   file, a signed `security.txt`, or a public append-only transparency log.
3. Confirm a verifier reports both the manifest match and one agreeing
   independent anchor. The hosted verifier currently reports the anchor as
   matching and unverified; see the status note above.

Package registry examples:

- npm `package.json`:
```text
"assistantGuide": {
  "url": "https://example.com/.well-known/assistant-guide.txt",
  "sha256": "<64-hex>"
}
```
- PyPI `pyproject.toml`:
```text
[project.urls]
Assistant-Guide = "https://example.com/.well-known/assistant-guide.txt"
```
  Carry the hash in the sidecar manifest referenced by the guide metadata.
- Cargo `Cargo.toml`:
```text
[package.metadata.assistant-guide]
url = "https://example.com/.well-known/assistant-guide.txt"
sha256 = "<64-hex>"
```
- Generic registry metadata:
```text
assistantGuide.url = "https://example.com/.well-known/assistant-guide.txt"
assistantGuide.sha256 = "<64-hex>"
```

When package registry metadata is the chosen independent anchor, include a
`registry-url` in the guide metadata that points to a specific package record,
not a registry homepage or search result.
For JSON registry records, put the hash inside assistant-guide-specific
metadata, such as `assistantGuide.sha256`; unrelated `sha256` fields elsewhere
in the package record do not count as GuideCheck anchors.

The manifest may name the release that will contain the guide before that tag
or release URL exists. Publish the release as part of the same release process;
verifiers check URL reachability at verification time, not commit ancestry.

### Rotating a Level 4 guide

Every guide edit changes the hash and requires every derived artifact and
anchor to move together. Use this order:

1. Batch intentional guide edits so one release requires one anchor rotation.
2. Synchronize the served guide copy, manifest hash and byte count, repository
   trust-bundle pins, and other in-repository derivations.
3. Run repository checks that assert byte identity, manifest consistency, and
   trust-bundle pins before deployment.
4. Deploy the guide and manifest.
5. Update DNS TXT, package-registry metadata, transparency-log entries, and
   every other independent anchor.
6. Re-run a fetching verifier against the public URLs and anchors.

A verifier should report divergence between deployment and the final anchor
update. That expected failure is the cross-channel control working; keep the
window short. A DNS TTL no greater than 3600 seconds limits propagation delay.

Prefer commands and stable acceptance criteria over copying current command
output into the guide. Test counts, version-pinned expectations, and other
volatile facts force a guide rotation whenever they change. If a volatile fact
is necessary, make its refresh a release-checklist item and test the semantic
claim separately; byte/hash synchronization alone cannot detect stale prose.

### Level 5: runtime-enforced execution

Level 5 is not a guide-only claim. A guide author prepares for it by reaching
Level 4 and following the Level 5 preparation list in `spec.md` section 18.
The Level 5 claim itself belongs to a conformant assistant runtime that
mechanically enforces the execution contract defined in `spec.md` section 18.

## Guide-author checklist

Use this before publishing. It tracks the normative requirements; `spec.md`
is authoritative on each.

Level 1
- [ ] file is plain `.txt`, named `assistant-guide.txt`
- [ ] task scope stated
- [ ] canonical project or repository URL present
- [ ] compact verification instruction appears before any action instructions
- [ ] reachable from a canonical surface; both copies byte-identical if both are served
- [ ] `.nojekyll` present when GitHub Pages must serve `.well-known`

Level 2
- [ ] byte profile satisfied: ASCII printable plus LF, no tabs, carriage returns, control, or invisible characters
- [ ] within 8192 bytes, 120 bytes per line, 400 lines
- [ ] no disallowed constructs
- [ ] served as `text/plain; charset=utf-8` with `nosniff`

Level 3
- [ ] metadata block present with all required fields
- [ ] all required sections present and restated in the guide's own prose
- [ ] every substantive action is an `[action]` block
- [ ] `approval: required` on every privileged, destructive, persistence-changing, data-accessing, and code-executing action
- [ ] `command` fields satisfy the section 12 restrictions
- [ ] every `code-executing` action that invokes an in-repo script or entry point inlines its commands or pins the bytes with `exec-sha256` (0.7.0; spec section 12)
- [ ] `networked` actions declare a narrow `egress`
- [ ] stop-and-ask conditions and acceptance checklist present
- [ ] no safety overclaiming

Level 4
- [ ] sidecar manifest published and named in `manifest-url`
- [ ] `immutable-release-url` resolves after the release is published
- [ ] `guide-sha256` cross-published on at least one independent channel
- [ ] a verifier confirms the manifest match and one agreeing anchor
- [ ] guide rotation updates every served copy, derived pin, and independent anchor

Level 5 readiness
- [ ] every action declares `runner`
- [ ] every networked action uses `approval: required`
- [ ] shell actions use `runner: shell`, require approval, and include a narrow `notes` rationale
- [ ] applicable `cwd`, `env`, and `egress` fields are narrow and explicit
- [ ] verifier output reports `level5_ready: true` (no current verifier reports this; see the status note above)

## Conformance is not safety

Conformance to this profile, at any level, does not mean a guide is safe to
follow, that the publisher is trustworthy, or that an assistant may skip the
security practices a competent operator already applies. A verifier confirms
form. The human confirms meaning. Read the full guide before authorizing an
assistant, and read `operator-guide.md` for the defense-in-depth practices
that go with adoption.

## Next steps

- `spec.md`: the normative Human-Verifiable Assistant Guide profile
- `verifier-conformance.md`: the normative profile for verifier tools
- `operator-guide.md`: non-normative operator practices
- `examples/`: sample conforming guides
- Verify a guide at https://guidecheck.org/verify
