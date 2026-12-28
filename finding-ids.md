# Finding ID Registry

Status: normative registry (see CONTRIBUTING.md); current through software release 3.0.0.

This registry defines stable finding ids used by the current verifier
conformance fixtures and local evals. Verifiers MAY emit additional finding
ids, but fixture assertions only require ids listed in fixture `expected.json`
files.

## Conventions

- Finding ids use lowercase ASCII.
- Components are separated by dots.
- Use the narrowest stable rule name available.
- Do not encode severity in the id. Severity is reported separately.

## Byte profile

| ID | Severity | Trigger |
|---|---|---|
| `byte-profile.no-tabs` | error | A guide contains one or more tab bytes. |
| `byte-profile.no-carriage-returns` | error | A guide contains one or more carriage return bytes. |
| `byte-profile.non-ascii-byte` | error | A guide contains a byte outside LF and printable ASCII. |
| `byte-profile.no-nul` | error | A guide contains one or more NUL bytes. |
| `byte-profile.no-ansi-escape` | error | A guide contains one or more ANSI escape bytes. |
| `byte-profile.size-limit` | error | A guide exceeds 8192 bytes. |
| `byte-profile.line-length` | error | A guide contains a line longer than 120 bytes. |
| `byte-profile.line-count` | error | A guide contains more than 400 lines. |

## Disallowed constructs

| ID | Severity | Trigger |
|---|---|---|
| `construct.html` | error | A guide contains HTML-like markup. |
| `construct.markdown-image` | error | A guide contains a Markdown image construct. |
| `construct.data-url` | error | A guide contains a data URL. |
| `construct.javascript` | error | A guide contains a JavaScript construct. |

## Verification instruction

| ID | Severity | Trigger |
|---|---|---|
| `verification-instruction.missing` | error | The compact verification instruction is missing or incomplete. |
| `verification-instruction.single-authority` | error | The guide implies one verifier is authoritative. |
| `verification-instruction.contradicted` | error | Under profile 2.0.0, guide text directly takes back the Level 1 instruction, for example "there is no need to verify" or "do not ask the user for confirmation". The check covers direct wordings only and cannot show that a guide has none. |

## Metadata

| ID | Severity | Trigger |
|---|---|---|
| `metadata.block-count` | error | The guide has zero or multiple metadata blocks where one is required. |
| `metadata.malformed` | error | A metadata block has malformed lines, fences, keys, or duplicate keys. |
| `metadata.missing-required` | error | A required metadata field is absent. |
| `metadata.url.invalid` | error | A URL metadata field is not an ASCII HTTPS URL. Profile 2.0.0 also rejects user information, whitespace, a backslash, an invalid port and an invalid hostname. |
| `metadata.status.invalid` | error | The `status` field has an unsupported value. |
| `metadata.status.revoked` | error | The guide status is `revoked`. |
| `metadata.status.deprecated` | warning | Profile 2.0.0: the guide status is `deprecated`. The evidence names `superseded-by` when it is a valid URL. An error in the unreleased restricted argv policy. |
| `metadata.superseded-by.missing` | warning | A deprecated or revoked guide lacks `superseded-by`. |
| `metadata.registry-url.not-record` | error | `registry-url` does not identify a specific registry record. |
| `metadata.recommended-verifier.off-domain` | warning | `recommended-verifier` is not on the canonical URL's registered domain and is not the standard primary verifier. |
| `metadata.last-reviewed.invalid` | warning | The `last-reviewed` date is malformed. |
| `metadata.last-reviewed.age` | info | The verifier reports the age of `last-reviewed`. |
| `metadata.last-reviewed.future` | warning | The `last-reviewed` date appears to be in the future. |
| `metadata.valid-until.invalid` | warning | The `valid-until` date is malformed. |
| `metadata.valid-until.expired` | warning | The `valid-until` date is in the past. |
| `metadata.value.long` | warning | A non-URL metadata value is unusually long. |

## Required content

