"""
GuideCheck hosted verifier API.

POST /api/verify with { "url": "https://..." }. The function resolves the
target, fetches it over the public web with SSRF protections, classifies the
outcome, and for a real guide artifact runs the GuideCheck Level 1-3 checks.
Declared Level 4 evidence is fetched and reported, but not verified.

A bare origin (no path) is resolved to the standard guide location at
/.well-known/assistant-guide.txt, so a user can paste a site URL and still
get a useful answer.

Outcomes (HTTP 200, body carries "outcome"):
- evaluated    a plain-text guide was fetched and checked
- not-found    the target returned a non-200 status
- not-a-guide  the target returned an HTML page, not a plain-text guide

Genuine failures (bad request, https/SSRF rejection, DNS, timeout, rate
limit) return HTTP 4xx with an {"error": ...} body.

This hosted verifier evaluates Levels 1 through 3 and always returns a
hosted_limitations field. Check logic is
shared with the local reference verifier via
scripts/guidecheck_verify.evaluate_guide.
"""

from __future__ import annotations

import hashlib
import ipaddress
import json
import os
import sys
import time
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler
from urllib.parse import urlsplit, urlunsplit

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_SCRIPTS = os.path.join(_ROOT, "scripts")
if _SCRIPTS not in sys.path:
    sys.path.insert(0, _SCRIPTS)

import guidecheck_verify as gv  # noqa: E402
from guidecheck_profiles import ProfileError, select_profile  # noqa: E402
from guidecheck_strict import decorate_report  # noqa: E402
from guidecheck_corrected import decorate_report as decorate_corrected_report  # noqa: E402
from guidecheck_constants import (  # noqa: E402
    GUIDECHECK_VERSION,
    HOSTED_VERIFIER_NAME,
    LEGACY_ENGINE_VERSION,
    STANDARD_PRIMARY_VERIFIER,
)
from guidecheck_fetch import FetchError, variation_request_profile  # noqa: E402
from guidecheck_gate import apply_gate  # noqa: E402
from guidecheck_fetch_worker import supervised_fetch  # noqa: E402
from guidecheck_hosted_anchors import (  # noqa: E402
    DOH_ACCEPT,
    derive_dns_txt_query_url,
    derive_repository_file_url,
    parse_doh_txt_response,
    select_dns_txt_record,
)


HOSTED_NAME = HOSTED_VERIFIER_NAME
HOSTED_VERSION = LEGACY_ENGINE_VERSION
WELL_KNOWN_PATH = "/.well-known/assistant-guide.txt"
MAX_REQUEST_BODY = 4096
MAX_OUTBOUND_FETCHES = 7
# One outbound-I/O budget shared by every fetch in a request (SEC-003). The
# function is stopped at maxDuration (30 s in vercel.json, about 30.7 s observed
# on 2026-11-25); handler work outside fetches measured about 3 ms. 20 s leaves
# about 10 s for platform overhead and for DNS resolution, which the
# in-process transport cannot bound.
HOSTED_OUTBOUND_BUDGET = 20.0

# Every hosted fetch runs in a supervised child process (SEC-003). The parent
# enforces the shared deadline and kills the child when it passes, which also
# bounds DNS resolution and a slowly sending peer. The local CLI and scanner
# keep the in-process transport. Tests replace this name, not the import.
hosted_fetch = supervised_fetch
# Every supported profile caps a guide at 8192 bytes. A larger file cannot
# conform, and the content checks are not linear in input size, so the hosted
# path refuses it before any evaluator runs instead of reporting on it.
MAX_GUIDE_BYTES = 8192
MAX_REPORTED_HEADER_CHARS = 200
MAX_REPORTED_URL_CHARS = 2048
_MEDIA_TYPE_CHARS = frozenset("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789!#$&^_.+-")
ANALYTICS_EVENT = "guidecheck_verify"
HOSTED_LIMITATIONS = [
    "This verifier evaluates Levels 1 through 3. It does not award Level 4.",
    "Declared package-registry, DNS TXT (resolved via DNS-over-HTTPS), and repository-file anchors are fetched and reported as unverified evidence: their locations are named by the guide itself and are not bound to the checked host, so they do not count toward Level 4. The repository-file allowlist is currently scoped to github.com; transparency-log and signed security.txt anchors are not fetched. Transparency-log independence and append-only evidence are not verified.",
    "DNS TXT lookups use cloudflare-dns.com as the DoH resolver; DNSSEC status is not checked, reported or relied on.",
    "Hosted verification uses a seven-fetch per-request budget across guide, variation, manifest, and anchor fetches.",
    "Level 5 runtime conformance is not evaluated.",
]

# Best-effort per-IP rate limit. Serverless instances are ephemeral, so this
# only constrains a warm instance; it is a first line, not the whole control.
_RATE_WINDOW = 60.0
_RATE_MAX = 12
# Upper bound on distinct client keys held by one warm instance. Without it a
# caller that varies its address grows the table for as long as the instance
# lives.
_RATE_MAX_KEYS = 4096
_rate_hits: dict[str, list[float]] = {}

AGENT_CHOICES = {
    "unspecified": ("unspecified", "unspecified"),
    "chatgpt": ("openai", "chatgpt"),
    "codex": ("openai", "codex"),
    "claude": ("anthropic", "claude"),
    "gemini": ("google", "gemini"),
    "cursor": ("cursor", "cursor"),
    "copilot": ("github", "copilot"),
    "local": ("local", "local"),
    "other": ("other", "other"),
}


