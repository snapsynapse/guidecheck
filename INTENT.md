# INTENT

Status: Authoritative for the GuideCheck standard.
Project status: Active (repostatus.org), as of 2026-12-10.
Scope: Standards-level strategy for this component. GuideCheck is owned by Snap Synapse. Strategy for the PAICE portfolio lives in the PAICE Foundation INTENT and wins for questions about that portfolio; this document wins for standard-level questions.

## What this standard is

GuideCheck defines the Human-Verifiable Assistant Guide profile for `assistant-guide.txt`: a constrained plain-text artifact for assistant-facing install, implementation, remediation, migration, and operational instructions. It is a trust boundary protocol for agent instruction surfaces. It exists to close one specific trust gap. A human may believe they are approving the operational guidance they can see, while an assistant ingests additional instructions hidden or transformed by a presentation layer.

The standard makes the instruction surface visible, bounded, and practical to review before an assistant acts on it. It preserves review integrity by helping ensure the instructions humans approve are the same instructions agents execute. It does not make instructions safe.

## Inspectable installation and standards integration

Sam clarified the direction on 2026-09-22: enable human trust in agents through software installation that is entirely inspectable by design. Removing prompt injection and related attacks from that scoped activity is the intended endpoint, not a delivered guarantee. Current guide checks do not establish that a runtime executes only approved instructions, verifies invoked script bytes, or enforces the declared environment and egress.

The intended destination is integration into a suitable larger standard. Permanent standalone identity is not the objective. The [OWASP crosswalk](docs/owasp-crosswalk.md) and [ACS integration note](docs/acs-integration.md) identify an advisory integration path; neither establishes an implemented adapter, external acceptance, or a Level 5 claim. The existing maintenance and readiness gates still apply. Integration should preserve portable guide artifacts, independent verification and human approval without making ACS or any hosted service a conformance dependency.

## Why it exists

AI-assisted setup guidance is increasingly consumed by tool-using assistants with real blast radius. The surfaces that carry that guidance, including HTML, rendered Markdown, PDFs, and copied terminal output, can hide content from the human while feeding it to the model. No existing convention solves this. `llms.txt` points assistants at documentation but defines no safety profile. `robots.txt` and `security.txt` are single-purpose and carry no assistant-executable instructions. The gap is real and the consequences are operational, not cosmetic: delegated authority can be diverted into credential exposure, destructive commands, malicious dependency installation, disabled safeguards, or unreviewed tool and agent delegation.

## Design invariants

These are the non-negotiable commitments of the standard. Changing any of them is a major-version decision and requires explicit reconsideration of the threat model.

1. Conformance is not safety. The standard verifies form, structure, and selected provenance signals. It never asserts that a guide is safe, that a publisher is benevolent, or that an assistant may skip human review. Every level, every document, every tool surface restates this.
2. Human-verifiable means actually reviewable. The 8 KiB size cap, the ASCII byte profile, and the one-artifact bounded-task scope exist so that a human can read the entire instruction surface in one sitting. Any change that lets a guide exceed what a human will actually read breaks the standard's purpose.
3. ASCII-only at Level 2 and above. Non-ASCII content is interpreted by an assistant that may not respect field boundaries. The defense against homoglyph, bidi, and invisibility attacks is to allow no such bytes anywhere in the file. This position is final, not provisional.
4. No chained guides. A guide never instructs an assistant to fetch and follow another guide. Silent transitive trust is the attack. Integrity fetches that verify the identity of the current artifact are permitted; instruction fetches that import new directives are not.
5. No central registry, no oracle. The standard is evaluable from the artifact plus its cross-channel anchors. It does not depend on a central list, and it does not let any verifier or hosted checker become a root of trust.
6. The human stays in the control loop. The standard constrains what a guide can ask and what a conformant runtime will enforce. It never removes the human's reading, judgment, and approval.

## Scope boundaries

In scope: the artifact format, the byte profile, the action model, the conformance ladder, the provenance model, the verifier conformance profile, and the runtime contract at Level 5.

Out of scope, and documented as such in spec section 27 and the threat register: publisher and supply-chain compromise, assistant runtimes that ignore the standard, human review error, social engineering through conforming prose, and environment-dependent command behavior. The standard is one layer in a defense stack. It is not the stack.

The standard does not replace sandboxing, least privilege, code signing, package manager trust policy, vulnerability scanning, or human approval. It is designed to be combined with them.

## Conformance philosophy

