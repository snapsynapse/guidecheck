# SEC-003 checkpoint 2: local worker candidate

Scope: worker candidate and private synchronous transport extraction after
re-reviewing the corrected checkpoint-1 proof. No activation, release, or profile
change. Commit, CI and inactive deployment identity are separate delivery checks.
Review base: `96c648e`. The reviewed candidate remains inactive; delivery is
recorded in git history separately from activation and SEC-003 closure.

## Checkpoint 1 re-review

All three proof findings are resolved: deadline expiry after result validation
is rejected, cleanup failures do not skip independent recovery/pipe closure,
and ready/result frame schemas and PIDs are checked. The eight regressions
passed again on Python 3.12.16 and 3.15.2. The retained 196-check proof receipts
and corrected source hashes match. No new finding in that focused re-review.

Detailed local evidence remains in
`out/security-sec003-worker-proof-2026-11-08/`; the original review baseline
and its earlier receipts are preserved there as well.

## Candidate implemented

`scripts/guidecheck_fetch_worker.py` provides an experimental `supervised_fetch`
entrypoint. A fixed isolated child runs the existing synchronous transport.
The API and scanner still call their original `safe_fetch` path; this candidate
does not mitigate the deployed SEC-003 path yet.

- One absolute deadline covers admission, process startup, nonblocking request
  writes, response reads, child completion, and result validation. A caller can
  shorten the existing 12-second local budget. Late results are rejected.
- The parent caps input at 64 KiB and output at 2 MiB, using nonblocking pipe I/O.
  The output cap accommodates base64 for the 256 KiB body plus bounded metadata;
  decoded bodies remain capped at 256 KiB. These are candidate IPC resource
  limits, not changes to normative profiles or anchored artifacts.
- Ready/result frames bind to the child PID. Results validate status, body,
  headers, redirect structure/count and TLS-result type. The parent owns error
  messages; child diagnostics and tracebacks are not relayed.
- A warm parent supervisor admits at most two child processes. Cancellation
  attempts terminate, then kill/reap, with 50 ms and 500 ms cleanup grace values.
  Incomplete cleanup retains admission until explicit recovery. These candidate
  settings still need target-runtime validation.
- No shell or guide command is executed. URLs travel through bounded stdin,
  not argv. The child environment carries PATH and optional SSL_CERT_FILE/DIR;
  it does not copy arbitrary parent credentials or diagnostic settings.
- The isolated child bootstraps only its fixed module's sibling directory,
  allowing the packaged module to import the transport outside the checkout.
- The candidate is POSIX-only and fails closed on unsupported platforms. Active
  public callers are unchanged, including their existing platform behavior.

## Local validation

- Nineteen worker/boundary tests pass on Python 3.12 and 3.15, including binary data,
  profile/Accept forwarding, 60 KiB request writes, protocol/body limits, deadline
  expiry during validation, shared admission, cancellation, and cleanup faults.
- The checkpoint-2 cancellation review finding is fixed: incomplete cleanup
  preserves a propagating caller exception while retaining resources/admission
  for recovery. A regression proves KeyboardInterrupt identity, reaping,
  retained admission, pipe recovery and subsequent success.
- Test-only fixed child fixtures drive the actual transport into blocked DNS,
  TLS/connect, write, headers, body and real HTTPResponse chunk-parser stages.
  Each stage writes a temporary marker before blocking, so timeout assertions
  cannot pass merely because interpreter startup was slow. No external DNS or
  network requests are made; these remain controlled operation surrogates.
- Full Python/UI gates pass on Python 3.12, including compatibility replays and
  preserved-artifact checks. Focused worker gates also run on Python 3.15.
- Installed-wheel tests pass outside the checkout: the isolated candidate worker
  imports correctly and rejects a plaintext scheme with a sanitized error.
  Existing profile, CLI and scanner consumer checks pass. The wheel was built
  and installed only in a temporary test environment; it was not published.
- The pushed `dd15e8b` candidate passed Linux CI on Python 3.10 and 3.12, plus
  CodeQL and Scorecard. This is evidence for that candidate; subsequent extraction
  CI is recorded separately. The standalone checkpoint-1 proof has not run on Linux.

## Private transport extraction

The reviewed inactive candidate was committed and pushed as `dd15e8b`. The
subsequent extraction was implemented and locally validated against that baseline.

- Public `safe_fetch` keeps its original synchronous signature and delegates to
  `_fetch_in_process`. The extracted transport body matches the previous body's
  AST; socket timeouts, redirect ordering and all network policies are unchanged.
- The default worker calls `_fetch_in_process` directly, removing its dependency
  on public `safe_fetch` before any later supervisor integration. Active API and
  scanner callers still use the public synchronous path.
- Five new regressions prove argument/result forwarding, original FetchError
  identity, unchanged synchronous interface without spawning, private child
  binding when public fetch is poisoned, and sanitized private error categories.
  They failed before extraction; all nineteen tests pass afterward. Full Python
  3.12/UI and temporary installed-wheel gates also pass on this extraction.
- Only the explicit transport digest expectation changed. The historical
  preserved-artifacts record and evaluator/profile/guide bytes remain intact.

## Platform validation (2026-11-25)

Both checks ran against `main` at `5cfbe63`, with the fetch module and worker
hashes recorded in the handoff of 2026-11-24. Neither changed tracked source.

