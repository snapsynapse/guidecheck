# Security maintenance

Scope: GuideCheck repository security remediation and its remaining work queue.
Updated: 2026-12-27, America/Denver.

## Baseline and delivery state

The 2026-10-26 audit reviewed commit `9b39a46` and recorded fourteen findings:
one high, eight medium, and five low. The original audit remains local and
untracked at `docs/security/audits/audit-2026-10-26.md`; its evidence dates and
historical local-only follow-up are preserved. This record tracks later state
without rewriting that audit.

- SEC-001's hosted-path mitigation was committed and pushed as `08de124`.
  Arbitrary transparency-log URLs are neither fetched nor qualified. The hosted
  handler reports `anchor.transparency-log.unverified`; supported DNS and
  package-registry anchors remain available. Twenty-eight offline regression
  cases cover all eleven supported profiles and positive controls. The trusted
  in-process evaluator interface retains its historical evidence contract.
- Fixture commit `fad7f72` added two static files without changing verifier
  logic. SEC-002 was subsequently committed and pushed as `96c648e`; exact-commit
  CI and production verification passed on 2026-11-08. The production receipt
  matched all fourteen source hashes and six served files, with benign DNS,
  registry and redirect controls passing. This is dated delivery evidence;
  later SEC-003 candidate delivery is separate from worker activation.
- The retained 2026-10-26 registry receipt records publication of
  `@snapsynapse/guidecheck-registry-fixture@0.0.1`, matching `latest` and
  `verification` tags, and tarball SHA-256
  `42dc42e8415ac2b6b0b95bc16f180f998f2c52b23bfcc3306ea05fb6fcca9d00`.
  At 23:43 MDT, production returned Level 4 with zero blockers and package-registry
  as the sole qualifying anchor. Guide/manifest/registry evidence matched guide
  SHA-256 `3566a9b52bc4549bc40660211fbd13cebf2abc10fc091a047dcd885207ad1afe`.
  Repository evidence matched but did not qualify. The fixture retains its
  disclosed nonstandard path and inherited review date. This is dated evidence,
  not a fresh registry verification or human attestation.
- Detailed local receipts remain in
  `out/registry-anchor-verification-plan/live-verification.md` and its
  `live-evidence/` directory. The earlier mocked SEC-002/SEC-003 observations
  remain in `out/security-followup-2026-10-26/fetch-probe.json`.
- A second local audit, dated 2026-11-11, is untracked at
  `docs/security/audits/audit-2026-11-11.md`. This record tracks SEC-015 from
  it, below. The findings from it and from the 2026-11-22 audit that were fixed
  on 2026-12-27 are recorded under "Later audit findings fixed on 2026-12-27".
- As of 2026-11-08, GitHub has no open issues or PRs and thirteen open
  code-scanning alerts. Those alerts are separate from the audit findings.
  Successful CodeQL/Scorecard runs do not close either inventory.

## SEC-002 containment and delivery

Status: committed, pushed and verified live as `96c648e` on 2026-11-08 after
local review on base `fad7f72`. Linux Python 3.10/3.12, CodeQL and Scorecard CI
passed at that commit. Retained evidence: `out/security-sec002-live-2026-11-08/`.
No software/profile version or dependency change.

`safe_fetch` captures each redirect's Location and closes the response without
reading its body. Every hop already opens a fresh connection and sends
`Connection: close`; draining an unused body serves no reuse purpose. Explicit
response closure also covers streams detached from the connection by
`http.client`. The existing `finally` still closes the connection.

The patch retains missing-target errors, relative URL resolution, redirect
history/count limits, scheme/domain/IP checks, TLS validation, variation
headers, sanitized errors, and final-response Content-Length/MAX_BYTES checks.

Regression coverage in `scripts/test_fetch_replay.py` includes:

- All five statuses (301, 302, 303, 307, 308) with body-read traps under oversized
  Content-Length, absent Content-Length, and chunked framing.
- Missing/empty Location for every status, with no body reads or next request.
- Scheme/domain/private-address rejection, including real per-hop IP validation
  against mocked DNS; maximum-length chains and redirect exhaustion.
- Response and connection closure before the next connection; cleanup on final
  read timeout/error and next-hop DNS failure.
- Real standard-library HTTPResponse parsing over in-memory streams for all
  three framing variants, including chunk-header and body-read traps.
- Final bodies at MAX_BYTES and MAX_BYTES+1 with absent, malformed, or
  underreported Content-Length; existing declared-length rejection remains.

