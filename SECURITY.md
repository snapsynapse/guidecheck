# Security Policy

GuideCheck is a security-relevant standards project. Reports about weaknesses in the Human-Verifiable Assistant Guide profile, the verifier conformance profile, the schemas, or a published guide are welcome.

## Supported versions

Security fixes are made on `main` and ship in the next software release. The current release is 2.1.0; earlier releases are not patched, so the fix for a report against one is to move to the current release.

The current release evaluates released profiles 2.0.0 and 1.0.0 and the legacy profiles. A fix may change how the 2.0.0 evaluator behaves where it departed from the 2.0.0 profile text. Evaluation under 1.0.0 and the legacy profiles is held fixed for compatibility; a weakness in those rules is addressed in a later profile, not by changing their results. `CHANGELOG.md` records each case.

The hosted verifier at https://guidecheck.org/verify is a preview and runs the current release.

## Reporting

Email security@paice.work.

Do not open a public issue for a security report. Public disclosure before a fix or a documented mitigation can put adopters at risk.

Include where practical:

- which document, section, schema, or guide is affected
- the profile version
- the threat: what an attacker can achieve
- a concrete reproduction or worked example
- any suggested mitigation

## Scope

In scope:

- a profile rule that can be satisfied while still permitting the attack it was meant to prevent
- a conformance level that can be claimed without the protection it implies
- a verifier requirement that is unsound or that a conformant verifier could pass while missing a real attack
- a schema that permits a dangerous or malformed artifact
- an example or fixture that is itself unsafe or misleading

Out of scope, by design, and documented in `spec.md` section 27 and `threat-register.md`:

- compromise of a publisher, web host, DNS provider, package registry, or signing key
- an assistant runtime that ignores the profile
- human review error or social engineering through conforming prose
- environment-dependent command behavior

A report that the profile does not defend an out-of-scope threat is not a vulnerability, but a report that an out-of-scope threat should be moved in scope is welcome as a design discussion.

## Response

Reports are acknowledged and triaged. A confirmed weakness in a normative document is addressed in a profile revision with a `CHANGELOG.md` entry. Where a fix changes conformance, the change follows the versioning rules in `CONTRIBUTING.md`.

## Release artifact signing

From 0.6.0 onward, every GitHub release of GuideCheck is signed with
[Sigstore](https://sigstore.dev) cosign keyless from the tag-triggered
workflow at `.github/workflows/release.yml`. The signed artifacts are the
release tarball, the release zip, the conformance kit tarball, and the
combined `SHA256SUMS` file. Each ships with a `.sig` and `.crt` bundle
attached to the same GitHub release.

The verification identity for every signature is:

```
certificate-identity:    https://github.com/snapsynapse/guidecheck/.github/workflows/release.yml@refs/tags/v<version>
certificate-oidc-issuer: https://token.actions.githubusercontent.com
```

To verify a downloaded artifact, install
[cosign](https://docs.sigstore.dev/cosign/installation/) and run:

```
cosign verify-blob \
  --certificate guidecheck-2.1.0.tar.gz.crt \
  --signature   guidecheck-2.1.0.tar.gz.sig \
  --certificate-identity 'https://github.com/snapsynapse/guidecheck/.github/workflows/release.yml@refs/tags/v2.1.0' \
  --certificate-oidc-issuer 'https://token.actions.githubusercontent.com' \
  guidecheck-2.1.0.tar.gz
```

The example names release 2.1.0. For another release, replace the version in all four places.

A successful verification confirms three properties: the artifact bytes have not changed since signing; the signature was issued by the release workflow at the named repository under the named tag; the signing event is recorded in the public Rekor transparency log and can be inspected at https://search.sigstore.dev.

Earlier releases (0.5.0 and prior) are unsigned. The `SHA256SUMS` file published with each release remains the integrity reference for those tags.

Reports of misuse of the signing identity (a release that does not come from the workflow above) are in scope and welcome.

## Continuous analysis and supply chain

Two additional workflows run in CI. `.github/workflows/codeql.yml` runs CodeQL static analysis for Python and JavaScript on pushes and pull requests to `main` and on a weekly schedule. `.github/workflows/scorecard.yml` runs OpenSSF Scorecard on pushes to `main`, weekly, and on manual dispatch. Scorecard results are not published to the OpenSSF API; the SARIF output is retained as a workflow artifact and uploaded to code scanning only. Every GitHub Action used in `.github/workflows/` is pinned by full commit SHA, with the released version recorded in a trailing comment.

## Disclaimer

This profile reduces a specific trust gap. It does not make instructions safe. Conformance is not safety. See `spec.md` section 1.