class HostedFetchContext:
    """Per-request fetch budget, shared outbound deadline and exact fetch cache.

    The fetcher must accept `request_profile`, `accept_override` and keyword
    `deadline`, as `supervised_fetch` and `safe_fetch` do. Every fetch receives the same absolute
    deadline, so the request's outbound I/O ends within `budget` seconds of
    the context's creation, apart from what the transport cannot bound.
    """

    def __init__(
        self,
        fetcher=supervised_fetch,
        max_fetches: int = MAX_OUTBOUND_FETCHES,
        budget: float = HOSTED_OUTBOUND_BUDGET,
        clock=time.monotonic,
    ) -> None:
        self.fetcher = fetcher
        self.max_fetches = max_fetches
        self.clock = clock
        self.deadline = clock() + budget
        self.cache = {}
        self.evidence = {}
        self.outbound_fetches = 0

    def fetch(self, url: str, request_profile: str = "default", accept_override: str | None = None):
        key = (url, request_profile, accept_override)
        if key in self.cache:
            return self.cache[key]
        if self.outbound_fetches >= self.max_fetches or self.clock() >= self.deadline:
            raise FetchError("fetch-budget-exhausted", "the verification fetch budget was exhausted")
        self.outbound_fetches += 1
        fetched = self.fetcher(
            url,
            request_profile=request_profile,
            accept_override=accept_override,
            deadline=self.deadline,
        )
        self.cache[key] = fetched
        return fetched


def _printable(value: object, limit: int) -> str:
    """Reduce text from a remote server to printable ASCII of bounded length.

    Response headers and redirect targets are written by the checked server.
    They are reported, never trusted, and must not be able to add lines or
    control sequences to a report that a person or an assistant reads.
    """
    text = value if isinstance(value, str) else str(value)
    return "".join(ch if " " <= ch <= "~" else "?" for ch in text)[:limit]


def _reported_headers(fetched) -> dict[str, str]:
    return {
        _printable(key, MAX_REPORTED_HEADER_CHARS).lower(): _printable(value, MAX_REPORTED_HEADER_CHARS)
        for key, value in (fetched.headers or {}).items()
    }


def _reported_redirects(redirects) -> list:
    reported = []
    for hop in redirects or []:
        if isinstance(hop, dict):
            hop = {
                key: _printable(value, MAX_REPORTED_URL_CHARS) if isinstance(value, str) else value
                for key, value in hop.items()
            }
        reported.append(hop)
    return reported


def _media_type(content_type: str) -> str:
    """Return the bare media type of a Content-Type value, or 'unknown'."""
    candidate = content_type.split(";", 1)[0].strip()
    kind, slash, subtype = candidate.partition("/")
    if slash and kind and subtype and len(candidate) <= 80 and set(candidate) <= _MEDIA_TYPE_CHARS | {"/"} and "/" not in subtype:
        return candidate
    return "unknown"


def _is_json_request(content_type: str | None) -> bool:
    """True only for a Content-Type whose media type is application/json."""
    if not content_type:
        return False
    return content_type.split(";", 1)[0].strip().lower() == "application/json"


def _foreign_origin(origin: str | None, hosts: list[str | None]) -> bool:
    """True when a browser says the request came from another site.

    Browsers attach Origin to cross-site POSTs. A request without it is not a
    cross-site browser request and is left alone; one whose Origin names a
    host other than the one being served is refused. Comparison is against
    the host the request was addressed to, so previews and self-hosted copies
    work without a configured list.
    """
    if not origin:
        return False
    try:
        origin_host = (urlsplit(origin).netloc or "").lower()
    except ValueError:
        return True
    served = {host.strip().lower() for host in hosts if host and host.strip()}
    return not origin_host or origin_host not in served


def submitted_url_problem(url: str) -> str | None:
    """Return why a submitted URL is refused, or None when it is acceptable.

    The submitted string is echoed into the report, so it is held to what a
    report line can safely carry: visible ASCII only, no fragment, no
    userinfo, no backslash, and a host that parses. The fetch layer re-parses
    the URL and silently drops tabs, newlines and the fragment, which would
    otherwise let the echoed string differ from the URL that was fetched.
    """
    if any(not ("!" <= ch <= "~") for ch in url):
        return "the guide URL must contain only visible ASCII characters, with no spaces or line breaks"
    if "\\" in url:
        return "the guide URL must not contain a backslash"
    if "#" in url:
        return "the guide URL must not contain a fragment"
    try:
        parts = urlsplit(url)
        host = parts.hostname
        parts.port  # raises ValueError for a malformed or out-of-range port
    except ValueError:
        return "the guide URL could not be parsed"
    if not host:
        return "the guide URL has no host"
    if "@" in parts.netloc:
        return "the guide URL must not contain a user name or password"
    return None


def _rate_key(client_ip: str) -> str:
    """Reduce a reported client address to the unit that is rate limited.

    One IPv6 subscriber normally holds a whole /64 and can pick a new address
    in it for every request, so IPv6 clients are limited per /64. Text that is
    not an address shares a single bucket instead of minting a key per value.
    """
    try:
        address = ipaddress.ip_address(client_ip.strip())
    except ValueError:
        return "unparseable"
    if isinstance(address, ipaddress.IPv6Address):
        mapped = address.ipv4_mapped
        if mapped is not None:
            return str(mapped)
        return str(ipaddress.ip_network((address, 64), strict=False))
    return str(address)