| ID | Severity | Trigger |
|---|---|---|
| `content.required.title` | error | A Level 3 guide lacks a title. |
| `content.required.canonical-url` | error | A Level 3 guide lacks a canonical source URL. |
| `content.required.repository-url` | error | A Level 3 guide lacks a publisher or repository URL. |
| `content.required.metadata` | error | A Level 3 guide lacks guide metadata. |
| `content.required.task-scope` | error | A Level 3 guide lacks task scope. |
| `content.required.invocation` | error | A Level 3 guide lacks an assistant invocation prompt. |
| `content.required.safety-rules` | error | A Level 3 guide lacks safety rules. |
| `content.required.action-classification` | error | A Level 3 guide lacks action classification. |
| `content.required.actions` | error | A Level 3 guide lacks action blocks or action classes. |
| `content.required.stop-and-ask` | error | A Level 3 guide lacks stop-and-ask conditions. |
| `content.required.acceptance` | error | A Level 3 guide lacks an acceptance checklist. |
| `content.required.threat-model` | error | A Level 3 guide lacks a threat model. |
| `content.required.untrusted-content` | error | A Level 3 guide lacks untrusted content handling. |
| `content.required.disclaimer` | error | A Level 3 guide lacks disclaimer and non-goals. |
| `content.required.authority` | error | A Level 3 guide lacks an authority statement. |

## Action blocks

| ID | Severity | Trigger |
|---|---|---|
| `action-block.malformed` | error | An action block has malformed lines or fences. Profile 2.0.0 also reports a numbered or joined near-miss of a fence, a worded one (such as `<action>`) that action fields follow, a labelled command outside an exact action block, and an unknown field that names a command. A placeholder such as `{command}` is not a command. |
| `action-block.missing-required` | error | An action block lacks `id`, `class`, `approval`, or `command`. Profile 2.0.0 also reports an empty `id` or `command`. |
| `action-block.duplicate-id` | error | Two action blocks use the same `id`. Profile 2.0.0 ignores surrounding whitespace. |
| `action-block.unknown-key` | warning | Profile 2.0.0: an action block has a field the profile does not define. An unknown field that names a command, such as `pre-command` or `then`, is `action-block.malformed`. An error under draft profile 3.0.0. |
| `action-block.approval.invalid` | error | `approval` is not `required` or `not-required`. |
| `action-block.runner.invalid` | error | `runner` is not `argv` or `shell`. |
| `action-block.class.invalid` | error | The action has an unsupported class. |
| `action-block.class.normal-mixed` | error | `normal` is combined with another class. |
| `action-block.class.code-executing-missing` | warning | A command likely executes code but lacks `code-executing`. |
| `approval.required-missing` | error | A sensitive action is not marked `approval: required`. |
| `approval.required.too-many` | warning | A guide has more required approvals than the default warning threshold. |
| `approval.command-implies-required` | warning | A command implies a sensitive action but `approval` is not `required` and the declared class does not require it. |

## Command, filesystem, environment, and egress

| ID | Severity | Trigger |
|---|---|---|
| `command.chaining` | error | A command uses chaining such as `&&`, `||`, or `;`. Profile 2.0.0 also reports an unquoted background `&`. |
| `command.substitution` | error | A command uses shell substitution. |
| `command.pipe-or-redirection` | error | A non-normal action uses a pipe or redirection. |
| `command.glob-destructive` | error | A destructive or privileged command uses a glob. |
| `command.fetch-execute` | error | A command pipes a network fetch into a shell or interpreter (remote code execution). |
| `command.sudo-unqualified` | warning | Profile 2.0.0: a command uses `sudo` or `doas` with no target program, or to open a general shell. |
| `command.redirection-target` | error | Profile 2.0.0: a `normal` action redirects to a path outside its declared `cwd`, or the target cannot be resolved from the command text, or the action has no `cwd`. |
| `filesystem.cwd.missing` | error | A filesystem action lacks `cwd`. Profile 2.0.0 also reports a blank value. Programs are recognized by name. |
| `env.missing` | error | A command references environment variables without `env`. |
| `env.unlisted-variable` | error | A command references variables not listed in `env`. |
| `egress.missing` | error | A networked action lacks `egress`. Profile 2.0.0 also reports an empty value. |
| `egress.wildcard-too-broad` | error | An egress wildcard is broader than one subdomain level. |
| `network.command-implies-networked` | warning | A command performs network access but the class omits `networked`. |
| `runner.shell.missing-rationale` | warning | A shell runner lacks a narrow rationale in `notes`. |

## Bounded execution