The conformance ladder is additive and honest. Each level states exactly what it has checked and what it has not. Level 4 adds verifiable provenance but not a safety claim. Level 5 is explicitly a guide-plus-runtime claim, not a guide-only claim, because runtime behavior cannot be asserted by a file.

A conformant verifier is a testable implementation claim. The fixture suite is the conformance target. GuideCheck publishes a primary verifier at https://guidecheck.org/verify for usability but never presents it as the only authoritative verifier. Anyone may build a conformant verifier; the fixture suite is how independent implementations stay in agreement.

## Level 5 ownership

Decided 2026-06-09: GuideCheck owns the Level 5 runtime conformance profile, including the runtime fixture suite and the scenario-driven evaluator. They are deliverables of this standard, not design notes handed to runtime vendors. The work is gated by `docs/pre-level-5-readiness.md`: the Level 5 documents stay design drafts and no runtime conformance claim is made until the runtime fixture suite and evaluator profile exist and pass the same contract discipline as the guide-file suite. `docs/level-5-implementation-plan.md` is the sequencing plan for that work. Owning the evaluator does not create an oracle; like the guide-file verifier, the runtime evaluator is a reference implementation against a published fixture suite that anyone may reimplement.

## Admission criteria for changes

A proposed change is admitted only if it satisfies all of the following.

1. It does not weaken a design invariant without an explicit, documented threat-model justification reviewed by a maintainer with security ownership.
2. It keeps `spec.md` and `verifier-conformance.md` in agreement. The two documents are versioned together and must not drift.
3. It updates the affected schemas, examples, and fixtures in the same change.
4. It records a `CHANGELOG.md` entry and, for normative changes, follows the SemVer rules in `CONTRIBUTING.md`.
5. It does not introduce a central registry, an oracle, a single point of trust, or a dependency on one hosted service.
6. It does not expand the artifact past what a human will review in one sitting.

A change that adds an optional field or a compatible verifier check is a minor version. A change that removes a field, tightens a constraint, or invalidates previously conforming guides or verifiers is a major version.

## Recalibration gates

The following decisions are settled for v0.2 but are explicitly open to revision when a stated condition is met. Until the condition is met, the decision stands and is not relitigated.

- 8 KiB size cap. Revisit only if field data from real adopters shows the cap is forcing decomposition in cases where bundling is the safer pattern. Relaxing a cap is easy; tightening one after adoption is hard, so the default is to hold.
- ASCII-only byte profile. Revisit only if Unicode security tooling and assistant-runtime field-boundary enforcement both mature significantly. The bar is high and deliberate.
- Signature and transparency-log as RECOMMENDED, not REQUIRED, at Level 4. Revisit when code-signing infrastructure is common enough across adopters that a higher provenance tier requiring it would not exclude the long tail.
- No controlled Unicode mode. Tied to the ASCII-only gate above.
- No central registry. Revisit only as a federated, advisory, non-endorsing index, and only if adoption demand is demonstrated. Never as a centralized authority.

## Open questions

Tracked in `roadmap.md` under Future profile directions. The live items are a possible higher provenance tier requiring signature and transparency-log evidence, Level 5 runtime attestation, and a canonical approval receipt. None of these block v0.2. The 2026-05-21 review resolved the prior open-question lists; see `roadmap.md` under Resolved in the 0.1.0 review.

The canonical approval receipt (opened 2026-07-31, detail in `roadmap.md`) is the one with a live design fork rather than a deferred yes/no. Level 5 already mandates the binding and the log, but the session approval ledger is a required field set with no canonical serialization, so an approval cannot be recomputed, signed, or carried across a trust boundary. Level 4 gives guide provenance; the receipt would give execution provenance. The fork to resolve first is whether requesting identity is a field inside the record or the signer over it, because the encoding depends on the answer, and the two choices are different trust models: a field is publisher-asserted metadata a verifier cannot check, a signature makes identity the thing that authenticates the record. Sequenced after Level 5 fixture-suite design under the `docs/pre-level-5-readiness.md` gate, so the format ships with conformance tests rather than as a bare schema.

## Ownership and the PAICE portfolio

GuideCheck is owned and maintained by Snap Synapse. Sam reassigned it from the PAICE portfolio on 2026-11-28 and it stays active. It keeps the posture it shared with the open-spec components there: vendor-neutral, portable, security and interoperability as baseline. The verifier at https://guidecheck.org/verify is the standard's own conformance checker, not a commercial gate.

## Versioning and authority