def _rate_ok(client_ip: str) -> bool:
    key = _rate_key(client_ip)
    now = time.monotonic()
    hits = [t for t in _rate_hits.pop(key, []) if now - t < _RATE_WINDOW]
    allowed = len(hits) < _RATE_MAX
    if allowed:
        hits.append(now)
    # Re-insert so the table stays ordered by most recent activity.
    _rate_hits[key] = hits
    if len(_rate_hits) > _RATE_MAX_KEYS:
        for stale in [k for k, seen in _rate_hits.items() if not seen or now - seen[-1] >= _RATE_WINDOW]:
            del _rate_hits[stale]
        while len(_rate_hits) > _RATE_MAX_KEYS:
            del _rate_hits[next(iter(_rate_hits))]
    return allowed


def _day(now: datetime) -> str:
    return now.date().isoformat()


def _duration_bucket(ms: int) -> str:
    if ms < 500:
        return "under-500ms"
    if ms < 1000:
        return "500ms-1s"
    if ms < 3000:
        return "1-3s"
    if ms < 10000:
        return "3-10s"
    if ms < 30000:
        return "10-30s"
    return "over-30s"


def _target_info(url: str | None) -> dict:
    if not url:
        return {
            "target_host": "unknown",
            "target_path_kind": "unknown",
            "target_scheme": "unknown",
        }
    try:
        parts = urlsplit(url)
        hostname = parts.hostname
    except ValueError:
        return {
            "target_host": "unknown",
            "target_path_kind": "unknown",
            "target_scheme": "unknown",
        }
    path = parts.path or "/"
    if path == WELL_KNOWN_PATH:
        path_kind = "well-known"
    elif path in ("", "/"):
        path_kind = "root"
    else:
        path_kind = "custom"
    host = (hostname or "unknown").lower()
    if host.startswith("www."):
        host = host[4:]
    return {
        "target_host": host,
        "target_path_kind": path_kind,
        "target_scheme": parts.scheme or "unknown",
    }


def _requested_level_problem(payload: dict) -> bool:
    """A level that is present and is not 1 to 4. Falling back to the default
    would answer a stricter question than the caller asked, or a looser one."""
    return payload.get("requested_level") is not None and _requested_level(payload) is None


def _requested_level(payload: dict) -> int | None:
    raw_level = payload.get("requested_level")
    valid = isinstance(raw_level, int) and not isinstance(raw_level, bool) and raw_level in (1, 2, 3, 4)
    return raw_level if valid else None


def _analytics_context(payload: dict | None) -> dict:
    if not isinstance(payload, dict):
        payload = {}
    raw_agent = payload.get("agent")
    agent_key = raw_agent if isinstance(raw_agent, str) else "unspecified"
    agent_key = agent_key.strip().lower()
    if agent_key not in AGENT_CHOICES:
        agent_key = "unspecified"
    provider, family = AGENT_CHOICES[agent_key]

    return {
        "agent_provider": provider,
        "agent_model_family": family,
        "requested_level": _requested_level(payload),
    }


def _failure_category(outcome: str, findings: list[gv.Finding] | None = None, error_code: str | None = None) -> str:
    if error_code:
        if error_code in {"scheme", "bad-request", "invalid-url", "origin-not-allowed", "unsupported-media-type"}:
            return "request_invalid"
        if error_code == "evaluation-failed":
            return "evaluation_failed"
        if error_code == "rate-limited":
            return "rate_limited"
        return "fetch_failed"
    if outcome == "not-found":
        return "not_found"
    if outcome == "not-a-guide":
        return "not_plain_text"
    if outcome != "evaluated":
        return outcome
    blocker_ids = [f.id for f in findings or [] if f.severity == "error"]
    if not blocker_ids:
        return "none"
    if all(fid.startswith("gate.") for fid in blocker_ids):
        return "below_requested_level" if "gate.level-not-met" in blocker_ids else "profile_superseded"
    if any(fid.startswith("byte-profile.") or fid.startswith("construct.") for fid in blocker_ids):
        return "byte_profile"
    if any(fid.startswith("metadata.") for fid in blocker_ids):
        return "metadata"
    if any(fid.startswith("action.") for fid in blocker_ids):
        return "actions"
    if any(fid.startswith("content.") for fid in blocker_ids):
        return "required_content"
    if any(fid.startswith("manifest.") or fid.startswith("anchor.") for fid in blocker_ids):
        return "provenance"
    return "other_blocking_findings"


