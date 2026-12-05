# GuideCheck 2.1.0 release notes

Release version: 2.1.0

GuideCheck 2.1.0 is a software release. It evaluates the same profiles as
2.0.0: profile 2.0.0 remains the latest released profile, 1.0.0 and legacy
declarations remain supported, and no guide or manifest needs migration. The
0.7.1 self-guide, its anchors and frozen legacy and 1.0.0 reports are
unchanged.

The release closes the 2026-10-26 security audit, SEC-001 to SEC-014. Details
and evidence are in [the security maintenance record](docs/security/maintenance.md)
and [the changelog](CHANGELOG.md).

## Behavior changes

Each change below fails closed or brings code in line with published text.
Callers should check them before upgrading a gate.

- Profile 2.0.0 evaluation follows the profile text (SEC-005, SEC-006,
  SEC-013). An action that declares `code-executing` behind a command head no
  classification table recognizes reports `action.exec-target-unresolved`. A
  `normal` action may redirect only to a path inside its declared `cwd`,
  reported otherwise as the new `command.redirection-target`. A manifest with
  an empty `guide-path`, a `guide-version` that is not a semantic version or
  an `immutable-release-url` that is not an https URL reports the new
  `manifest.field-invalid` and is invalid. A 2.0.0 guide that relied on these
  gaps now scores lower, locally and in the hosted verifier.
- Reports from the 2.0.0 evaluator carry `verifier.version` 2.1.0. The field
  is the software identity; `profile_selection.evaluated_policy` still names
  2.0.0.
- `guidecheck scan` exits 3 (inconclusive) when it found nothing but a surface
  was skipped, truncated or not followed (SEC-008, SEC-009, SEC-010). Exit 0
  now means every discovered surface was read in full and nothing was found.
  Directory mode also scans `llms.txt`.
- The hosted verifier and the scanner's URL mode follow a redirect only to the
  same host, or between a host and its `www.` form (SEC-004, SEC-025). Any
  other redirect fails with the new error code `cross-host-redirect`, which
  replaces `cross-domain-redirect`. Publish a guide at the URL it is verified
  from.
- The hosted verifier runs every fetch in a supervised child process under one
  20-second deadline shared by the request's fetches (SEC-003), caps results
  at Level 3 and reports declared anchors as unverified (SEC-015), refuses
  files over 8192 bytes and malformed URLs before evaluation, and accepts only
  `Content-Type: application/json`.
- The scanner runs in time linear in input size (SEC-007), does not follow
  symbolic links in directory mode, reads at most 2 MiB of a file and escapes
  untrusted text in its output.
- In the experimental `posix-json-v1` CLI contract, `--level 4` on a guide
  below Level 3 is `rejected` (exit 2), not `inconclusive`.

## Unchanged

- Profiles 1.0.0 and 2.0.0 text, schemas and fixtures.
- Draft profile 3.0.0 stays unreleased. Only the local CLI evaluates it, and
  it labels the result a draft.
- The release workflow: tags are gated by `scripts/check_release_ref.py` and
  artifacts are signed with Sigstore cosign keyless.

The normative requirements remain in the
[2.0.0 specification](https://guidecheck.org/profiles/2.0.0/spec.md) and
[verifier conformance profile](https://guidecheck.org/profiles/2.0.0/verifier-conformance.md).