The current release version is 3.0.0, a software release; the latest released
profile is 2.0.0, declared in `profiles/2.0.0/`. Profile
1.0.0 remains a supported prior profile and is tracked in
`CHANGELOG.md`. Root normative documents preserve the legacy contract; the
self-guide declares 2.0.0. `scripts/check_version_sync.py` asserts
release, engine, and self-guide identities. `spec.md` and
`verifier-conformance.md` are normative.
`design-rationale.md` and `threat-register.md` are explanatory and must stay
consistent with the normative documents. `archive/` is historical and is not
edited.

## Corrected content checks

Decided by Sam on 2026-09-07: preserve frozen legacy reports and add an explicitly selected corrected evaluation path. The September 7 detector review reproduced negation false positives, affirmative-instruction false negatives, and unpinned script-dispatch gaps. These are maintenance of existing content-check obligations, not authority to silently alter a published evaluation contract.

Existing supported profile behavior, findings, levels, report identity, and exit semantics remain frozen. Decided by Sam on 2026-12-04: the 2.0.0 corrected evaluator is not frozen against its own profile text. Where the code allowed what released profile 2.0.0 forbids (SEC-005, SEC-006, SEC-013), release 2.1.0 brings the code in line with the text; legacy and 1.0.0 evaluation stay frozen. Decided by Sam on 2026-12-27: the freeze covers evaluators and released contracts, not what the verifiers accept by default. From software release 3.0.0 the callers around the evaluators (the local CLI and the hosted handler) block a guide evaluated under an older profile or below Level 3, and a caller opts out by name or with `--allow-legacy`. A file over the size limit is always refused, and the unreleased draft profile runs only when a caller names it. This replaces the 2026-09-07 position that exit semantics stay fixed; the frozen evaluators, their findings and their levels are unchanged. The corrected path has explicit 2.0.0 selection and `corrected-content-1` policy identity, as defined in `docs/corrected-content-policy-2026-09-07.md`. This does not revise the strict 1.0.0 policy, which reuses legacy content checks. Delivery evidence is recorded separately from release metadata.

Sam also decided on 2026-09-07 that an unresolved execution target blocks Level 3 acceptance on the corrected path. The guide must establish the effective target and satisfy the applicable pinning contract. A declared hash alone cannot resolve an unidentified target. This requirement does not change any released legacy or 1.0.0 evaluation.

## Maintenance and demand gate

The June 9 disposition parked new product investment while maintaining existing
adoption commitments. Its revisit triggers were ten external AI Posture
declarations or Obligation First bindings, a validity-badge decision, or a paying
counterparty requesting conformance checking. This does not change GuideCheck's
standard scope or authorize a cross-standard certification product. The September
5 session implements existing bounded-execution obligations as maintenance.

Decided by Sam on 2026-11-22: his selection of active development on 2026-11-13
supersedes the June 9 parking of new investment. The revisit triggers above are
kept as a record of the earlier disposition and no longer gate work.

## Format over tool

Decided by Sam on 2026-11-11, after a second local security audit and a review
of the 2026 landscape of instruction-file scanners, signing tools and sandboxes:
GuideCheck defines checkable formats and requirements, and stops maintaining
tooling where a format can be cited and the check delegated. The directions
below are selected for design work. None is a released change. Released
profiles, frozen evaluators, schemas, fixtures and the published self-guide stay
as they are until a new profile is explicitly selected.

1. Scanner scope. `guidecheck scan` reduces to the deterministic byte check: the
   Level 2 allowlist applied to existing instruction files. Pattern and
   heuristic detection of hidden-instruction channels is left to other tools,
   which scanner output may point to without endorsing. A classifier, if one is
   used, runs after the byte check, is advisory, never determines a level, and
   is specified by interface so that no vendor becomes a dependency.
2. Level 3 restricted command grammar. A new opt-in profile (working identity
   3.0.0, policy `restricted-argv-1`) replaces denylist command checks with an
   allowlist grammar: argv-only commands over a fixed character set. Sam assigned
   the draft's open design questions to the build session and answered them on
   2026-11-22. The answers are carried by the draft profile text in
   `profiles/3.0.0/`, which is unreleased.
3. Level 4 as a signed-artifact requirement. Level 4 moves toward requiring a
   standard signature bundle over the guide hash with a named signer, with
   verification delegated to existing verifiers and the result stated relative
   to a trust policy. This exercises the recalibration gate on signature and
   transparency-log evidence. Before any profile change it must be reconciled
   with invariant 5 and admission criterion 5: the requirement has to be
   satisfiable without one hosted service or a single root of trust.
   Interoperability of third-party bundles with standard verifiers is
   unconfirmed.