def _log_product_event(
    *,
    now: datetime,
    started: float,
    status: int,
    outcome: str,
    payload: dict | None = None,
    checked_url: str | None = None,
    auto_resolved: bool | None = None,
    achieved_level: int | None = None,
    findings: list[gv.Finding] | None = None,
    error_code: str | None = None,
) -> None:
    payload_context = _analytics_context(payload)
    event = {
        "event": ANALYTICS_EVENT,
        "day": _day(now),
        "route": "/api/verify",
        "status": status,
        "outcome": outcome,
        "failure_category": _failure_category(outcome, findings, error_code),
        "duration_bucket": _duration_bucket(int((time.monotonic() - started) * 1000)),
        "auto_resolved": bool(auto_resolved),
        "achieved_level": achieved_level,
        "conformance_delta": (
            achieved_level - payload_context["requested_level"]
            if achieved_level is not None and payload_context["requested_level"] is not None
            else None
        ),
    }
    event.update(payload_context)
    if (
        event["outcome"] == "evaluated"
        and event["failure_category"] == "none"
        and isinstance(event["conformance_delta"], int)
        and event["conformance_delta"] < 0
    ):
        event["failure_category"] = "below_requested_level"
    event.update(_target_info(checked_url))
    print(json.dumps(event, sort_keys=True), flush=True)


def resolve_target_url(submitted: str) -> tuple[str, bool]:
    """Resolve the URL to fetch.

    A bare origin (empty path or '/') is rewritten to the well-known guide
    location. Returns (url_to_fetch, auto_resolved).
    """
    parts = urlsplit(submitted)
    if parts.path in ("", "/") and not parts.query:
        resolved = urlunsplit((parts.scheme, parts.netloc, WELL_KNOWN_PATH, "", ""))
        return resolved, True
    return submitted, False


def looks_like_html(body: bytes) -> bool:
    """True if the body is an HTML document rather than a plain-text guide."""
    head = body[:1024].lstrip().lower()
    return b"<!doctype html" in head or b"<html" in head


def well_known_for(url: str) -> str:
    """Return the canonical guide URL for the origin of the given URL."""
    parts = urlsplit(url)
    return urlunsplit((parts.scheme, parts.netloc, WELL_KNOWN_PATH, "", ""))


def _guide_metadata(body: bytes) -> dict[str, str]:
    blocks, _ = gv.parse_key_block(
        gv.decode_text(body),
        "[assistant-guide-metadata]",
        "[/assistant-guide-metadata]",
    )
    return blocks[0] if len(blocks) == 1 else {}


def _body_text(body: bytes) -> str:
    return body.decode("utf-8", errors="replace")


def _header_findings(fetched) -> list[gv.Finding]:
    headers = _reported_headers(fetched)
    findings: list[gv.Finding] = []
    content_type = headers.get("content-type", "")
    content_type_lower = content_type.lower()
    if not content_type:
        findings.append(
            gv.Finding(
                "header.content-type.missing",
                "warning",
                "served guide response is missing Content-Type",
                section="verifier-conformance.12",
            )
        )
    elif "text/plain" not in content_type_lower or "charset=utf-8" not in content_type_lower:
        findings.append(
            gv.Finding(
                "header.content-type.incompatible",
                "warning",
                "served guide response should use Content-Type: text/plain; charset=utf-8",
                section="verifier-conformance.12",
                evidence=content_type,
            )
        )
    xcto = headers.get("x-content-type-options", "")
    if xcto.lower() != "nosniff":
        findings.append(
            gv.Finding(
                "header.x-content-type-options.missing",
                "warning",
                "served guide response should include X-Content-Type-Options: nosniff",
                section="verifier-conformance.12",
            )
        )
    if "strict-transport-security" not in headers:
        findings.append(
            gv.Finding(
                "header.hsts.missing",
                "warning",
                "served guide response should include Strict-Transport-Security when hosting supports it",
                section="verifier-conformance.12",
            )
        )
    return findings


# Which stage of a connection failed tells a caller what is listening on a host
# it named, so every stage is reported the same way. The product event keeps
# the specific code.
_CONNECTION_STAGE_CODES = frozenset({"dns-failed", "connect-failed", "tls", "timeout", "read-failed"})


def _names_an_address(url: str) -> bool:
    try:
        ipaddress.ip_address(urlsplit(url).hostname or "")
    except ValueError:
        return False
    return True


def _reported_fetch_error(exc: FetchError, url: str) -> tuple[str, str]:
    # A name that resolves to a non-public address gets the same answer as one
    # that does not resolve; a non-public address in the URL itself is named.
    if exc.code in _CONNECTION_STAGE_CODES or (
        exc.code == "blocked-target" and exc.message.startswith("the host resol") and not _names_an_address(url)
    ):
        return "fetch-failed", "the URL could not be fetched"
    return exc.code, exc.message


def _content_variation_findings(url: str, fetched, fetch_context: HostedFetchContext, now: datetime) -> list[gv.Finding]:
    request_profile = variation_request_profile(url, _day(now))
    try:
        refetched = fetch_context.fetch(url, request_profile=request_profile)
    except FetchError as exc:
        return [
            gv.Finding(
                "fetch.content-variation.unchecked",
                "warning",
                "content variation check could not re-fetch the guide",
                section="verifier-conformance.9",
                evidence=_reported_fetch_error(exc, url)[0],
            )
        ]
    except Exception:
        return [
            gv.Finding(
                "fetch.content-variation.unchecked",
                "warning",
                "content variation check could not re-fetch the guide",
                section="verifier-conformance.9",
            )
        ]
    if refetched.status != fetched.status or refetched.body != fetched.body:
        return [
            gv.Finding(
                "fetch.content-variation",
                "warning",
                "guide bytes varied between harmless public fetch profiles",
                section="verifier-conformance.9",
            )
        ]
    return []


