# Operator Guide: Defense in Depth

Status: non-normative companion to `spec.md`.

Version note: the current release profile is 2.0.0. It preserves legacy and
1.0.0 evaluation while selecting `corrected-content-1` only for a matching
2.0.0 guide declaration. To require a profile, assert
`required_profile_version` in a hosted request or use
`--require-profile-version` locally. Since release 3.0.0 both verifiers require
2.0.0 and Level 3 unless told otherwise, so an older guide is blocked until its
publisher migrates it or you name its version. Do not change an existing guide or its
anchors merely to upgrade verifier software. See
[adoption guidance](ADOPTION.md#version-aware-adoption) and
[the release notes](RELEASE_NOTES-3.0.0.md).

During rollout, an older hosted verifier may ignore an unfamiliar request field.
Consumers requiring 2.0.0 must also validate the response against the released
schema and confirm `profile_selection.evaluated_policy` is `2.0.0`. HTTP 200 or
a legacy Level 4 result is insufficient. Production source identity and the
self-guide result were rechecked in the [maintenance evidence](docs/maintenance-evidence-2026-10-03.md);
that dated observation is not a guarantee about a later request. The experimental POSIX CLI selector,
`--contract posix-json-v1`, is independent of the guide-declared profile
selector; see [the CLI contract](docs/cli-contract.md).

This guide is for the operator: the person who authorizes an assistant to
follow an `assistant-guide.txt` and supervises it while it acts. It is not
part of the normative profile. It collects the practices that go with
adopting GuideCheck, regardless of how high a guide scores against the
profile. Read it alongside `spec.md` section 27, which enumerates the threats
the profile does not address.

GuideCheck supports inspectable installation by checking a bounded instruction
artifact for presentation tricks, structural violations and selected provenance
signals. It does not establish that an assistant executes only the reviewed
actions. It is not, by itself, a secure install procedure. The
practices below remain the operator's responsibility regardless of how high a
guide scores against the profile.

## What the result establishes

- Levels 1 through 3 check the guide artifact under its declared supported profile.
- The hosted verifier fetches and reports declared Level 4 provenance evidence but does not verify it, so it does not award Level 4. A guide hash identifies bytes; it does not establish publisher benevolence or safe command effects.
- An `exec-sha256.unverified` finding means an execution pin was declared but the verifier did not read the invoked artifact. Review that artifact separately before approving its execution.
- `level5_ready` describes guide-side preparation. No GuideCheck Level 5 runtime evaluation is currently delivered.
- The [ACS integration pattern](docs/acs-integration.md) is advisory. Hook names and an inventory entry do not prove that a deployed host enforces the policy.

## Before authorizing the assistant

- Read the full guide. The size limits in `spec.md` section 8 exist so that
  "read the full guide" is realistic. If the guide is too long to read, treat
  that as a finding.
- Confirm the canonical URL with the publisher through a channel that does not
  depend on the same web property. For high-consequence operations, prefer a
  signed release note, a code-signing key fingerprint, or a person you trust
  who can vouch for the publisher.
- Compare the `applies-to` field against the version of the software you
  actually have. A guide written for `>=2.3.0, <3.0.0` is not a guide for your
  `3.1.0` install.
- Check `status` and `valid-until`. A `deprecated` or expired guide is a stop,
  not a warning. The verifier reports a deprecated guide only as a warning, so
  check it yourself.
- Decide your tolerance per action class before you start. Pre-committing to
  "I will not approve any `privileged` action today" prevents in-the-moment
  approval drift.

## While the assistant is acting

- Keep the assistant on least-privilege tool permissions. A guide that fits
  this profile still needs a sandbox underneath it.
- Do not let the assistant raise its own permissions, disable sandboxing, or
  batch approvals across action ids. `spec.md` section 12 forbids the guide
  from asking; the runtime should also forbid the assistant from doing.
- Watch the verbatim action block at each approval prompt. If the displayed
  command does not match what the assistant is about to run, stop and
  investigate.
- Maintain operating-system permission prompts. If the OS asks for elevation,
  that question is for you, not the assistant.
- Log executed actions. Post-hoc review is the only defense against
  approval-fatigue mistakes.

## Around the assistant

- Back up state before any destructive or persistence-changing action. The
  guide may declare a command non-destructive; your backup is what protects
  you when the declaration is wrong.
- Run unfamiliar guides in a disposable environment first: a VM, a container,
  a scratch workstation, a non-production cluster. Promotion to production is
  a separate decision.
- Apply network egress controls at the host or network layer. The `egress`
  field in a guide is a declaration; your firewall is the enforcement.
- Keep secrets out of the assistant's reach. `spec.md` section 16 forbids
  secrets in the guide; you still must not hand the assistant a session that
  has unrestricted access to credential stores.

## What this profile does not replace

- code signing, release attestation, and software bill of materials for the
  underlying project
- package manager trust policy and lockfile review
- vulnerability scanning of the dependencies the guide installs
- security review of the underlying software itself
- incident response, monitoring, and audit
- organizational change-management for production systems

If you are deploying AI-assisted installs at scale, treat conforming guides as
one control among many. A program built on this profile alone is
under-defended.

## Anti-pattern: verifier as oracle

Do not run a guide through a verifier, see a green result, and skip reading
it. The verifier is a filter that catches a specific class of
presentation-layer and structural attacks. It cannot detect a publisher who
has decided to harm you in plain ASCII. Your reading is the control that
catches that case.

## Anti-pattern: trust transference

A guide is not trustworthy because:

- it is on a domain that hosts other things you trust
- it has a high conformance level
- a verifier returned no findings
- it is referenced from a popular `llms.txt`
- an assistant said it looked fine

A guide is provisionally trustworthy when its publisher is known, its content
matches your expectations for the task, its actions are scoped and
approval-gated, and the surrounding operational controls (backups, sandbox,
least privilege, signed releases) are in place. Conformance contributes to
that judgment. It does not constitute it.