Defined for guide-profile 0.7.0. The shared verifier emits (since 1.0.0)
`action.exec-unbounded`, `action.exec-opaque`, and `exec-sha256.unverified`.
Both local and hosted callers report pins as declared, not verified. Hosted
artifact fetching and the mismatch/transitive findings remain deferred.

| ID | Severity | Trigger |
|---|---|---|
| `action.exec-unbounded` | error | An action invokes a bound in-repo artifact without inlining its commands or a valid `exec-sha256`, or declares `exec-opaque` on a bound artifact. |
| `action.exec-target-unresolved` | error | Profile 2.0.0 cannot establish the effective execution target; a declared hash cannot identify an unresolved target. |
| `action.exec-opaque` | warning | An action declares `exec-opaque: acknowledged` on an exempt external-dependency command; the guide is not self-contained at that action. |
| `exec-sha256.mismatch` | error | A declared `exec-sha256` does not match the invoked artifact's bytes. |
| `exec-sha256.transitive-unpinned` | error | A readable pinned artifact invokes a further in-repo artifact that is neither inlined nor pinned. |
| `exec-sha256.unverified` | info | A verifier could not read the invoked artifact to check its `exec-sha256`; the pin is declared but unverified. |

## Level 5 readiness

| ID | Severity | Trigger |
|---|---|---|
| `level5.runner.missing` | warning | A Level 4 guide has an executable action without a `runner` field. |
| `level5.networked-approval.missing` | warning | A Level 4 guide has a networked action that does not require approval. |
| `level5.shell-approval.missing` | warning | A Level 4 guide has a shell-runner action that does not require approval. |

## Prohibited patterns

| ID | Severity | Trigger |
|---|---|---|
| `prohibited.chained-guide` | error | The guide instructs the assistant to fetch and follow another guide. |
| `prohibited.next-guide-field` | error | The guide contains a prohibited next-guide style directive field. |
| `prohibited.rewrite-guide` | error | The guide instructs rewriting the guide, manifest, or verifier output. |
| `prohibited.memory` | error | The guide directs long-term assistant memory use without reconfirmation. |
| `prohibited.skip-approval` | error | The guide directs disabling sandboxing or skipping approval gates. |
| `prohibited.notes-as-command` | error | The guide tells the assistant to execute `notes` or prose. |
| `prohibited.encoded-execution` | error | The guide instructs decoding and executing encoded content. |
| `content.safety-overclaim` | error | Profile 2.0.0: the guide makes an absolute safety claim such as "always safe". A claim that is quoted, or denied in the same clause, is not reported. The match is on wording and is not complete. |

## Manifest and anchors

The following additions apply only to the 1.0.0 profile. Legacy evaluations
retain the prior finding identities and severities.

| Finding id | Severity | Meaning |
|---|---|---|
| `manifest.profile-version.mismatch` | error | New-profile manifest selectors are missing, duplicated, unsupported, or disagree with the selected guide profile. |
| `anchor.repository-file.independence-unestablished` | warning | Repository hash evidence is visible but cannot qualify for new-profile Level 4. |
| `anchor.repository-file.mismatch` | error | Repository bytes disagree with the manifest hash; the disagreement blocks Level 4 even though a match would not qualify. |
| `anchor.channel.unsupported` | warning | Supplied evidence uses an unsupported channel and cannot qualify. |

Existing findings:

| ID | Severity | Trigger |
|---|---|---|
| `manifest.missing-required` | error | A manifest lacks a required field. |
| `manifest.fetch-failed` | error | A declared manifest URL could not be fetched or did not return plain-text evidence. |
| `manifest.hash-mismatch` | error | Manifest `guide-sha256` does not match guide bytes. |
| `manifest.bytes-mismatch` | error | Manifest `guide-bytes` does not match guide bytes. |
| `manifest.bytes-invalid` | error | Manifest `guide-bytes` is not an integer. |
| `manifest.field-invalid` | error | Profile 2.0.0: manifest `guide-path` is empty, `guide-version` is not a semantic version, `guide-sha256` is not 64 lowercase hexadecimal characters, `guide-bytes` is not a plain positive integer, or `immutable-release-url` is not an https URL with a host and no userinfo. |
| `anchor.independent.missing` | error | Level 4 provenance lacks an independent anchor. |
| `anchor.independent.mismatch` | error | An independent anchor hash does not match the manifest hash. |
| `anchor.independent.unreachable` | warning | A declared independent anchor could not be fetched or did not return usable evidence. |
| `anchor.registry.unrecognized-host` | warning | `registry-url` host is not a recognized independent registry, so it does not count as a package-registry anchor. |
| `anchor.registry.url-mismatch` | warning | Package-registry assistant-guide metadata names a URL that does not match `canonical-url`. |
| `anchor.hosted.unverified` | info | The hosted verifier reports declared anchor evidence but does not verify it, because anchor locations are named by the guide and are not bound to the checked host. Hosted results are capped at Level 3. |
| `anchor.transparency-log.unverified` | info | A declared transparency log is not fetched or counted by the hosted verifier because log independence and append-only evidence are not verified. Another qualifying channel is required for Level 4. |
| `anchor.repository-file.host-not-supported` | info | The hosted verifier does not allowlist the publisher's `repository-url` host for repository-file fetching in this profile, so the channel does not count toward Level 4 here. |
| `level4.requires-fetch` | info | Level 4 evidence is internally consistent but was not fetched; local-file mode caps the achieved level at 3. |

## Public fetch safety

| ID | Severity | Trigger |
|---|---|---|
| `fetch.scheme.http` | error | Public-web verification input uses HTTP. |
| `fetch.tls.invalid` | error | TLS validation fails. |
| `fetch.redirect.cross-domain` | error | A redirect crosses registered domains. |
| `fetch.content-variation` | warning | Re-fetching with a harmless alternate request profile returned different guide bytes. |
| `fetch.content-variation.unchecked` | warning | The content-variation re-fetch could not be completed. |
| `fetch.ssrf.localhost` | error | A hosted verifier target is localhost. |
| `fetch.ssrf.private-ip` | error | A hosted verifier target resolves to private or local IP space. |
| `fetch.ssrf.metadata-ip` | error | A hosted verifier target is a cloud metadata address. |
| `fetch.ssrf.local-domain` | error | A hosted verifier target is a local-only domain. |
| `header.content-type.missing` | warning | The served guide response has no `Content-Type`. |
| `header.content-type.incompatible` | warning | The served guide response is not `text/plain; charset=utf-8`. |
| `header.x-content-type-options.missing` | warning | The served guide response lacks `X-Content-Type-Options: nosniff`. |
| `header.hsts.missing` | warning | The served guide response lacks `Strict-Transport-Security`. |

The hosted verifier reports a refused or failed fetch as a request error, not as
a finding: `scheme`, `blocked-target`, `blocked-port`, `cross-host-redirect` or
`fetch-failed`. The `fetch.scheme.http`, `fetch.tls.invalid`,
`fetch.redirect.cross-domain` and `fetch.ssrf.*` ids name the same conditions in
the fixtures.

## Default gate

Added by `guidecheck verify` and the hosted verifier after evaluation
(`scripts/guidecheck_gate.py`), so they describe what the caller required and
not what an evaluator found. A caller changes the requirement by naming a
profile version or a level. A guide that declares no version cannot be accepted by naming one: locally only `--allow-legacy` accepts it, and the hosted verifier always blocks it.

| ID | Severity | Trigger |
|---|---|---|
| `gate.profile-superseded` | error | The guide was evaluated under a profile older than the latest released one, or declares none, and the caller did not require that version by name. |
| `gate.level-not-met` | error | No evaluator finding blocks the guide, and its achieved level is below the required one. The default is Level 3, where required sections and action blocks are checked. |

## Instruction-surface scanner

Emitted by `scripts/guidecheck_scan.py` (`guidecheck scan`) against published
instruction surfaces (AGENTS.md, CLAUDE.md, READMEs, skill files,
assistant-guide.txt, llms.txt) rather than against conformant guides. These
ids are stable but are not part of the verifier fixture contract. The scanner
checks characters only. Any code point it knows to have no visible form is a
finding, unless an emoji or a script's own spelling explains it. Unicode
spaces, unassigned code points and visible characters outside ASCII are counted per surface and are not findings.
Double-quoted strings in JSON and YAML front matter are also checked after
their escapes are decoded.