def _fetch_text_evidence(
    url: str,
    evidence_kind: str,
    findings: list[gv.Finding],
    fetch_context: HostedFetchContext,
) -> str | None:
    try:
        fetched = fetch_context.fetch(url)
    except FetchError as exc:
        severity = "error" if evidence_kind == "manifest" else "warning"
        fid = "manifest.fetch-failed" if evidence_kind == "manifest" else "anchor.independent.unreachable"
        findings.append(
            gv.Finding(
                fid,
                severity,
                f"{evidence_kind} could not be fetched",
                section="verifier-conformance.22" if evidence_kind == "manifest" else "verifier-conformance.23",
                evidence=_reported_fetch_error(exc, url)[0],
            )
        )
        return None
    except Exception:
        severity = "error" if evidence_kind == "manifest" else "warning"
        fid = "manifest.fetch-failed" if evidence_kind == "manifest" else "anchor.independent.unreachable"
        findings.append(
            gv.Finding(
                fid,
                severity,
                f"{evidence_kind} could not be fetched",
                section="verifier-conformance.22" if evidence_kind == "manifest" else "verifier-conformance.23",
            )
        )
        return None

    if fetched.status != 200:
        severity = "error" if evidence_kind == "manifest" else "warning"
        fid = "manifest.fetch-failed" if evidence_kind == "manifest" else "anchor.independent.unreachable"
        findings.append(
            gv.Finding(
                fid,
                severity,
                f"{evidence_kind} returned HTTP {fetched.status}",
                section="verifier-conformance.22" if evidence_kind == "manifest" else "verifier-conformance.23",
            )
        )
        return None
    if looks_like_html(fetched.body):
        severity = "error" if evidence_kind == "manifest" else "warning"
        fid = "manifest.fetch-failed" if evidence_kind == "manifest" else "anchor.independent.unreachable"
        findings.append(
            gv.Finding(
                fid,
                severity,
                f"{evidence_kind} returned HTML instead of plain text evidence",
                section="verifier-conformance.22" if evidence_kind == "manifest" else "verifier-conformance.23",
            )
        )
        return None
    fetch_context.evidence[evidence_kind] = {
        "evidence_url": _printable(fetched.final_url, MAX_REPORTED_URL_CHARS),
        "fetched_at": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        "redirects": _reported_redirects(fetched.redirects),
    }
    return _body_text(fetched.body)


def _hosted_level4_evidence(
    body: bytes,
    fetch_context: HostedFetchContext,
) -> tuple[str | None, dict[str, str], list[gv.Finding]]:
    metadata = _guide_metadata(body)
    manifest_url = metadata.get("manifest-url")
    extra_findings: list[gv.Finding] = []
    anchor_texts: dict[str, str] = {}
    manifest_text: str | None = None

    if not manifest_url:
        return None, anchor_texts, extra_findings

    manifest_text = _fetch_text_evidence(manifest_url, "manifest", extra_findings, fetch_context)
    if manifest_text is None:
        return None, anchor_texts, extra_findings

    registry_url = metadata.get("registry-url")
    if registry_url:
        if not gv.is_recognized_registry(registry_url):
            # A registry-url the publisher can self-host is not an independent
            # control plane, so it must not count toward the Level 4 anchor
            # requirement. If it is the only anchor, anchor.independent.missing
            # blocks Level 4 downstream.
            extra_findings.append(
                gv.Finding(
                    "anchor.registry.unrecognized-host",
                    "warning",
                    "registry-url host is not a recognized independent registry; "
                    "it does not count as a package-registry anchor",
                    section="verifier-conformance.23",
                    evidence=(urlsplit(registry_url).hostname or ""),
                )
            )
        else:
            registry_text = _fetch_text_evidence(
                registry_url,
                "package-registry anchor",
                extra_findings,
                fetch_context,
            )
            if registry_text is not None:
                anchor_texts["package-registry"] = registry_text

    manifest = gv.parse_manifest(manifest_text)
    transparency_url = manifest.get("transparency-log-url")
    if transparency_url:
        # A fetched hash alone cannot establish log identity, independence, or
        # append-only history. Until a supported log adapter verifies those
        # properties, do not let publisher-declared URLs supply this channel.
        extra_findings.append(
            gv.Finding(
                "anchor.transparency-log.unverified",
                "info",
                "transparency-log evidence is not fetched or counted toward Level 4; "
                "log independence and append-only evidence are not verified",
                section="verifier-conformance.23",
            )
        )

    repo_url = metadata.get("repository-url")
    source_path = metadata.get("source-path")
    repo_file_url, repo_reason = derive_repository_file_url(repo_url, source_path)
    if repo_file_url:
        repo_text = _fetch_text_evidence(
            repo_file_url,
            "repository-file anchor",
            extra_findings,
            fetch_context,
        )
        if repo_text is not None:
            anchor_texts["repository-file"] = repo_text
    elif repo_url and source_path and repo_reason:
        # The publisher named a repository-url that the hosted verifier cannot
        # treat as an independent anchor in this profile. Surface it so the
        # publisher knows to use another channel or wait for the allowlist to
        # widen; not a Level 4 failure on its own.
        extra_findings.append(
            gv.Finding(
                "anchor.repository-file.host-not-supported",
                "info",
                "repository-url host is not in the hosted verifier's repository-file allowlist; "
                "this channel does not count toward Level 4 here",
                section="verifier-conformance.23",
                evidence=repo_reason,
            )
        )

    canonical_url = metadata.get("canonical-url")
    dns_query_url, _dns_host = derive_dns_txt_query_url(canonical_url)
    if dns_query_url:
        dns_text = _fetch_dns_txt_anchor(
            dns_query_url,
            canonical_url,
            extra_findings,
            fetch_context,
        )
        if dns_text is not None:
            anchor_texts["dns-txt"] = dns_text

    return manifest_text, anchor_texts, extra_findings