Linux standalone proof. Sam chose disposable `python:3.10-slim` and
`python:3.12-slim` containers on a local Colima VM (Linux 6.8, aarch64), with
networking disabled and the repository mounted read-only. On Python 3.10.22 and
3.12.16 the unmodified checkpoint-1 proof passed 196 of 196 checks, reaped 67
children with a peak of 2, and kept parent descriptors at 4 and threads flat.
The eight review regressions and the nineteen worker tests also passed. Ready
p95 was 12.3 ms (3.10) and 13.1 ms (3.12); SIGTERM resistance escalated to
SIGKILL at about 305 ms against a 250 ms budget. Evidence:
`out/security-sec003-linux-proof-2026-11-25/`.

Vercel feasibility. Sam scoped a throwaway Vercel project, separate from the
guidecheck project, holding only a fixed-mode probe, the worker, the fetch
module and the checkpoint-1 proof. The function runtime was Python 3.12.16 on
x86_64 Amazon Linux with 2 vCPUs, 1024 open files and 1024 processes. The proof
passed 196 of 196 checks there, with ready p95 of 23.8 ms. `supervised_fetch`
fetched the published self-guide with valid TLS, rejected an expired deadline
in about 3 ms, and held the two-child cap under four parallel fetches. Handler
descriptors, threads and child processes returned to baseline after each
request; each child cost about 29 MB resident memory. Evidence:
`out/security-sec003-vercel-probe-2026-11-25/`.

Outcome: a supervised child process is feasible on the current runtime, so the
design stands. Three platform facts constrain the integration slices:

- A request held past `maxDuration` ends with a platform 504 at about 30.7 s
  and no GuideCheck report; the handler process restarts and its children are
  removed. The proposed 30-second outbound budget leaves no margin under that
  limit and needs a smaller value.
- Warm instances reuse the handler process. A child that is not reaped within
  its request keeps running into later requests, and supervisor state carries
  over between them.
- Concurrent requests run in the same handler process, so the module-level
  admission cap is shared across concurrent hosted requests, and admission
  waits consume each request's deadline.

The throwaway project is to be deleted by Sam; the Vercel CLI does not accept
an agent's approval for project deletion.

## Remaining implementation and validation

1. Done on 2026-11-25; see "Platform validation". Linux Python 3.10/3.12 CI
   coverage for the 19 worker tests remains in place.
2. Active public-fetch wiring remains a separate slice after platform validation.
   Preserve direct private transport binding in the child and prevent recursive
   supervision when introducing any public supervisor interface. The optional
   caller `deadline` keyword moved forward into slice 5 by Sam's choice on
   2026-12-04; supervision and worker activation stay in this slice.
3. Slice 3, 2026-11-25: each transport phase starts with a socket timeout
   capped by the time left, parser exceptions map to the existing
   `read-failed` code, and real loopback TLS tests cover status, headers,
   body, chunks, trailers, redirects, certificate checks and stalls. Per-phase
   caps do not bound DNS or a slowly sending peer; the supervised worker
   remains the absolute bound. Evidence: `out/security-sec003-slice3-2026-11-25/`.
4. Slice 5, 2026-12-04: hosted shared budget.
   - `safe_fetch` takes an optional keyword-only `deadline`, an absolute
     `time.monotonic()` value. The transport stops at the earlier of it and
     its own 12-second limit. A missing deadline leaves behavior unchanged;
     a non-finite or non-numeric one is refused as `timeout` before
     connecting. The call stays synchronous and the worker stays inactive.
   - `HostedFetchContext` sets one deadline when it is created and passes it
     to every fetch. Once it has passed, no new fetch starts and the context
     raises the existing `fetch-budget-exhausted` error, which the manifest,
     anchor, variation and DNS paths already report. The seven-fetch cap and
     the cache keys (URL, profile, Accept) are unchanged; cached results are
     still served after the deadline.
   - `HOSTED_OUTBOUND_BUDGET` is 20 seconds. Handler work outside fetches
     measured about 3 ms (p95 3.1 ms) locally, including a maximum-size
     guide, and the platform stops the function at about 30.7 seconds. The
     remaining 10 seconds cover platform overhead and DNS resolution, which
     the in-process transport cannot bound.
   - The `TypeError` fallback retries are gone, so a fault inside a fetcher
     is no longer retried as a different request. Tests adapt narrow fakes
     through an explicit `adapt_fetcher` helper.
   - Evidence: `out/security-sec003-slice5-2026-12-04/`.
   Preserve SEC-002 unread redirect cleanup, SSRF, TLS validation, frozen
   reports and guide/manifest/anchor bytes in later slices.
5. Slice 4, 2026-12-04: worker activation for the hosted path.
   - `api/verify.py` fetches through `supervised_fetch`, passing the shared
     20-second deadline. The parent stops and reaps a child when the deadline
     passes, so DNS resolution and a slowly sending peer are now bounded for
     hosted requests. The local CLI and scanner keep the in-process transport.
   - The child still calls the private in-process transport, never public
     `safe_fetch`, so supervision cannot recurse.
   - `WORKER_CAPACITY` is 4. Concurrent requests share one handler process on
     Vercel, so the cap is shared; four children cost about 120 MB.
   - Tests run a real child against an IP-literal loopback target, refused
     inside the child as `blocked-target` without network traffic, and check
     that a spent budget spawns nothing.
   - Evidence: `out/security-sec003-slice4-2026-12-05/`.

SEC-003 closed on 2026-12-04 after slice 4 was deployed and verified in
production; see `maintenance.md`. No Level 5 runtime claim is made. The audit stays
untracked and the sponsors handoff is unchanged.