The historical `fixtures/compatibility/preserved-artifacts.json` is unchanged.
It includes the old fetch-source digest, so `test_profile_dispatch.py` explicitly
asserts that historical value and pins the current reviewed transport digest.
The subsequent SEC-003 private extraction preserves the transport body while
changing its function boundary; its explicit digest expectation is separate.
All other preserved-artifact checks and full report replays remain unchanged.
This exception permits this transport correction, not profile reinterpretation.

Historical local validation on 2026-11-08, before the delivery checks above:

| Check | Result |
|---|---|
| New regression cases against the unmodified HEAD fetch module | 105 failed assertions; exit 1. Body reads and missing stream closure reproduced without network traffic. |
| Patched fetch replay suite | 187 passed, 0 failed. |
| Fetch-safety suite | 36 passed, 0 failed. |
| `make test test-verify-ui`, Python 3.15.2 | Passed, including frozen report replays, preserved-artifact checks, hosted anchor/API positives, and UI contract. |
| `make test test-verify-ui`, Python 3.12.16 | Passed on a supported runtime. Python 3.10 was not available locally; no new CI run was triggered. |
| Additional offline review probes, Python 3.12.16 | 90 cases passed through real HTTPSConnection/HTTPResponse classes across all five redirect statuses, three framing variants, close/keep-alive responses, missing targets, and rejected destinations. No actionable review findings. |
| Original audit and sponsors handoff | SHA-256 values match the pre-edit baseline; both remain untouched. |
| `git diff --check` | Passed. Frozen evaluator/profile/schema/fixture and published guide bytes have no diff. |

Local logs: `/private/tmp/guidecheck-sec002-red-final.log`,
`/private/tmp/guidecheck-sec002-green.log`,
`/private/tmp/guidecheck-sec002-safety.log`,
`/private/tmp/guidecheck-sec002-full-tests.log`, and
`/private/tmp/guidecheck-sec002-python312-tests.log`. These temporary logs are
supporting receipts; the results above remain here if temporary files expire.
No packages or release archives were built during this SEC-002 proof, and no live
malicious probes ran.

## SEC-015 containment

Status: pushed to `main` and deployed to production on 2026-11-12 as
`1377fcc`, with exact-commit CI passing and a production check of the
self-guide recorded below. No software/profile version or dependency change.

Finding: the hosted handler derived every anchor location from fields in the
guide bytes (DNS name from `canonical-url`, registry record from
`registry-url`, repository file from `repository-url`). Nothing compared them
with the checked URL, so whoever writes the guide chooses where its
"independent" evidence comes from. The audit reproduced Level 4 with zero
blockers from a foreign-domain DNS anchor, an attacker-named npm package, and
a legacy-profile attacker repository.

Containment by removal, as decided by Sam on 2026-11-11: the hosted verifier
no longer awards Level 4. Binding anchors to the checked host was the
alternative and was not chosen. In `api/verify.py`:

- every hosted result is capped at Level 3 and `level5_ready` is false, under
  every supported profile;
- declared anchors are still fetched and reported; each reported anchor
  carries `hosted_verification: unverified`, and under 1.0.0 and 2.0.0
  `qualifies_for_level4` is false and `qualifying_anchor_count` is 0;
- a guide that declares `manifest-url` receives the info finding
  `anchor.hosted.unverified`; by Sam's 2026-11-12 choice it is not blocking,
  so the compact report reads `Hash pinned: no` and `Proceed?` follows the
  remaining blocking findings;
- Level 5 readiness findings, evaluated only for Level 4 results, are dropped
  with the level.

The existing `qualification_reason` value is left as the profile policy
computed it, because the released schemas fix that enum. A reason value for
hosted non-qualification belongs to a future profile, not this containment.

Unchanged: the local CLI, the in-process evaluator interface, frozen engines,
released profiles, schemas, fixtures, snapshots, `preserved-artifacts.json`,
and published guide, manifest and anchor bytes. Replay tests
(`test_dispatch_compatibility.py`, `test_strict_compatibility.py`) apply an
explicit SEC-015 delta to the frozen snapshots and assert how many results it
caps: eight legacy hosted results and none of the released 1.0.0 results. The
expected `anchor.hosted.unverified` finding is derived from whether each
replayed guide declares `manifest-url`, never from the response under test.

Known consequence: the hosted report for guidecheck.org's own guide drops from
Level 4 to Level 3. Public copy on the landing page, verify page, verifier
examples, `llms.txt`, README, operator guide and examples README now states the
Level 1 to 3 scope.