def _withhold_hosted_level4(
    body: bytes,
    achieved_level: int,
    findings: list[gv.Finding],
    cross_channel_anchors,
) -> int:
    """Cap every hosted result at Level 3 and mark anchor evidence unverified.

    Each anchor location is derived from fields in the guide bytes, so the
    party who writes the guide chooses where its evidence comes from. Nothing
    here binds an anchor to the checked host, so no anchor may qualify.
    Level 5 readiness is only evaluated for Level 4 results, so its findings
    are dropped with the level.
    """
    for anchor in cross_channel_anchors or []:
        if getattr(anchor, "qualifies_for_level4", False):
            anchor.qualifies_for_level4 = False
    if achieved_level >= 4:
        findings[:] = [f for f in findings if not f.id.startswith("level5.")]
    if _guide_metadata(body).get("manifest-url"):
        findings.append(
            gv.Finding(
                "anchor.hosted.unverified",
                "info",
                "the hosted verifier reports declared anchor evidence but does not verify it: "
                "anchor locations are named by the guide and are not bound to the checked host, "
                "so Level 4 is not awarded here",
                section="verifier-conformance.23",
            )
        )
    return min(achieved_level, 3)


def _fetch_dns_txt_anchor(
    query_url: str,
    canonical_url: str | None,
    findings: list[gv.Finding],
    fetch_context: HostedFetchContext,
) -> str | None:
    try:
        fetched = fetch_context.fetch(query_url, accept_override=DOH_ACCEPT)
    except FetchError as exc:
        if exc.code == "fetch-budget-exhausted":
            findings.append(
                gv.Finding(
                    "anchor.independent.unreachable",
                    "warning",
                    "dns-txt anchor was not fetched: fetch budget exhausted",
                    section="verifier-conformance.23",
                    evidence=exc.code,
                )
            )
        # All other DoH failures stay silent; DNS TXT is opportunistic.
        return None
    except Exception:
        return None
    if fetched.status != 200:
        return None
    parsed = parse_doh_txt_response(fetched.body)
    if parsed is None:
        return None
    records, _dnssec_validated = parsed
    if not records:
        return None
    selected = select_dns_txt_record(records, canonical_url)
    if selected is not None:
        fetch_context.evidence["dns-txt anchor"] = {
            "evidence_url": _printable(fetched.final_url, MAX_REPORTED_URL_CHARS),
            "fetched_at": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
            "redirects": _reported_redirects(fetched.redirects),
        }
    return selected


def _verifier_block() -> dict:
    return {
        "name": HOSTED_NAME,
        "version": HOSTED_VERSION,
        "verifier_profile": gv.VERIFIER_PROFILE,
        "verifier_profile_version": gv.VERIFIER_PROFILE_VERSION,
        "guide_profile": gv.GUIDE_PROFILE,
        "guide_profile_version": gv.GUIDE_PROFILE_VERSION,
    }


def _input_block(submitted: str, checked: str, auto_resolved: bool) -> dict:
    return {
        "evaluation_mode": "public-web",
        "url": checked,
        "submitted_url": submitted,
        "auto_resolved": auto_resolved,
    }


def _fetch_block(fetched, now: datetime) -> dict:
    return {
        "final_url": _printable(fetched.final_url, MAX_REPORTED_URL_CHARS),
        "fetched_at": now.isoformat().replace("+00:00", "Z"),
        "http_status": fetched.status,
        "headers": _reported_headers(fetched),
        "redirects": _reported_redirects(fetched.redirects),
        "tls_valid": fetched.tls_valid,
        "bytes": len(fetched.body),
    }


def _compact_report(result: dict) -> str:
    guide = result["guide"]
    summary = result["summary"]
    return "\n".join(
        [
            f"Verifier: {result['verifier']['name']} {result['verifier']['version']}",
            f"Guide: {result['input']['url']}",
            f"Level: {guide['achieved_level']}",
            f"SHA-256: {guide['sha256']}",
            f"Blocking findings: {summary['blocking_findings']}",
            f"Warnings: {summary['warnings']}",
            f"Hash pinned: {'yes' if guide['achieved_level'] >= 4 else 'no'}",
            f"Proceed? {'yes' if summary['blocking_findings'] == 0 else 'no'}",
        ]
    )


def _location_note(checked: str) -> str | None:
    """Guidance when a guide was verified at a non-canonical path."""
    if urlsplit(checked).path == WELL_KNOWN_PATH:
        return None
    return (
        f"This guide was verified at {checked}, which is not the standard "
        f"location. A conformant guide must be named assistant-guide.txt and "
        f"served at {well_known_for(checked)} so assistants can discover it. "
        f"Move or copy the file there."
    )


