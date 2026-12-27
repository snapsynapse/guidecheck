# GuideCheck Evals

The local eval suite has no third-party dependencies. It imports the primary
verifier engine from `scripts/guidecheck_verify.py` (it is not a second
implementation) and runs it against both the static fixture corpus and
generated edge cases derived from the profile.

## Quick run
```text
make eval
```

Direct script invocation is also supported:
```text
python3 scripts/eval_guidecheck.py
python3 scripts/eval_profile_2_0_0.py
python3 scripts/check_accepted_guides.py
```

Run the complete local test set with:
```text
make test
```

## Status

The eval runner is not the normative verifier. It is a regression harness
for this repository and a reference map for verifier authors. It covers:

- valid Level 1/2 and Level 3 local-file guides, plus Level 4-capable guides
  (local-file mode confirms their evidence is consistent but caps at Level 3)
- byte-profile failures
- disallowed constructs
- compact verification instruction checks
- metadata parsing and URL checks
- required Level 3 section checks
- action block parsing and approval gates
- command, cwd, env, and egress checks
- prohibited chaining and encoded-execution patterns
- manifest hash, byte-count mismatch, missing-anchor, and anchor-divergence checks
- the local-file Level 3 cap with `level4.requires-fetch` on Level 4-capable guides
- local public-fetch safety scenarios for HTTP, SSRF, TLS, and redirects

The authoritative conformance target remains the fixture suite described in
`fixtures/README.md` and `verifier-conformance.md`.

## What the eval runner checks

The runner has three inputs:

- static fixture directories under `fixtures/`
- generated local-file guide mutations derived from the valid Level 3 fixture
- generated public-fetch scenarios that model URL, TLS, redirect, and SSRF risks

Additional Makefile targets check the reference verifier fixture contract,
fixture and verifier-output structure, hosted API behavior with stubbed fetches,
repository guide artifact byte profiles, and deterministic fetch replay cases
for redirects, response size limits, headers, and content variation.

The static fixture checks assert the normalized `expected.json` contract:

- achieved level
- blocking finding ids
- required warning ids
- guide hash and byte count where present
- Level 5 readiness

The generated local-file cases are intentionally broader than the starter
fixture corpus. They check edge cases that should eventually become static
fixtures, but are kept generated for now so the repository can move quickly
without hundreds of copied guide files.

The generated public-fetch cases do not perform network access. They model
fetch safety decisions, including HTTP rejection, localhost and private-IP
blocking, cloud metadata address blocking, TLS failure, and cross-domain
redirect findings.

## Profile 2.0.0 evals

`scripts/eval_profile_2_0_0.py` holds two cases for every finding id the 2.0.0
evaluator can emit: one that must raise it, and a near miss that must not and
that has no error. The list of ids is read from the evaluator's source, so a
new finding without a pair fails `make eval`. One pair per id shows that a
finding exists and has a limit. It does not show that every form is caught.

`evals/accepted-2.0.0.json` lists guides, everyday commands and prose with the
exact level and findings each one gets, read by
`scripts/check_accepted_guides.py`. A change that starts blocking ordinary
text, or stops reporting something, fails until the list is edited on purpose.
Some honest entries are recorded as blocked. That is a record of current
behavior, not a claim that it is right. No listed command is run.

## Fuzz test

`make test-fuzz` runs 1200 generated cases through the 2.0.0 evaluator and the
scanner, and fails on an exception or on more than 3 CPU seconds for one input.
Cases are fixed by seed and number, and a failure prints the command that
repeats it. Runs on one process per CPU.

## Normative boundaries

Use the eval runner to catch regressions in this repository. Do not cite
`scripts/eval_guidecheck.py` as the standard. Normative requirements live in:

- `spec.md`
- `verifier-conformance.md`
- `schemas/`
- static fixtures under `fixtures/`

When the script and the normative documents disagree, update the script or
open a standards issue. Do not silently reinterpret the standard through the
script.

## Promotion path

Generated eval cases should be promoted into static fixtures when:

- a finding id becomes part of verifier conformance expectations
- an edge case is security-critical enough to be a hard conformance gate
- a verifier implementation needs a stable corpus file for interoperability
- the generated mutation is too subtle to remain embedded in script code

Promotion means creating a fixture directory with `guide.txt`, optional
`manifest.txt`, optional `anchors/` evidence files, and `expected.json`, then
updating `fixtures/README.md` and `finding-ids.md` in the same change.

## Maintenance rules

Changes to any of the following should run `make eval`:

- guide profile rules
- verifier profile rules
- schemas
- examples
- fixtures
- finding ids
- `assistant-guide.txt`

If an eval expectation changes, document why in the commit message or PR
description. For normative changes, update `CHANGELOG.md` as required by
`CONTRIBUTING.md`.