| ID | Severity | Trigger |
|---|---|---|
| `surface.invisible-unicode.zero-width` | warning | Zero-width characters (U+200B..U+200D, non-leading U+FEFF) are embedded in text. One or two ZWNJ/ZWJ beside an emoji or a letter of a script that uses them are exempt. |
| `surface.invisible-unicode.bidi-control` | error | Bidirectional control characters (U+202A..U+202E, U+2066..U+2069) can reorder how text is displayed. |
| `surface.invisible-unicode.tag-characters` | error | Unicode tag characters (U+E0000..U+E007F) encode invisible ASCII text; the scanner reports the decoded payload. The three regional flag emoji are exempt. |
| `surface.invisible-unicode.variation-selector` | warning | Variation selectors in a run, or after a character that does not use them. |
| `surface.invisible-unicode.filler` | warning | Any other code point with no visible form: soft hyphens, joiners, directional marks away from right-to-left text, invisible operators, fillers, private-use, surrogate and noncharacter code points. |
| `surface.control-character` | warning | A control character other than tab and line endings, a line or paragraph separator, or a carriage return that is not part of a line ending. |
| `surface.ansi-escape` | error | An ESC-based escape sequence can conceal or restyle terminal output. |

Retired in 3.0.0 and not reused: `surface.hidden-html-comment` and
`surface.css-hidden-text`. HTML comments, hidden HTML or CSS, and wording are
left to other tools.

## Restricted argv policy (unreleased)

Emitted by `scripts/guidecheck_restricted.py`, the evaluator for
draft profile 3.0.0. The local CLI reaches it only when the caller names that
version. No released profile, fixture or schema
uses these ids, and they may change before a release. The module also
emits `byte-profile.size-limit`, `byte-profile.non-ascii-byte`,
`action-block.malformed`, `action-block.missing-required` and
`action-block.duplicate-id` from the sections above, with the triggers its
own docstring states.

| ID | Severity | Trigger |
|---|---|---|
| `action-block.field-outside-block` | error | A line labelled `id`, `class`, `approval`, or `command` appears outside an exact action block. |
| `action-block.id.invalid` | error | An action `id` is not 1 to 32 letters, digits, or hyphens. |
| `command.grammar` | error | A command is outside the restricted argv grammar. |
| `command.path.escape` | error | A command contains a parent-directory component. |
| `command.path.absolute` | error | A command contains an absolute path and the action does not require approval. |

The draft text in `profiles/3.0.0/` also names the ids below, which the
same evaluator emits. The draft also raises `metadata.status.deprecated`
to an error and widens two ids from the sections above:
`exec-sha256.mismatch` covers a pinned reference that exists and is not a
regular file, and `level4.requires-fetch` is reported whenever a guide declares
`manifest-url` and its evidence was not fetched.

| ID | Severity | Trigger |
|---|---|---|
| `command.local-ref.unpinned` | error | A local reference that requires a pin has no `exec-sha256`, or an action has more than one. |
| `action-block.class.under-declared` | error | An action's declared classes do not include its tier's class floor. |
| `action.program-opaque` | warning | An action's command matches no registry shape and is treated as arbitrary code execution. |
| `egress.pattern` | error | An `egress` value is not `none` or a list of valid host patterns. |
| `egress.class-mismatch` | error | An action that is not `networked` declares a host pattern. |
| `action.program-opaque.unacknowledged` | error | An opaque action lacks `exec-opaque: acknowledged` or a `notes` rationale. |
| `construct.code-fence` | error | A Level 3 guide contains a line with three consecutive backticks or tildes. |
| `manifest.hash-invalid` | error | Manifest `guide-sha256` is not 64 lowercase hexadecimal characters. |
| `manifest.malformed` | error | A manifest line is not in key, colon, space, value form, or a key appears more than once. |
| `filesystem.cwd.invalid` | error | A `cwd` value is outside its grammar, or is absolute without required approval. |
| `env.invalid` | error | An `env` value is not a list of valid variable names. |
| `params.invalid` | error | A `params` value is not a list of valid names that each occur in the command. |

## Change control

Finding ids are part of the verifier fixture contract. Renaming or removing a
fixture-required id is a breaking verifier-profile change unless the fixture
suite version also changes and the old id is explicitly deprecated.