def build_not_found(submitted, checked, auto_resolved, fetched, now) -> dict:
    well_known = well_known_for(checked)
    if checked == well_known:
        message = (
            f"No assistant-guide.txt was found at {checked} (HTTP "
            f"{fetched.status}). That is the standard location GuideCheck "
            f"checks. If this site publishes an install guide under another "
            f"name or path, rename it to assistant-guide.txt and serve it there."
        )
    else:
        message = (
            f"No file was found at {checked} (HTTP {fetched.status}). A "
            f"conformant guide is served at {well_known}."
        )
    return {
        "verifier": _verifier_block(),
        "input": _input_block(submitted, checked, auto_resolved),
        "outcome": "not-found",
        "fetch": _fetch_block(fetched, now),
        "message": message,
        "hosted_limitations": list(HOSTED_LIMITATIONS),
    }


def build_not_a_guide(submitted, checked, auto_resolved, fetched, now) -> dict:
    content_type = _media_type(_reported_headers(fetched).get("content-type", "unknown"))
    message = (
        f"{checked} returned an HTML web page (content-type: {content_type}), "
        f"not a plain-text assistant-guide.txt. A conformant guide is a plain "
        f"ASCII .txt file, not HTML. If this site has an install guide, publish "
        f"it as plain text named assistant-guide.txt at {well_known_for(checked)}."
    )
    return {
        "verifier": _verifier_block(),
        "input": _input_block(submitted, checked, auto_resolved),
        "outcome": "not-a-guide",
        "fetch": _fetch_block(fetched, now),
        "message": message,
        "hosted_limitations": list(HOSTED_LIMITATIONS),
    }


def build_evaluated(
    submitted,
    checked,
    auto_resolved,
    fetched,
    findings,
    achieved_level,
    level5_ready,
    now,
    manifest_evidence=None,
    cross_channel_anchors=None,
    selection=None,
    anchor_sources=None,
) -> dict:
    data = fetched.body
    blocking = sum(1 for f in findings if f.severity == "error")
    warnings = sum(1 for f in findings if f.severity == "warning")
    infos = sum(1 for f in findings if f.severity == "info")
    result: dict = {
        "verifier": _verifier_block(),
        "input": _input_block(submitted, checked, auto_resolved),
        "outcome": "evaluated",
        "fetch": _fetch_block(fetched, now),
        "guide": {
            "bytes": len(data),
            "sha256": hashlib.sha256(data).hexdigest(),
            "achieved_level": achieved_level,
            "level5_ready": level5_ready,
        },
        "summary": {
            "blocking_findings": blocking,
            "warnings": warnings,
            "infos": infos,
        },
        "findings": [f.as_dict() for f in findings],
        "hosted_limitations": list(HOSTED_LIMITATIONS),
    }
    if manifest_evidence is not None:
        result["manifest"] = manifest_evidence.as_dict()
    if cross_channel_anchors:
        result["cross_channel_anchors"] = [
            {**anchor.as_dict(), "hosted_verification": "unverified"}
            for anchor in cross_channel_anchors
        ]
    note = _location_note(checked)
    if note:
        result["location_note"] = note
    result["compact_report"] = _compact_report(result)
    if selection is not None and selection.modern:
        for anchor in result.get("cross_channel_anchors", []):
            anchor.update((anchor_sources or {}).get(anchor["channel"] + " anchor", {}))
        if selection.corrected:
            decorate_corrected_report(result, selection)
        else:
            decorate_report(result, selection)
    return result


def _evaluate_fetched(url, checked_url, auto_resolved, fetched, fetch_context, payload, now):
    """Evaluate a fetched guide and build the evaluated response body."""
    if "required_profile_version" in payload and not isinstance(payload["required_profile_version"], str):
        raise ProfileError("profile-version-unsupported", "required_profile_version must be a string")
    selection = select_profile(fetched.body, payload.get("required_profile_version"))

    hosted_fetch_findings = _header_findings(fetched)
    hosted_fetch_findings.extend(_content_variation_findings(checked_url, fetched, fetch_context, now))
    manifest_text, anchor_texts, hosted_evidence_findings = _hosted_level4_evidence(
        fetched.body,
        fetch_context,
    )
    findings, achieved_level, level5_ready, manifest_evidence, cross_channel_anchors = gv.evaluate_guide(
        fetched.body, manifest_text, anchor_texts, now=now,
        evidence_fetched=True, selection=selection,
    )
    if manifest_evidence is not None:
        manifest_evidence.fetched = True
    findings.extend(hosted_fetch_findings)
    findings.extend(hosted_evidence_findings)
    if selection.strict and any(f.severity == "error" and f.id.startswith(("anchor.", "manifest.")) for f in findings):
        achieved_level = min(achieved_level, 3)
        level5_ready = False
    achieved_level = _withhold_hosted_level4(
        fetched.body, achieved_level, findings, cross_channel_anchors,
    )
    level5_ready = False
    result = build_evaluated(
        url,
        checked_url,
        auto_resolved,
        fetched,
        findings,
        achieved_level,
        level5_ready,
        now,
        manifest_evidence,
        cross_channel_anchors,
        selection=selection,
        anchor_sources=fetch_context.evidence,
    )
    apply_gate(
        result, selection,
        required_profile_version=payload.get("required_profile_version"),
        required_level=_requested_level(payload),
    )
    gated = [gv.Finding(item["id"], item["severity"], item["message"]) for item in result["findings"]]
    return result, achieved_level, gated