Regression and adversarial coverage, all with mocked fetches, in
`scripts/test_hosted_level4_containment.py` (8 tests, 110 subtests across all
eleven supported profiles):

| Route back to hosted Level 4 | Before (HEAD handler) | After |
|---|---|---|
| Foreign-domain DNS anchor (audit reproduction 1) | Level 4, all 11 profiles | Level 3 |
| Attacker-named registry package (reproduction 2) | Level 4, all 11 profiles | Level 3 |
| Attacker repository (reproduction 3) | Level 4 for 9 legacy profiles; already Level 3 under 1.0.0 and 2.0.0 | Level 3 |
| DNS, registry and repository anchors together | Level 4, all 11 profiles | Level 3 |
| Redirect that lands on the canonical host | Level 4, all 11 profiles | Level 3 |
| DNS anchor on the checked host itself | Level 4, all 11 profiles | Level 3, no blockers |
| Anchor fields placed in the manifest | Not fetched; Level 3 | Not fetched; Level 3 |
| Caller `required_profile_version` assertion | Level 4 in 3 of 33 cases; others 400 | Level 3 or 400 |

Local validation on 2026-11-12:

| Check | Result |
|---|---|
| New suite against the unmodified HEAD handler | 67 subtests reached Level 4; 2 errored on the missing finding; exit 1. No network. |
| New suite, patched | 8 tests passed. |
| `make test test-verify-ui`, Python 3.15.2 | Passed, including frozen report replays with the counted delta, preserved-artifact checks, hosted API, transparency-log and UI contract suites. |
| `make test`, Python 3.12.16 | Passed. Python 3.10 was not available locally. |
| `build_public_contracts.py`, `check_version_sync.py`, `validate_contracts.py` | Passed; `anchor.hosted.unverified` is registered in `finding-ids.md`. |
| `git diff --check` | Passed. No frozen evaluator, profile, schema, fixture, snapshot or published guide byte changed. |

Delivery on 2026-11-12, after Sam's go:

| Check | Result |
|---|---|
| Push | `0d749a3..1377fcc` to `main`. |
| Exact-commit CI on `1377fcc` | `test` (Python 3.10 and 3.12), `codeql` and `scorecard` passed. |
| Vercel production deployment | Completed for `1377fcc`. Deployed `/verify` bytes match `docs/verify/index.html`. |
| Production check, `https://guidecheck.org/.well-known/assistant-guide.txt` | HTTP 200; `achieved_level` 3; `level5_ready` false; findings `metadata.last-reviewed.age` and `anchor.hosted.unverified`, both info; both reported anchors `present-matches` with `hosted_verification: unverified`; compact report `Blocking findings: 0`, `Warnings: 0`, `Hash pinned: no`, `Proceed? yes`; guide SHA-256 `4b30202c...5df9e`, unchanged from the published bytes; new Level 1 to 3 limitation text served. |

The production check submitted only the site's own guide. No live malicious
probe ran.

## SEC-003 closure

Status: closed on 2026-12-04. Every hosted fetch runs in a supervised child
process under one 20-second outbound deadline shared by the request's fetches;
the parent stops and reaps the child when the deadline passes, which bounds
DNS resolution, TLS, headers and body reads. The local CLI and scanner keep the
in-process transport, which caps each socket phase by its own remaining budget.
Slices, evidence and platform constraints are in
[checkpoint 2](sec003-checkpoint2.md); delivery was PRs 25, 26 and 28.

Production check after PR 28 merged (`2a01bab`), live deployment
`dpl_29UDEQAq48qd1EgE4EoZYhCYKtrC`:

| Request | Result |
|---|---|
| Self-guide, 3 sequential and 3 concurrent | HTTP 200, Level 3, 0 blocking, guide SHA-256 `4b30202c...5df9e` unchanged; 1.09 to 2.10 s |
| `https://127.0.0.1/...` | HTTP 400 `blocked-target` |
| `https://no-such-host.invalid/...` | HTTP 400 `fetch-failed` with the worker's message, which only the supervised path returns |

Only the site's own guide and two non-routable targets were submitted. No live
malicious probe ran. Evidence: `out/security-sec003-close-2026-12-04/` (local).

Observation, not a finding: on the function runtime an unresolvable host is
reported as `fetch-failed`, not `dns-failed`, in both the earlier in-process
path and the worker; locally both report `dns-failed`. The fetch fails closed.

## SEC-014 closure