4. Hosted verifier. Kept, as a usability surface for Levels 1 to 3.

Sequence selected by Sam: a security containment tranche first, then the Level 3
build, then promotion planning. Direction 3 has no implementation
scheduled.

Direction 1 was carried out on 2026-12-27 at Sam's direction, in software release
3.0.0. The scanner checks characters only: it reports code points that
have no visible form, counts other characters outside ASCII without reporting
them, and no longer looks for HTML comments, hidden CSS or wording.

Decided by Sam on 2026-11-22: direction 2 is maintenance of the existing Level 3
obligation, delivered as an opt-in profile as the September 7 corrected-content
work was. The Level 3 command rules of the released profiles work from lists and
cannot be complete against a hostile author, and improving that is upkeep of what Level 3 already claims.

Decided by Sam on 2026-11-24, for the 3.0.0 draft: the fail-closed choices
from the independent conformance review stand as implemented (an action that
declares `env` is opaque; the `curl` shapes carry `-q`; the read-only `git`
shapes stay listed with repository git configuration stated as residual risk),
and the session's registry contents stand as committed. The hosted verifier
keeps refusing draft profile 3.0.0 until a release decision. Release of that
profile and migration of any guide are not started.

Level 5 ownership is unchanged. The landscape review found no runtime that meets
the Level 5 requirements; the missing piece is a guide-aware driver, not a
sandbox. That is an input to Level 5 fixture design, not a new commitment.

## Changelog

- 2026-12-30: GuideCheck's own guide moved from the legacy 0.7.1 profile to 2.0.0, so it meets the default gate every other guide must meet. It claims Level 3; the Level 4 manifest is retired until a verifier awards that level.
- 2026-12-27: Sam accepted a major software version, 3.0.0, that blocks older profiles, unchecked commands and oversized files by default, reduces the scanner to a character check, and closes the remaining audit findings with fixes or stated limits. Public records name a finding when it is resolved. No GuideCheck verifier awards Level 4, and bringing it back needs a new design (direction 3), not a change to the hosted handler.
- 2026-11-22: Sam classified the restricted command grammar profile as maintenance of the Level 3 obligation and recorded that active development, selected 2026-11-13, supersedes the June 9 parking. He answered the design questions for profile 3.0.0; the draft text is in `profiles/3.0.0/`. Released behavior is unchanged.
- 2026-11-11: Sam selected format over tool: scanner reduced to the deterministic byte check, a Level 3 restricted command grammar as an opt-in profile, Level 4 as a signed-artifact requirement with delegated verification, and the hosted verifier kept for Levels 1 to 3. Directions only; released behavior is unchanged. Sequence: security containment, Level 3 build, promotion planning.
- 2026-10-03: Carry the September 22 owner direction into component strategy: inspectable installation, an explicitly incomplete attack-prevention objective, and eventual standards integration. Preserve released behavior and existing investment/readiness gates.
- 2026-09-07: Sam selected blocking unresolved execution targets for Level 3 on the opt-in corrected path; released evaluations remain frozen.
- 2026-09-07: Sam selected preservation of frozen legacy reports with opt-in corrected content checks. Recorded the decision and remaining selector/version design scope; evaluator and published profiles remain unchanged.
- 2026-09-05: Sam approved the version-aware anchor proposal with legacy compatibility required. The local 1.0.0 candidate excludes repository-file evidence from independent qualification, while the dispatcher preserves supported legacy evaluations and published self-guide bytes. Release and deployment remain separate. See `docs/anchor-policy-compatibility.md` and `docs/anchor-dispatch-validation.md`.

- 2026-07-31: Opened the canonical approval receipt as a live open question, prompted by an external question about binding approval to the exact executing action. Detail in `roadmap.md`; the identity fork (field in the record versus signer over it) is the first thing to resolve, gated behind Level 5 fixture-suite design.
- 2026-07-21: Released profile 0.7.1 with verifier false-positive fixes for wrapped verification instructions and CLI `eval` result prose, expanded parser regressions, refreshed hosted-verifier copy, and adoption guidance derived from the Harnessie field report.
- 2026-06-09: Recorded the Level 5 ownership decision (GuideCheck owns the runtime fixture suite and evaluator, gated by pre-level-5 readiness). Updated version status to 0.6.0 released and noted the version-sync check. Backfilled missing entries: the version line had been bumped through 0.2.0 to 0.6.0 without changelog entries.
- 2026-05-21: Initial INTENT for the GuideCheck standard, drafted alongside the v0.1.0 bootstrap.