class handler(BaseHTTPRequestHandler):
    # Vercel's Python runtime dispatches to this class per request.

    def _write_json(self, status: int, payload: dict) -> None:
        body = json.dumps(payload).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-GuideCheck-Dispatcher-Version", GUIDECHECK_VERSION)
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(body)

    def _error(self, status: int, code: str, message: str) -> None:
        self._write_json(
            status,
            {
                "error": {"code": code, "message": message},
                "hosted_limitations": list(HOSTED_LIMITATIONS),
            },
        )

    def log_message(self, *args) -> None:  # noqa: D401
        # Suppress default request logging; submitted guide URLs may be
        # sensitive and must not land in stdout request logs.
        return

    def do_GET(self) -> None:
        self._error(405, "method-not-allowed", "send a POST request with a JSON body")

    def do_POST(self) -> None:
        started = time.monotonic()
        payload: dict | None = None
        checked_url: str | None = None
        auto_resolved: bool | None = None

        def fail(status: int, code: str, message: str, log_code: str | None = None) -> None:
            _log_product_event(
                now=datetime.now(timezone.utc),
                started=started,
                status=status,
                outcome="error",
                payload=payload,
                checked_url=checked_url,
                auto_resolved=auto_resolved,
                error_code=log_code or code,
            )
            self._error(status, code, message)

        forwarded = self.headers.get("x-forwarded-for", "")
        client_ip = forwarded.split(",")[0].strip() or self.client_address[0]
        if not _rate_ok(client_ip):
            fail(429, "rate-limited", "too many requests; try again shortly")
            return

        if _foreign_origin(
            self.headers.get("Origin"),
            [
                self.headers.get("Host"),
                self.headers.get("X-Forwarded-Host"),
                # The canonical site is always its own origin, whatever host
                # name the platform hands the function.
                urlsplit(STANDARD_PRIMARY_VERIFIER).netloc,
            ],
        ):
            fail(403, "origin-not-allowed", "this endpoint does not accept requests from other sites")
            return
        if not _is_json_request(self.headers.get("Content-Type")):
            fail(415, "unsupported-media-type", "send the request with Content-Type: application/json")
            return

        try:
            length = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            length = 0
        if length <= 0 or length > MAX_REQUEST_BODY:
            fail(400, "bad-request", "the request body is missing or too large")
            return

        raw = self.rfile.read(length)
        try:
            payload = json.loads(raw)
            url = payload["url"]
        except (ValueError, KeyError, TypeError, RecursionError):
            # ValueError covers malformed JSON and a body that is not UTF-8.
            fail(400, "bad-request", "the body must be JSON with a string url field")
            return
        if not isinstance(url, str) or not url.strip():
            fail(400, "bad-request", "the body must be JSON with a string url field")
            return
        if _requested_level_problem(payload):
            fail(400, "bad-request", "requested_level must be a whole number from 1 to 4")
            return
        url = url.strip()

        if not url.lower().startswith("https://"):
            checked_url = url
            fail(400, "scheme", "the guide URL must use https")
            return

        problem = submitted_url_problem(url)
        if problem:
            # checked_url is still unset here, so a refused string is neither
            # echoed in the response nor recorded in the product event.
            fail(400, "invalid-url", problem)
            return

        checked_url, auto_resolved = resolve_target_url(url)
        fetch_context = HostedFetchContext(hosted_fetch)

        try:
            fetched = fetch_context.fetch(checked_url)
        except FetchError as exc:
            code, message = _reported_fetch_error(exc, checked_url)
            fail(400, code, message, log_code=exc.code)
            return
        except Exception:
            fail(502, "fetch-failed", "the guide could not be fetched")
            return

        now = datetime.now(timezone.utc)
        if fetched.status != 200:
            _log_product_event(
                now=now,
                started=started,
                status=200,
                outcome="not-found",
                payload=payload,
                checked_url=checked_url,
                auto_resolved=auto_resolved,
            )
            self._write_json(200, build_not_found(url, checked_url, auto_resolved, fetched, now))
            return
        if looks_like_html(fetched.body):
            _log_product_event(
                now=now,
                started=started,
                status=200,
                outcome="not-a-guide",
                payload=payload,
                checked_url=checked_url,
                auto_resolved=auto_resolved,
            )
            self._write_json(200, build_not_a_guide(url, checked_url, auto_resolved, fetched, now))
            return

        if len(fetched.body) > MAX_GUIDE_BYTES:
            fail(
                400,
                "too-large",
                f"the file is {len(fetched.body)} bytes; a guide may be at most "
                f"{MAX_GUIDE_BYTES} bytes, so it was not evaluated",
            )
            return

        try:
            result, achieved_level, findings = _evaluate_fetched(
                url, checked_url, auto_resolved, fetched, fetch_context, payload, now,
            )
        except ProfileError as exc:
            fail(400, exc.code, exc.message)
            return
        except Exception:
            # Guide and evidence bytes are untrusted. A parser or evaluator
            # fault must end in a structured refusal, never in a report and
            # never in an unhandled error whose text reaches platform logs.
            fail(500, "evaluation-failed", "the guide could not be evaluated")
            return
        _log_product_event(
            now=now,
            started=started,
            status=200,
            outcome="evaluated",
            payload=payload,
            checked_url=checked_url,
            auto_resolved=auto_resolved,
            achieved_level=achieved_level,
            findings=findings,
        )
        self._write_json(200, result)