Status: closed on 2026-12-04. No new release control was needed: the guard
added on `main` in `80f0440` (2026-11-22, after `v2.0.0`, first exercised
by the `v2.1.0` tag) already meets the remediation. `scripts/check_release_ref.py` runs as the first check in the
release workflow's read-only `build` job, before `make test`, the archive builds
and any signing. It refuses the tag unless the name is exactly
`v<major>.<minor>.<patch>` (no missing `v`, pre-release or build suffix), equals
`GUIDECHECK_VERSION`, has matching `RELEASE_NOTES-<version>.md`, is an annotated
tag signed by a key in `.github/allowed_signers` read from `main`, points at the
commit being built, and that commit is on `main`. The `publish` job, which holds
the signing and write permissions, has `needs: build` and does not run when the
gate fails.

`scripts/test_release_ref_gate.py` covers each refusal with throwaway
repositories and keys. This closure adds one assertion: the gate reads the
version by pattern without importing the tagged tree, while the Makefile names
the archives from the imported value, so a test now requires the two reads to
agree and checks that forms the pattern cannot pin fail closed. That test runs
in `make test` inside the `build` job, before any archive is built. Evidence:
`out/security-sec014-2026-12-04/` (local). No tag was created and no workflow
file changed.

The stated limit is unchanged: the gate lives in the tagged tree, so an actor
able to push both a tag and a workflow change can remove it. Repository rules
and credential scoping cover that actor.

## SEC-007 closure

Status: fixed on `main` on 2026-12-04 and released in 2.1.0. The scanner's HTML comment, styled-element and tag-stripping paths
now use bounded tokenizers, and the zero-width joiner check finds visible
neighbors in one forward pass, so scan time grows linearly with input size.
Before the change, inputs of a few kilobytes could hold a scan for minutes.

Findings are unchanged: the tokenizers give the same results as the former
regexes on every tracked text file in the repository and on 150,000 generated
inputs, and the existing scanner tests and fixtures pass unchanged.
`scripts/test_scanner_complexity.py` holds each adversarial shape to a time
budget and pins the former matching behavior (first closer, retry after a
stray opener, whole-element consumption, case-insensitive close tags).
Evidence: `out/security-sec007-2026-12-04/` (local).

The selected direction to reduce the scanner to the deterministic byte check
(`INTENT.md`, 2026-11-11) would remove these pattern paths altogether; this fix
does not depend on it.

## SEC-008, SEC-009 and SEC-010 closure

Status: fixed on `main` on 2026-12-04 and released in 2.1.0. Earlier scanner hardening already read local files only up to the
2 MiB limit plus one byte, marked truncated and NUL-skipped surfaces in the
report, and counted them in `summary.surfaces_incomplete`, but the exit code
still reported success. Sam chose a distinct status on 2026-12-04: the
scanner now exits 3 (inconclusive) when nothing was found but a surface was
skipped, truncated or not followed. Findings still exit 1 and take
precedence; usage and fetch errors still exit 2; 0 now means every
discovered surface was read in full and nothing was found. This changes exit
status for incomplete scans, which callers that gate on 0 now see as a
failure.

Directory mode now inventories `llms.txt`, which URL mode already probed, and
a test holds every origin-probe file name to the directory inventory.
`scripts/test_scanner_hardening.py` covers each incomplete case, findings
outranking an incomplete surface, a complete clean scan and the new
inventory entry.

## SEC-011 and SEC-012 closure

Status: closed on 2026-12-04 after verification; no source change was needed.
Both were fixed by earlier hardening that predates this record's queue update.

SEC-011: one escaper (`printable_label`) covers surface names, notes, final
URLs and error text in the scanner's text output, while JSON keeps the raw
name under JSON escaping. `scripts/test_scanner_hardening.py` covers names
that carry newlines or escape sequences, remote final URLs and error text.

SEC-012: the hosted handler returns a structured `bad-request` for a body that
is not UTF-8 or not JSON, and `invalid-url` for a URL that cannot be parsed,
including inside the scheme refusal; a URL with userinfo is refused without
being echoed or logged. `scripts/test_hosted_request_containment.py` covers
these cases. Production at `db0ac54` returned both 400s on 2026-12-04.
Evidence: `out/security-sec011-012-2026-12-04/` (local). The local CLI's
handling of evaluator faults is a later finding and is not part of SEC-012.

## SEC-005, SEC-006 and SEC-013 mitigation

Status: closed for profile 2.0.0 on 2026-12-04, at Sam's direction to mitigate
every remaining finding except SEC-004. In each case the released 2.0.0
evaluator fell short of the 2.0.0 normative text, so the fix brings
`scripts/guidecheck_corrected.py` in line with that text rather than
changing the profile:

- SEC-005: verifier-conformance 2.0.0 makes unknown wrappers unresolved. An
  action that declares `code-executing`, whose command heads no
  classification table recognizes and none is an interpreter, now reports
  `action.exec-target-unresolved`. Recognized help and version forms are
  unchanged, and the public classification is unchanged.
- SEC-006: guide profile 2.0.0 allows redirection only in a `normal` action
  and only to a path inside the declared `cwd`. Targets are checked as text;
  a target outside `cwd`, one that cannot be resolved from the command text,
  a here document or process substitution, or a redirection without `cwd`
  reports `command.redirection-target`. Link containment stays a runtime
  concern.
- SEC-013: manifest schema 2.0.0 requires a non-empty `guide-path` and a
  semantic `guide-version`. Those and an https `immutable-release-url` are now
  checked; an invalid value reports `manifest.field-invalid` and the manifest
  is invalid. Release URL reachability is not fetched; that would spend the
  hosted fetch budget and is left to a future profile.

`scripts/test_corrected_audit_regressions.py` rebuilds each audit case from
the 2.0.0 fixtures; every case fails against the previous evaluator and
passes now, and the existing fixtures, replays and compatibility suites are
unchanged. The two new finding ids are registered in `finding-ids.md`.

Limits: legacy (0.7.1) and 1.0.0 evaluation is frozen and keeps the old
behavior; a guide that needs these checks declares 2.0.0. The draft profile
3.0.0 removes the SEC-005 and SEC-006 classes by construction. A guide that
declares 2.0.0 and relied on these gaps now scores lower, locally and on the
hosted verifier once deployed.

## SEC-004 closure

Status: fixed on `main` on 2026-12-04, at Sam's choice of exact-host
redirects. `safe_fetch` followed a redirect when the new host shared an
approximate registered domain with the first host, computed from the last
labels and a short list of multi-label suffixes. Tenants of a shared hosting
suffix such as `github.io` or `vercel.app` therefore looked like one site, and
the later SEC-025 noted that the comparison also ran on raw text, so IP
literals and non-ASCII labels could match by accident. No private-network
target was reachable this way; every hop is still re-resolved and checked.

A redirect now keeps the exact host, compared without regard to case or a
trailing dot, with one exception Sam approved: a host and its `www.` form, in
either direction, one step only. Any other redirect, including to another
subdomain of the same site, fails with the new error code
`cross-host-redirect`, which replaces `cross-domain-redirect`. The approximate
domain helper and its suffix list are removed from the fetch module. This
closes SEC-004 and SEC-025 without a public suffix list to maintain.

Compatibility: the hosted verifier and the scanner's URL mode now refuse a
guide served through a same-site redirect to another host; the author
publishes the guide at the URL it is verified from. Guide profile 2.0.0 asks
verifiers to block cross-registered-domain redirects and report other
cross-origin ones; blocking every cross-host redirect is stricter and stays
within it. The 3.0.0 draft's verifier-conformance now states the exact-host
rule. The frozen legacy verifier's separate domain helper, used only for
metadata warnings, is unchanged. Tests in `test_fetch_safety.py`,
`test_fetch_replay.py` and `test_fetch_loopback.py` cover the exact-host,
`www.`, shared-suffix and IP-literal cases; per-hop IP and DNS re-checks are
still exercised through the `www.` exception.

## Later audit findings fixed on 2026-12-27

At Sam's direction on 2026-12-27. These come from the 2026-11-11 and 2026-11-22
audits and ship in release 3.0.0. As with SEC-005, the 2.0.0 evaluator is
brought in line with the 2.0.0 text; legacy and 1.0.0 evaluation is unchanged,
and a 2.0.0 guide that relied on one of these gaps now scores lower.

- SEC-016, SEC-019, SEC-021: command checks read the command after shell quoting
  and prefixes are resolved. Quoted or escaped programs, a background `&`
  (including `&>`), `?`, bracket and brace globs, more filesystem programs with a
  missing or blank `cwd`, and mid-name or empty `egress` values are reported. An interpreter option outside a known set, an assignment
  that can load code and a known wrapper leave the target unresolved. The
  assignment, wrapper, interpreter and filesystem checks work by name and cannot
  be complete.
- SEC-015: closed as contained. No GuideCheck verifier awards Level 4. Awarding
  it again needs the signed-artifact design in `INTENT.md`, Format over tool,
  direction 3.
- SEC-017, SEC-035, SEC-042: the local CLI, the CLI contract and the hosted
  verifier block a guide evaluated under a profile older than 2.0.0 or below
  Level 3 unless the caller names another version or level, or passes
  `--allow-legacy` locally. The report's `Proceed?` line follows the same gate.
  This is a caller-layer change; evaluators and their findings are unchanged.
- SEC-018, SEC-047: every caller refuses a file over 8192 bytes before a legacy
  or 1.0.0 evaluator reads it. A 2.0.0 guide over 8192 bytes gets the size finding and the
  Level 1 checks only, and negations are located once per passage.
- SEC-020: a negation before a colon suppresses a finding only when it opens the
  clause.
- SEC-026, SEC-058, SEC-059: fetches use port 443 only, count headers and interim
  responses against one byte budget, and reject a body shorter than its
  `Content-Length`. The hosted verifier reports every connection failure as
  `fetch-failed` with one message; the specific code goes to the product log.
  Response time can still differ between causes.
- SEC-022, SEC-023: the scanner checks characters only and its output, help and
  documentation say so. Comment, CSS and wording detection are removed.
- SEC-029, SEC-050: the scanner reports variation selectors, fillers and long
  joiner runs, decodes strings in JSON and YAML front matter, reads more
  instruction file names in directory mode and lists those names in its help.
- SEC-032: direct reversals of the verification instruction are blocking under
  2.0.0 (`verification-instruction.contradicted`). Accepted limit: wording checks
  match listed phrases and cannot show that a guide has no misleading text.
- SEC-041: numbered or joined near-misses of a fence, worded ones above action
  fields, and labelled commands outside an exact action block are blocking.
- SEC-043, SEC-044, SEC-048, SEC-049: deprecated status is reported with its
  replacement; a blank or malformed manifest hash or byte count is blocking;
  guide text in the report is bounded and printable; metadata URLs reject user
  information, whitespace, backslashes and invalid ports or hostnames, and in
  local evaluation one that cannot be parsed is a finding instead of a failure.
  The hosted verifier can still refuse such a guide without a report.
- SEC-053: adopter-facing documents state the default gate, the Level 3 cap, the
  unverified anchors, the scanner's limits and that DNSSEC is not checked.
- SEC-056: an HTML page served in place of the requested file, or a probe that
  ends at another path, makes a scan with no findings inconclusive.

An independent review of the change on the same day found further bypasses and
ordinary guides that were wrongly blocked. Its examples are now tests.
`scripts/test_corrected_audit_regressions.py`, `test_scanner_channels.py`,
`test_fetch_replay.py` and `test_fetch_loopback.py` cover each case, with
ordinary inputs that must stay accepted.

## Remediation queue state

Every finding from the 2026-10-26 audit, SEC-001 to SEC-014, is now closed or,
for SEC-005, SEC-006 and SEC-013, closed for profile 2.0.0 with frozen
legacy and 1.0.0 behavior recorded above. SEC-014, the stated precondition
for any future release tag, is closed; the release-ref gate must stay in the
`build` job ahead of any build or signing step. This record names a finding
from the later audits when it is resolved.

Governance observations, DNS-parser ambiguity, in-memory abuse controls, and
optional response-header hardening remain separate follow-up in the original
audit and roadmap. Provider configuration was not re-audited in this tranche.
Supported transparency-log adapters still need log identity, independence,
append-only evidence, and guide-entry binding before that channel can qualify.

## Queue ownership and authority

The processed 2026-10-26 security handoff is replaced by this durable record and
the current roadmap. The unrelated 2026-10-23 sponsors handoff landed on
2026-11-24 (`a632505`). Sam settled the owning entity on 2026-12-27: Snap
Synapse owns GuideCheck and holds its copyright.

SEC-002 delivery and later SEC-003 proof/candidate work are separate tranches.
Sam authorized the reviewed candidate and private extraction, status reconciliation,
commits/pushes, exact-commit CI checks and inactive deployment verification. Between
2026-11-25 and 2026-12-04 Sam separately authorized the Linux proof runner, a
throwaway Vercel capability project (since deleted), each SEC-003 slice, its
pushes and PRs, and worker activation. Tagging/releases, DNS/registry mutations
and provider-setting changes remain outside these tranches. Prior fixture publication
authority was consumed by that completed work. Preserve frozen evaluators, normative profiles, schemas,
snapshots, guide/manifest/anchor bytes, and the published npm fixture version.
