#!/usr/bin/env python3
"""
Offline contract tests for the hosted verifier API handler.

These tests call api.verify.handler.do_POST with a small fake request object and
stubbed fetch results. They do not open sockets or make outbound requests.
"""

from __future__ import annotations

import contextlib
import inspect
import io
import json
import hashlib
import sys
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "api"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import verify as hv
import guidecheck_constants as gc
import guidecheck_fetch as gf
from guidecheck_fetch import FetchError


ROOT = Path(__file__).resolve().parents[1]
PASSED = 0
FAILED = 0


def check(name: str, condition: bool, detail: str = "") -> None:
    global PASSED, FAILED
    if condition:
        PASSED += 1
        print(f"PASS {name}")
    else:
        FAILED += 1
        print(f"FAIL {name}")
        if detail:
            print(f"     {detail}")


class FakeRequest:
    def __init__(self, payload: object, ip: str = "203.0.113.10") -> None:
        if isinstance(payload, bytes):
            raw = payload
        else:
            raw = json.dumps(payload).encode("utf-8")
        self.headers = {"Content-Length": str(len(raw)), "Content-Type": "application/json"}
        self.rfile = io.BytesIO(raw)
        self.client_address = (ip, 12345)
        self.status: int | None = None
        self.body: dict | None = None

    def _write_json(self, status: int, payload: dict) -> None:
        self.status = status
        self.body = payload

    def _error(self, status: int, code: str, message: str) -> None:
        self._write_json(
            status,
            {
                "error": {"code": code, "message": message},
                "hosted_limitations": list(hv.HOSTED_LIMITATIONS),
            },
        )


def fetched(
    url: str,
    status: int,
    body: bytes,
    content_type: str = "text/plain; charset=utf-8",
    headers: dict[str, str] | None = None,
):
    response_headers = {
        "content-type": content_type,
        "x-content-type-options": "nosniff",
        "strict-transport-security": "max-age=31536000",
    }
    if headers is not None:
        response_headers = headers
    return SimpleNamespace(
        final_url=url,
        status=status,
        headers=response_headers,
        body=body,
        redirects=[],
        tls_valid=True,
    )


def adapt_fetcher(fake):
    """Explicit adapter from a narrow test fake to the hosted fetcher contract.

    HostedFetchContext calls its fetcher with `request_profile`,
    `accept_override` and keyword `deadline`, and no longer retries on
    TypeError. Fakes that declare fewer parameters receive only those.
    """
    params = inspect.signature(fake).parameters
    takes_any = any(p.kind is inspect.Parameter.VAR_KEYWORD for p in params.values())

    def fetcher(url, request_profile="default", accept_override=None, *, deadline=None):
        offered = {"request_profile": request_profile, "accept_override": accept_override, "deadline": deadline}
        return fake(url, **{k: v for k, v in offered.items() if takes_any or k in params})

    return fetcher


def run_post(payload: object, fake_fetch, ip: str = "203.0.113.10") -> FakeRequest:
    return _post(payload, fake_fetch, ip)


def _post(payload: object, fake_fetch, ip: str = "203.0.113.10") -> FakeRequest:
    """run_post without the name the compatibility replays record."""
    original_fetch = hv.hosted_fetch
    hv.hosted_fetch = adapt_fetcher(fake_fetch)
    hv._rate_hits.clear()
    request = FakeRequest(payload, ip=ip)
    try:
        hv.handler.do_POST(request)  # type: ignore[arg-type]
    finally:
        hv.hosted_fetch = original_fetch
        hv._rate_hits.clear()
    return request


def declared_version(data: bytes) -> str:
    return next(l.split(b": ", 1)[1].decode() for l in data.splitlines() if l.startswith(b"profile-version: "))


def test_evaluated() -> None:
    data = (ROOT / "fixtures" / "valid" / "level-3" / "guide.txt").read_bytes()
    url = "https://example.com/.well-known/assistant-guide.txt"
    request = run_post({"url": url}, lambda checked: fetched(checked, 200, data))
    body = request.body or {}
    check("evaluated status", request.status == 200)
    check("evaluated outcome", body.get("outcome") == "evaluated")
    check("evaluated level", body.get("guide", {}).get("achieved_level") == 3)
    check("evaluated compact report", "SHA-256:" in body.get("compact_report", ""))
    check("evaluated limitations", len(body.get("hosted_limitations", [])) == 5)


def test_evaluated_with_warnings() -> None:
    data = (ROOT / "fixtures" / "valid" / "prompterkit-level-3" / "guide.txt").read_bytes()
    url = "https://example.com/.well-known/assistant-guide.txt"
    request = run_post({"url": url}, lambda checked: fetched(checked, 200, data))
    body = request.body or {}
    check("evaluated warnings status", request.status == 200)
    check("evaluated warnings retained", body.get("summary", {}).get("warnings") == 4)
    check("evaluated older profile is blocked", "Proceed? no" in body.get("compact_report", ""))
    named = _post({"url": url, "required_profile_version": declared_version(data)}, lambda checked: fetched(checked, 200, data))
    check("evaluated warnings still proceed", "Proceed? yes" in (named.body or {}).get("compact_report", ""))


def test_evaluated_level4_package_registry() -> None:
    base = (ROOT / "fixtures" / "valid" / "level-4" / "guide.txt").read_text(encoding="utf-8")
    guide_url = "https://example.com/.well-known/assistant-guide.txt"
    manifest_url = "https://example.com/.well-known/assistant-guide-manifest.txt"
    registry_url = "https://registry.npmjs.org/example-verifier/1.0.0"
    guide_text = base.replace(
        "manifest-url: https://example.com/.well-known/assistant-guide-manifest.txt",
        f"registry-url: {registry_url}\nmanifest-url: {manifest_url}",
    )
    guide_data = guide_text.encode("utf-8")
    guide_sha = hashlib.sha256(guide_data).hexdigest()
    manifest = "\n".join(
        [
            "guide-path: /.well-known/assistant-guide.txt",
            "guide-version: 1.0.0",
            f"guide-sha256: {guide_sha}",
            f"guide-bytes: {len(guide_data)}",
            "immutable-release-url: https://example.com/org/example-verifier/releases/v1.0.0",
            "profile: human-verifiable-assistant-guide",
            "profile-version: 0.2.0",
            f"canonical-url: {guide_url}",
            "repository-url: https://example.com/org/example-verifier",
            "released-at: 2026-05-21T00:00:00Z",
            "",
        ]
    ).encode("utf-8")
    registry = json.dumps(
        {"assistantGuide": {"url": guide_url, "sha256": guide_sha}},
        sort_keys=True,
    ).encode("utf-8")

    def fake_fetch(checked):
        if checked == guide_url:
            return fetched(checked, 200, guide_data)
        if checked == manifest_url:
            return fetched(checked, 200, manifest)
        if checked == registry_url:
            return fetched(checked, 200, registry, "application/json")
        raise AssertionError(f"unexpected fetch {checked}")

    request = run_post({"url": guide_url, "requested_level": 3, "required_profile_version": declared_version(guide_data)}, fake_fetch)
    body = request.body or {}
    anchors = body.get("cross_channel_anchors", [])
    check("level4 status", request.status == 200)
    # SEC-015: hosted anchors are reported, never verified; Level 3 is the cap.
    check("level4 claim capped at 3", body.get("guide", {}).get("achieved_level") == 3)
    check("level4 claim not level5-ready", body.get("guide", {}).get("level5_ready") is False)
    check("level4 claim hash not pinned", "Hash pinned: no\nRequired: Level 3, profile 0.2.0\nProceed? yes" in body.get("compact_report", ""))
    check(
        "level4 claim unverified finding",
        "anchor.hosted.unverified" in [f["id"] for f in body.get("findings", [])],
    )
    check(
        "level4 claim anchor marked unverified",
        bool(anchors) and all(a.get("hosted_verification") == "unverified" for a in anchors),
    )
    check("level4 manifest valid", body.get("manifest", {}).get("valid") is True)
    check("level4 manifest fetched", body.get("manifest", {}).get("fetched") is True)
    check(
        "level4 registry anchor",
        bool(anchors) and anchors[0].get("channel") == "package-registry"
        and anchors[0].get("status") == "present-matches",
    )


def test_level4_unrecognized_registry_host_not_independent() -> None:
    # A registry-url on a host the publisher can self-host provides no
    # independence. The attacker serves a matching hash, but the verifier must
    # not count it: Level 4 must fail with anchor.independent.missing and the
    # attacker URL must never be fetched.
    base = (ROOT / "fixtures" / "valid" / "level-4" / "guide.txt").read_text(encoding="utf-8")
    guide_url = "https://example.com/.well-known/assistant-guide.txt"
    manifest_url = "https://example.com/.well-known/assistant-guide-manifest.txt"
    registry_url = "https://attacker.example/fake-registry/example-verifier/1.0.0"
    guide_text = base.replace(
        "manifest-url: https://example.com/.well-known/assistant-guide-manifest.txt",
        f"registry-url: {registry_url}\nmanifest-url: {manifest_url}",
    )
    guide_data = guide_text.encode("utf-8")
    guide_sha = hashlib.sha256(guide_data).hexdigest()
    manifest = "\n".join(
        [
            "guide-path: /.well-known/assistant-guide.txt",
            "guide-version: 1.0.0",
            f"guide-sha256: {guide_sha}",
            f"guide-bytes: {len(guide_data)}",
            "immutable-release-url: https://example.com/org/example-verifier/releases/v1.0.0",
            "profile: human-verifiable-assistant-guide",
            "profile-version: 0.2.0",
            f"canonical-url: {guide_url}",
            "repository-url: https://example.com/org/example-verifier",
            "released-at: 2026-05-21T00:00:00Z",
            "",
        ]
    ).encode("utf-8")

    def fake_fetch(checked):
        if checked == guide_url:
            return fetched(checked, 200, guide_data)
        if checked == manifest_url:
            return fetched(checked, 200, manifest)
        if checked == registry_url:
            raise AssertionError("unrecognized registry host must not be fetched")
        raise AssertionError(f"unexpected fetch {checked}")

    request = run_post({"url": guide_url, "requested_level": 4}, fake_fetch)
    body = request.body or {}
    blockers = [f["id"] for f in body.get("findings", []) if f["severity"] == "error"]
    warnings = [f["id"] for f in body.get("findings", []) if f["severity"] == "warning"]
    check("unrecognized-registry status", request.status == 200)
    check("unrecognized-registry not level4", body.get("guide", {}).get("achieved_level") == 3)
    check("unrecognized-registry anchor missing", "anchor.independent.missing" in blockers)
    check("unrecognized-registry warning", "anchor.registry.unrecognized-host" in warnings)


def test_package_registry_uses_assistant_guide_hash() -> None:
    # A package registry record can contain many sha256 fields. Only the hash
    # inside assistant-guide-specific metadata may satisfy the Level 4 anchor.
    base = (ROOT / "fixtures" / "valid" / "level-4" / "guide.txt").read_text(encoding="utf-8")
    guide_url = "https://example.com/.well-known/assistant-guide.txt"
    manifest_url = "https://example.com/.well-known/assistant-guide-manifest.txt"
    registry_url = "https://registry.npmjs.org/example-verifier/1.0.0"
    guide_text = base.replace(
        "manifest-url: https://example.com/.well-known/assistant-guide-manifest.txt",
        f"registry-url: {registry_url}\nmanifest-url: {manifest_url}",
    )
    guide_data = guide_text.encode("utf-8")
    guide_sha = hashlib.sha256(guide_data).hexdigest()
    wrong_sha = "0" * 64
    manifest = "\n".join(
        [
            "guide-path: /.well-known/assistant-guide.txt",
            "guide-version: 1.0.0",
            f"guide-sha256: {guide_sha}",
            f"guide-bytes: {len(guide_data)}",
            "immutable-release-url: https://example.com/org/example-verifier/releases/v1.0.0",
            "profile: human-verifiable-assistant-guide",
            "profile-version: 0.5.0",
            f"canonical-url: {guide_url}",
            "repository-url: https://example.com/org/example-verifier",
            "released-at: 2026-05-29T00:00:00Z",
            "",
        ]
    ).encode("utf-8")
    registry = (
        "{"
        f'"sha256":"{guide_sha}",'
        f'"assistantGuide":{{"url":"{guide_url}","sha256":"{wrong_sha}"}}'
        "}"
    ).encode("utf-8")

    def fake_fetch(checked):
        if checked == guide_url:
            return fetched(checked, 200, guide_data)
        if checked == manifest_url:
            return fetched(checked, 200, manifest)
        if checked == registry_url:
            return fetched(checked, 200, registry, "application/json")
        raise AssertionError(f"unexpected fetch {checked}")

    request = run_post({"url": guide_url, "requested_level": 4}, fake_fetch)
    body = request.body or {}
    blockers = [finding["id"] for finding in body.get("findings", []) if finding["severity"] == "error"]
    anchors = body.get("cross_channel_anchors", [])
    check("registry hash scoped status", request.status == 200)
    check("registry hash scoped not level4", body.get("guide", {}).get("achieved_level") == 3)
    check("registry hash scoped mismatch", "anchor.independent.mismatch" in blockers)
    check(
        "registry hash scoped observed assistantGuide",
        bool(anchors) and anchors[0].get("observed_sha256") == wrong_sha,
    )


def test_package_registry_url_mismatch_warns() -> None:
    base = (ROOT / "fixtures" / "valid" / "level-4" / "guide.txt").read_text(encoding="utf-8")
    guide_url = "https://example.com/.well-known/assistant-guide.txt"
    manifest_url = "https://example.com/.well-known/assistant-guide-manifest.txt"
    registry_url = "https://registry.npmjs.org/example-verifier/1.0.0"
    guide_text = base.replace(
        "manifest-url: https://example.com/.well-known/assistant-guide-manifest.txt",
        f"registry-url: {registry_url}\nmanifest-url: {manifest_url}",
    )
    guide_data = guide_text.encode("utf-8")
    guide_sha = hashlib.sha256(guide_data).hexdigest()
    manifest = "\n".join(
        [
            "guide-path: /.well-known/assistant-guide.txt",
            "guide-version: 1.0.0",
            f"guide-sha256: {guide_sha}",
            f"guide-bytes: {len(guide_data)}",
            "immutable-release-url: https://example.com/org/example-verifier/releases/v1.0.0",
            "profile: human-verifiable-assistant-guide",
            "profile-version: 0.5.0",
            f"canonical-url: {guide_url}",
            "repository-url: https://example.com/org/example-verifier",
            "released-at: 2026-05-29T00:00:00Z",
            "",
        ]
    ).encode("utf-8")
    registry = json.dumps(
        {"assistantGuide": {"url": "https://evil.example/guide.txt", "sha256": guide_sha}},
        sort_keys=True,
    ).encode("utf-8")

    def fake_fetch(checked):
        if checked == guide_url:
            return fetched(checked, 200, guide_data)
        if checked == manifest_url:
            return fetched(checked, 200, manifest)
        if checked == registry_url:
            return fetched(checked, 200, registry, "application/json")
        raise AssertionError(f"unexpected fetch {checked}")

    request = run_post({"url": guide_url, "requested_level": 4}, fake_fetch)
    body = request.body or {}
    warnings = [finding["id"] for finding in body.get("findings", []) if finding["severity"] == "warning"]
    check("registry url mismatch status", request.status == 200)
    check("registry url mismatch capped at 3", body.get("guide", {}).get("achieved_level") == 3)
    check("registry url mismatch warning", "anchor.registry.url-mismatch" in warnings)


def test_evaluated_level4_not_level5_ready() -> None:
    base = (ROOT / "fixtures" / "valid" / "level-4-not-level5-ready" / "guide.txt").read_text(encoding="utf-8")
    guide_url = "https://example.com/.well-known/assistant-guide.txt"
    manifest_url = "https://example.com/.well-known/assistant-guide-manifest.txt"
    registry_url = "https://registry.npmjs.org/example-verifier/1.0.0"
    guide_text = base.replace(
        "manifest-url: https://example.com/.well-known/assistant-guide-manifest.txt",
        f"registry-url: {registry_url}\nmanifest-url: {manifest_url}",
    )
    guide_data = guide_text.encode("utf-8")
    guide_sha = hashlib.sha256(guide_data).hexdigest()
    manifest = "\n".join(
        [
            "guide-path: /.well-known/assistant-guide.txt",
            "guide-version: 1.0.0",
            f"guide-sha256: {guide_sha}",
            f"guide-bytes: {len(guide_data)}",
            "immutable-release-url: https://example.com/org/example-verifier/releases/v1.0.0",
            "profile: human-verifiable-assistant-guide",
            "profile-version: 0.2.0",
            f"canonical-url: {guide_url}",
            "repository-url: https://example.com/org/example-verifier",
            "released-at: 2026-05-21T00:00:00Z",
            "",
        ]
    ).encode("utf-8")
    registry = json.dumps(
        {"assistantGuide": {"url": guide_url, "sha256": guide_sha}},
        sort_keys=True,
    ).encode("utf-8")

    def fake_fetch(checked):
        if checked == guide_url:
            return fetched(checked, 200, guide_data)
        if checked == manifest_url:
            return fetched(checked, 200, manifest)
        if checked == registry_url:
            return fetched(checked, 200, registry, "application/json")
        raise AssertionError(f"unexpected fetch {checked}")

    request = run_post({"url": guide_url, "requested_level": 4}, fake_fetch)
    body = request.body or {}
    warnings = [finding["id"] for finding in body.get("findings", []) if finding["severity"] == "warning"]
    check("level4 not level5-ready status", request.status == 200)
    check("level4 not level5-ready capped at 3", body.get("guide", {}).get("achieved_level") == 3)
    check("level4 not level5-ready flag", body.get("guide", {}).get("level5_ready") is False)
    check("level4 not level5-ready readiness not evaluated", "level5.runner.missing" not in warnings)


def test_evaluated_level4_missing_anchor() -> None:
    guide_url = "https://example.com/.well-known/assistant-guide.txt"
    manifest_url = "https://example.com/.well-known/assistant-guide-manifest.txt"
    guide = (ROOT / "fixtures" / "invalid" / "anchor-independent-missing" / "guide.txt").read_bytes()
    manifest = (ROOT / "fixtures" / "invalid" / "anchor-independent-missing" / "manifest.txt").read_bytes()

    def fake_fetch(checked):
        if checked == guide_url:
            return fetched(checked, 200, guide)
        if checked == manifest_url:
            return fetched(checked, 200, manifest)
        raise AssertionError(f"unexpected fetch {checked}")

    request = run_post({"url": guide_url, "requested_level": 4}, fake_fetch)
    body = request.body or {}
    blockers = [finding["id"] for finding in body.get("findings", []) if finding["severity"] == "error"]
    check("level4 missing anchor status", request.status == 200)
    check("level4 missing anchor level", body.get("guide", {}).get("achieved_level") == 3)
    check("level4 missing anchor blocker", "anchor.independent.missing" in blockers)
    check("level4 missing anchor no proceed", "Proceed? no" in body.get("compact_report", ""))


def test_evaluated_level4_repository_file_github() -> None:
    base = (ROOT / "fixtures" / "valid" / "level-4" / "guide.txt").read_text(encoding="utf-8")
    guide_url = "https://snapsynapse.github.io/test-guide/.well-known/assistant-guide.txt"
    manifest_url = "https://snapsynapse.github.io/test-guide/.well-known/assistant-guide-manifest.txt"
    repo_url = "https://github.com/snapsynapse/test-guide"
    source_path = "/docs/.well-known/assistant-guide.txt"
    raw_url = "https://raw.githubusercontent.com/snapsynapse/test-guide/HEAD/docs/.well-known/assistant-guide.txt"
    guide_text = base
    guide_text = guide_text.replace(
        "canonical-url: https://example.com/.well-known/assistant-guide.txt",
        f"canonical-url: {guide_url}",
    )
    guide_text = guide_text.replace(
        "repository-url: https://example.com/org/example-verifier",
        f"repository-url: {repo_url}",
    )
    guide_text = guide_text.replace(
        "source-path: /.well-known/assistant-guide.txt",
        f"source-path: {source_path}",
    )
    guide_text = guide_text.replace(
        "manifest-url: https://example.com/.well-known/assistant-guide-manifest.txt",
        f"manifest-url: {manifest_url}",
    )
    guide_data = guide_text.encode("utf-8")
    guide_sha = hashlib.sha256(guide_data).hexdigest()
    manifest = "\n".join(
        [
            "guide-path: /.well-known/assistant-guide.txt",
            "guide-version: 1.0.0",
            f"guide-sha256: {guide_sha}",
            f"guide-bytes: {len(guide_data)}",
            f"immutable-release-url: https://snapsynapse.github.io/test-guide/releases/v1.0.0",
            "profile: human-verifiable-assistant-guide",
            "profile-version: 0.6.0",
            f"canonical-url: {guide_url}",
            f"repository-url: {repo_url}",
            "released-at: 2026-06-10T00:00:00Z",
            "",
        ]
    ).encode("utf-8")

    def fake_fetch(checked, request_profile="default", accept_override=None):
        if checked == guide_url:
            return fetched(checked, 200, guide_data)
        if checked == manifest_url:
            return fetched(checked, 200, manifest)
        if checked == raw_url:
            return fetched(checked, 200, guide_data)
        if checked.startswith("https://cloudflare-dns.com/"):
            return fetched(checked, 200, b'{"Status":0}', "application/dns-json")
        raise AssertionError(f"unexpected fetch {checked}")

    request = run_post({"url": guide_url, "requested_level": 4}, fake_fetch)
    body = request.body or {}
    anchors = body.get("cross_channel_anchors", [])
    check("repo-file status", request.status == 200)
    check("repo-file capped at 3", body.get("guide", {}).get("achieved_level") == 3)
    check(
        "repo-file anchor present",
        any(
            a.get("channel") == "repository-file" and a.get("status") == "present-matches"
            for a in anchors
        ),
        str(anchors),
    )


def test_evaluated_level4_dns_txt() -> None:
    base = (ROOT / "fixtures" / "valid" / "level-4" / "guide.txt").read_text(encoding="utf-8")
    guide_url = "https://example.com/.well-known/assistant-guide.txt"
    manifest_url = "https://example.com/.well-known/assistant-guide-manifest.txt"
    guide_text = base.replace(
        "manifest-url: https://example.com/.well-known/assistant-guide-manifest.txt",
        f"manifest-url: {manifest_url}",
    )
    guide_data = guide_text.encode("utf-8")
    guide_sha = hashlib.sha256(guide_data).hexdigest()
    manifest = "\n".join(
        [
            "guide-path: /.well-known/assistant-guide.txt",
            "guide-version: 1.0.0",
            f"guide-sha256: {guide_sha}",
            f"guide-bytes: {len(guide_data)}",
            "immutable-release-url: https://example.com/releases/v1.0.0",
            "profile: human-verifiable-assistant-guide",
            "profile-version: 0.6.0",
            f"canonical-url: {guide_url}",
            "repository-url: https://example.com/org/example-verifier",
            "released-at: 2026-06-10T00:00:00Z",
            "",
        ]
    ).encode("utf-8")
    txt_record = f"v=1; sha256={guide_sha}; url={guide_url}"
    doh_body = json.dumps(
        {
            "Status": 0,
            "AD": True,
            "Answer": [{"type": 16, "data": f"\"{txt_record}\""}],
        }
    ).encode("utf-8")

    def fake_fetch(checked, request_profile="default", accept_override=None):
        if checked == guide_url:
            return fetched(checked, 200, guide_data)
        if checked == manifest_url:
            return fetched(checked, 200, manifest)
        if checked.startswith("https://cloudflare-dns.com/"):
            return fetched(checked, 200, doh_body, "application/dns-json")
        raise AssertionError(f"unexpected fetch {checked}")

    request = run_post({"url": guide_url, "requested_level": 4}, fake_fetch)
    body = request.body or {}
    anchors = body.get("cross_channel_anchors", [])
    check("dns-txt status", request.status == 200)
    check("dns-txt capped at 3", body.get("guide", {}).get("achieved_level") == 3)
    check(
        "dns-txt anchor present",
        any(
            a.get("channel") == "dns-txt" and a.get("status") == "present-matches"
            for a in anchors
        ),
        str(anchors),
    )


def test_evaluated_level4_dns_txt_url_mismatch_not_counted() -> None:
    base = (ROOT / "fixtures" / "valid" / "level-4" / "guide.txt").read_text(encoding="utf-8")
    guide_url = "https://example.com/.well-known/assistant-guide.txt"
    manifest_url = "https://example.com/.well-known/assistant-guide-manifest.txt"
    guide_text = base.replace(
        "manifest-url: https://example.com/.well-known/assistant-guide-manifest.txt",
        f"manifest-url: {manifest_url}",
    )
    guide_data = guide_text.encode("utf-8")
    guide_sha = hashlib.sha256(guide_data).hexdigest()
    manifest = "\n".join(
        [
            "guide-path: /.well-known/assistant-guide.txt",
            "guide-version: 1.0.0",
            f"guide-sha256: {guide_sha}",
            f"guide-bytes: {len(guide_data)}",
            "immutable-release-url: https://example.com/releases/v1.0.0",
            "profile: human-verifiable-assistant-guide",
            "profile-version: 0.6.0",
            f"canonical-url: {guide_url}",
            "repository-url: https://example.com/org/example-verifier",
            "released-at: 2026-06-10T00:00:00Z",
            "",
        ]
    ).encode("utf-8")
    wrong_record = f"v=1; sha256={guide_sha}; url=https://other.example/.well-known/assistant-guide.txt"
    no_url_record = f"v=1; sha256={guide_sha}"
    doh_body = json.dumps(
        {
            "Status": 0,
            "AD": True,
            "Answer": [
                {"type": 16, "data": f"\"{wrong_record}\""},
                {"type": 16, "data": f"\"{no_url_record}\""},
            ],
        }
    ).encode("utf-8")

    def fake_fetch(checked, request_profile="default", accept_override=None):
        if checked == guide_url:
            return fetched(checked, 200, guide_data)
        if checked == manifest_url:
            return fetched(checked, 200, manifest)
        if checked.startswith("https://cloudflare-dns.com/"):
            return fetched(checked, 200, doh_body, "application/dns-json")
        raise AssertionError(f"unexpected fetch {checked}")

    request = run_post({"url": guide_url, "requested_level": 4}, fake_fetch)
    body = request.body or {}
    blockers = [finding["id"] for finding in body.get("findings", []) if finding["severity"] == "error"]
    anchors = body.get("cross_channel_anchors", [])
    check("dns-txt mismatch status", request.status == 200)
    check("dns-txt mismatch not level4", body.get("guide", {}).get("achieved_level") == 3)
    check("dns-txt mismatch anchor missing", "anchor.independent.missing" in blockers)
    check("dns-txt mismatch no dns anchor", not any(a.get("channel") == "dns-txt" for a in anchors), str(anchors))


def test_evaluated_level4_repository_file_github_ref_urls() -> None:
    base = (ROOT / "fixtures" / "valid" / "level-4" / "guide.txt").read_text(encoding="utf-8")
    cases = [
        (
            "tree",
            "https://github.com/snapsynapse/test-guide/tree/release/v1",
            "https://raw.githubusercontent.com/snapsynapse/test-guide/release/v1/docs/.well-known/assistant-guide.txt",
        ),
        (
            "commit",
            "https://github.com/snapsynapse/test-guide/commit/0123456789abcdef0123456789abcdef01234567",
            "https://raw.githubusercontent.com/snapsynapse/test-guide/0123456789abcdef0123456789abcdef01234567/docs/.well-known/assistant-guide.txt",
        ),
    ]
    for label, repo_url, raw_url in cases:
        guide_url = f"https://snapsynapse.github.io/test-guide/{label}/.well-known/assistant-guide.txt"
        manifest_url = f"https://snapsynapse.github.io/test-guide/{label}/.well-known/assistant-guide-manifest.txt"
        source_path = "/docs/.well-known/assistant-guide.txt"
        guide_text = base
        guide_text = guide_text.replace(
            "canonical-url: https://example.com/.well-known/assistant-guide.txt",
            f"canonical-url: {guide_url}",
        )
        guide_text = guide_text.replace(
            "repository-url: https://example.com/org/example-verifier",
            f"repository-url: {repo_url}",
        )
        guide_text = guide_text.replace(
            "source-path: /.well-known/assistant-guide.txt",
            f"source-path: {source_path}",
        )
        guide_text = guide_text.replace(
            "manifest-url: https://example.com/.well-known/assistant-guide-manifest.txt",
            f"manifest-url: {manifest_url}",
        )
        guide_data = guide_text.encode("utf-8")
        guide_sha = hashlib.sha256(guide_data).hexdigest()
        manifest = "\n".join(
            [
                "guide-path: /.well-known/assistant-guide.txt",
                "guide-version: 1.0.0",
                f"guide-sha256: {guide_sha}",
                f"guide-bytes: {len(guide_data)}",
                f"immutable-release-url: https://snapsynapse.github.io/test-guide/{label}/releases/v1.0.0",
                "profile: human-verifiable-assistant-guide",
                "profile-version: 0.6.0",
                f"canonical-url: {guide_url}",
                f"repository-url: {repo_url}",
                "released-at: 2026-06-10T00:00:00Z",
                "",
            ]
        ).encode("utf-8")
        calls: list[str] = []

        def fake_fetch(checked, request_profile="default", accept_override=None):
            calls.append(checked)
            if checked == guide_url:
                return fetched(checked, 200, guide_data)
            if checked == manifest_url:
                return fetched(checked, 200, manifest)
            if checked == raw_url:
                return fetched(checked, 200, guide_data)
            if checked.startswith("https://cloudflare-dns.com/"):
                return fetched(checked, 200, b'{"Status":0}', "application/dns-json")
            raise AssertionError(f"unexpected fetch {checked}")

        request = run_post({"url": guide_url, "requested_level": 4}, fake_fetch)
        body = request.body or {}
        anchors = body.get("cross_channel_anchors", [])
        check(f"repo-file {label} status", request.status == 200)
        check(f"repo-file {label} raw url fetched", raw_url in calls, str(calls))
        check(f"repo-file {label} capped at 3", body.get("guide", {}).get("achieved_level") == 3)
        check(
            f"repo-file {label} anchor present",
            any(
                a.get("channel") == "repository-file" and a.get("status") == "present-matches"
                for a in anchors
            ),
            str(anchors),
        )


def test_repository_file_host_not_supported_info_finding() -> None:
    # A non-allowlisted repository-url host emits an info finding without
    # attempting a fetch. The channel does not count toward Level 4, but the
    # guide is not penalized for it if another anchor satisfies Level 4.
    base = (ROOT / "fixtures" / "valid" / "level-4" / "guide.txt").read_text(encoding="utf-8")
    guide_url = "https://example.com/.well-known/assistant-guide.txt"
    manifest_url = "https://example.com/.well-known/assistant-guide-manifest.txt"
    guide_text = base.replace(
        "manifest-url: https://example.com/.well-known/assistant-guide-manifest.txt",
        f"manifest-url: {manifest_url}",
    )
    guide_text = guide_text.replace(
        "repository-url: https://example.com/org/example-verifier",
        "repository-url: https://attacker.example/org/example-verifier",
    )
    guide_data = guide_text.encode("utf-8")
    guide_sha = hashlib.sha256(guide_data).hexdigest()
    manifest = "\n".join(
        [
            "guide-path: /.well-known/assistant-guide.txt",
            "guide-version: 1.0.0",
            f"guide-sha256: {guide_sha}",
            f"guide-bytes: {len(guide_data)}",
            "immutable-release-url: https://example.com/releases/v1.0.0",
            "profile: human-verifiable-assistant-guide",
            "profile-version: 0.6.0",
            f"canonical-url: {guide_url}",
            "repository-url: https://attacker.example/org/example-verifier",
            "released-at: 2026-06-10T00:00:00Z",
            "",
        ]
    ).encode("utf-8")

    def fake_fetch(checked, request_profile="default", accept_override=None):
        if checked == guide_url:
            return fetched(checked, 200, guide_data)
        if checked == manifest_url:
            return fetched(checked, 200, manifest)
        if checked.startswith("https://cloudflare-dns.com/"):
            return fetched(checked, 200, b'{"Status":0}', "application/dns-json")
        # No repo-file fetch must occur for non-allowlisted host.
        if "attacker.example" in checked or "raw.githubusercontent.com" in checked:
            raise AssertionError(f"non-allowlisted host fetched: {checked}")
        raise AssertionError(f"unexpected fetch {checked}")

    request = run_post({"url": guide_url, "requested_level": 4}, fake_fetch)
    body = request.body or {}
    finding_ids = [f["id"] for f in body.get("findings", [])]
    check("host-not-supported status", request.status == 200)
    check(
        "host-not-supported info emitted",
        "anchor.repository-file.host-not-supported" in finding_ids,
        str(finding_ids),
    )


def test_auto_resolved_origin() -> None:
    data = (ROOT / "fixtures" / "valid" / "level-3" / "guide.txt").read_bytes()
    request = run_post({"url": "https://example.com/"}, lambda checked: fetched(checked, 200, data))
    body = request.body or {}
    check("origin auto-resolved", body.get("input", {}).get("auto_resolved") is True)
    check(
        "origin checked well-known",
        body.get("input", {}).get("url") == "https://example.com/.well-known/assistant-guide.txt",
    )


def test_noncanonical_location_note() -> None:
    data = (ROOT / "fixtures" / "valid" / "level-3" / "guide.txt").read_bytes()
    url = "https://example.com/docs/guide.txt"
    request = run_post({"url": url}, lambda checked: fetched(checked, 200, data))
    body = request.body or {}
    check("noncanonical location note", "location_note" in body)


def test_header_warnings() -> None:
    data = (ROOT / "fixtures" / "valid" / "level-3" / "guide.txt").read_bytes()
    url = "https://example.com/.well-known/assistant-guide.txt"
    request = run_post(
        {"url": url},
        lambda checked: fetched(checked, 200, data, headers={"content-type": "text/plain"}),
    )
    body = request.body or {}
    warnings = [finding["id"] for finding in body.get("findings", []) if finding["severity"] == "warning"]
    check("header warnings status", request.status == 200)
    check("header content-type warning", "header.content-type.incompatible" in warnings)
    check("header nosniff warning", "header.x-content-type-options.missing" in warnings)
    check("header hsts warning", "header.hsts.missing" in warnings)


def test_content_variation_warning() -> None:
    first = (ROOT / "fixtures" / "valid" / "level-3" / "guide.txt").read_bytes()
    second = first.replace(b"Assistant Guide: example-cli local install", b"Assistant Guide: changed-cli local install")
    url = "https://example.com/.well-known/assistant-guide.txt"
    calls = 0

    def fake_fetch(checked, request_profile="default"):
        nonlocal calls
        calls += 1
        return fetched(checked, 200, second if request_profile != "default" else first)

    request = run_post({"url": url}, fake_fetch)
    body = request.body or {}
    warnings = [finding["id"] for finding in body.get("findings", []) if finding["severity"] == "warning"]
    check("content variation status", request.status == 200)
    check("content variation refetched", calls >= 2)
    check("content variation warning", "fetch.content-variation" in warnings)


def test_content_variation_profile_unbranded() -> None:
    first = (ROOT / "fixtures" / "valid" / "level-3" / "guide.txt").read_bytes()
    second = first.replace(b"Assistant Guide: example-cli local install", b"Assistant Guide: changed-cli local install")
    url = "https://example.com/.well-known/assistant-guide.txt"
    profiles: list[str] = []

    def fake_fetch(checked, request_profile="default"):
        profiles.append(request_profile)
        return fetched(checked, 200, second if request_profile != "default" else first)

    request = run_post({"url": url}, fake_fetch)
    body = request.body or {}
    warnings = [finding["id"] for finding in body.get("findings", []) if finding["severity"] == "warning"]
    variation_profiles = [profile for profile in profiles if profile != "default"]
    headers = [gf._request_headers(profile) for profile in variation_profiles]
    check("variation profile status", request.status == 200)
    check("variation profile selected", len(variation_profiles) == 1 and variation_profiles[0] in gf.VARIATION_PROFILES)
    check("variation profile unbranded", all("guidecheck" not in h["User-Agent"].lower() for h in headers))
    check("variation profile identity encoding", all(h["Accept-Encoding"] == "identity" for h in headers))
    check("variation profile detects bytes", "fetch.content-variation" in warnings)


def test_variation_profile_selection_contract() -> None:
    url = "https://example.com/.well-known/assistant-guide.txt"
    other_url = "https://other.example/.well-known/assistant-guide.txt"
    day = "2026-05-29"
    profile = gf.variation_request_profile(url, day)
    other_profile = gf.variation_request_profile(other_url, day)
    headers = gf._request_headers(profile)
    context = hv.HostedFetchContext(adapt_fetcher(lambda checked, request_profile="default": fetched(checked, 200, b"x")))

    first = context.fetch(url, request_profile=profile)
    second = context.fetch(url, request_profile=profile)
    default = context.fetch(url)

    check("variation selection stable", gf.variation_request_profile(url, day) == profile)
    check("variation selection known", profile in gf.VARIATION_PROFILES)
    check("variation alternate known", other_profile in gf.VARIATION_PROFILES)
    check("variation selection unbranded", "guidecheck" not in headers["User-Agent"].lower())
    check("variation selection identity", headers["Accept-Encoding"] == "identity")
    check("variation cache same profile", first is second)
    check("variation cache separates default", default is not first)
    check("variation cache count", context.outbound_fetches == 2)


def test_fetch_budget_and_dedup() -> None:
    base = (ROOT / "fixtures" / "valid" / "level-4" / "guide.txt").read_text(encoding="utf-8")
    guide_url = "https://example.com/.well-known/assistant-guide.txt"
    manifest_url = "https://example.com/.well-known/assistant-guide-manifest.txt"
    registry_url = "https://registry.npmjs.org/example-verifier/1.0.0"
    guide_text = base.replace(
        "manifest-url: https://example.com/.well-known/assistant-guide-manifest.txt",
        f"registry-url: {registry_url}\nmanifest-url: {manifest_url}",
    )
    guide_data = guide_text.encode("utf-8")
    guide_sha = hashlib.sha256(guide_data).hexdigest()
    manifest = "\n".join(
        [
            "guide-path: /.well-known/assistant-guide.txt",
            "guide-version: 1.0.0",
            f"guide-sha256: {guide_sha}",
            f"guide-bytes: {len(guide_data)}",
            "immutable-release-url: https://example.com/org/example-verifier/releases/v1.0.0",
            "profile: human-verifiable-assistant-guide",
            "profile-version: 0.5.0",
            f"canonical-url: {guide_url}",
            "repository-url: https://example.com/org/example-verifier",
            f"transparency-log-url: {registry_url}",
            "released-at: 2026-05-29T00:00:00Z",
            "",
        ]
    ).encode("utf-8")
    registry = json.dumps(
        {"assistantGuide": {"url": guide_url, "sha256": guide_sha}},
        sort_keys=True,
    ).encode("utf-8")
    calls: list[tuple[str, str]] = []

    def fake_fetch(checked, request_profile="default"):
        calls.append((checked, request_profile))
        if checked == guide_url:
            return fetched(checked, 200, guide_data)
        if checked == manifest_url:
            return fetched(checked, 200, manifest)
        if checked == registry_url:
            return fetched(checked, 200, registry, "application/json")
        raise AssertionError(f"unexpected fetch {checked}")

    request = run_post({"url": guide_url, "requested_level": 4}, fake_fetch)
    body = request.body or {}
    default_registry_calls = [call for call in calls if call == (registry_url, "default")]
    check("fetch budget status", request.status == 200)
    check("fetch budget capped", len(calls) <= hv.MAX_OUTBOUND_FETCHES, str(calls))
    check("fetch registry once despite unsupported transparency declaration", len(default_registry_calls) == 1, str(calls))
    check("fetch budget capped at 3", body.get("guide", {}).get("achieved_level") == 3)


def test_fetch_budget_exhaustion_evidence() -> None:
    findings: list = []
    context = hv.HostedFetchContext(adapt_fetcher(lambda checked: fetched(checked, 200, b"x")), max_fetches=0)
    result = hv._fetch_text_evidence("https://example.com/manifest.txt", "manifest", findings, context)
    check("fetch budget manifest none", result is None)
    check(
        "fetch budget manifest evidence",
        bool(findings)
        and findings[0].id == "manifest.fetch-failed"
        and findings[0].evidence == "fetch-budget-exhausted",
    )

    findings = []
    context = hv.HostedFetchContext(adapt_fetcher(lambda checked: fetched(checked, 200, b"x")), max_fetches=0)
    result = hv._fetch_text_evidence("https://example.com/anchor.txt", "package-registry anchor", findings, context)
    check("fetch budget anchor none", result is None)
    check(
        "fetch budget anchor evidence",
        bool(findings)
        and findings[0].id == "anchor.independent.unreachable"
        and findings[0].evidence == "fetch-budget-exhausted",
    )

    fetched_guide = fetched("https://example.com/.well-known/assistant-guide.txt", 200, b"Assistant Guide: X\n")
    context = hv.HostedFetchContext(adapt_fetcher(lambda checked, request_profile="default": fetched_guide), max_fetches=0)
    variation_findings = hv._content_variation_findings(
        "https://example.com/.well-known/assistant-guide.txt",
        fetched_guide,
        context,
        hv.datetime(2026, 5, 29, tzinfo=hv.timezone.utc),
    )
    check(
        "fetch budget variation evidence",
        len(variation_findings) == 1
        and variation_findings[0].id == "fetch.content-variation.unchecked"
        and variation_findings[0].evidence == "fetch-budget-exhausted",
    )


def test_shared_outbound_deadline() -> None:
    """One absolute deadline across all fetches; no fetch starts after it."""
    now = [100.0]
    calls: list[dict] = []

    def fetcher(url, request_profile="default", accept_override=None, *, deadline=None):
        calls.append({"url": url, "profile": request_profile, "accept": accept_override, "deadline": deadline})
        now[0] += 6.0
        return fetched(url, 200, b"x")

    context = hv.HostedFetchContext(fetcher, budget=hv.HOSTED_OUTBOUND_BUDGET, clock=lambda: now[0])
    expected = 100.0 + hv.HOSTED_OUTBOUND_BUDGET
    context.fetch("https://example.com/a")
    context.fetch("https://example.com/a", request_profile="variation-cli")
    context.fetch("https://example.com/b", accept_override="application/dns-json")
    check("shared deadline passed to every fetch", [c["deadline"] for c in calls] == [expected] * 3)
    check("profile and accept forwarded", [(c["profile"], c["accept"]) for c in calls]
          == [("default", None), ("variation-cli", None), ("default", "application/dns-json")])
    check("budget sized below the function limit", 0 < hv.HOSTED_OUTBOUND_BUDGET <= 20)

    now[0] = expected
    try:
        context.fetch("https://example.com/c")
        check("expired budget refuses a new fetch", False)
    except FetchError as exc:
        check("expired budget refuses a new fetch", exc.code == "fetch-budget-exhausted")
    check("refused fetch not attempted or counted", len(calls) == 3 and context.outbound_fetches == 3)
    cached = context.fetch("https://example.com/a")
    check("cache still served after expiry", cached.final_url == "https://example.com/a" and len(calls) == 3)
    check("cache keeps profile and accept apart",
          set(context.cache) == {("https://example.com/a", "default", None),
                                 ("https://example.com/a", "variation-cli", None),
                                 ("https://example.com/b", "default", "application/dns-json")})


def test_fetcher_type_error_not_retried() -> None:
    calls: list[tuple] = []

    def fetcher(url, request_profile="default", accept_override=None, *, deadline=None):
        calls.append((url, request_profile, accept_override))
        raise TypeError("fault inside the fetcher")

    context = hv.HostedFetchContext(fetcher)
    try:
        context.fetch("https://example.com/a", accept_override="application/dns-json")
        check("fetcher TypeError propagates", False)
    except TypeError:
        check("fetcher TypeError propagates", True)
    check("fetcher TypeError not retried", calls == [("https://example.com/a", "default", "application/dns-json")])
    check("failed fetch not cached", context.cache == {})


def test_handler_shares_one_deadline() -> None:
    data = (ROOT / "fixtures" / "valid" / "level-3" / "guide.txt").read_bytes()
    deadlines: list = []
    import time as _time

    def fake_fetch(checked, request_profile="default", accept_override=None, deadline=None):
        deadlines.append(deadline)
        return fetched(checked, 200, data)

    before = _time.monotonic()
    request = _post({"url": "https://example.com/.well-known/assistant-guide.txt"}, fake_fetch)
    after = _time.monotonic()
    check("handler evaluated with shared deadline", request.status == 200 and len(deadlines) >= 2)
    check("handler passes one deadline to every fetch", len(set(deadlines)) == 1)
    check("handler deadline is the hosted budget",
          bool(deadlines) and before + hv.HOSTED_OUTBOUND_BUDGET <= deadlines[0] <= after + hv.HOSTED_OUTBOUND_BUDGET)


def test_hosted_fetch_is_supervised() -> None:
    """SEC-003 slice 4: the hosted path fetches through the supervised worker."""
    import guidecheck_fetch_worker as worker
    from unittest import mock

    check("handler fetcher is supervised_fetch", hv.hosted_fetch is worker.supervised_fetch)
    check("context default fetcher is supervised_fetch",
          hv.HostedFetchContext().fetcher is worker.supervised_fetch)
    check("worker capacity is 4", worker._SUPERVISOR.gate._initial_value == worker.WORKER_CAPACITY == 4)

    # A real child process: the IP literal resolves offline and is refused
    # inside the child, so no network traffic is needed.
    context = hv.HostedFetchContext()
    try:
        context.fetch("https://127.0.0.1/.well-known/assistant-guide.txt")
        check("supervised fetch refuses loopback", False)
    except FetchError as exc:
        check("supervised fetch refuses loopback", exc.code == "blocked-target", exc.code)
    check("supervised child reaped", worker._SUPERVISOR.active == {})

    with mock.patch.object(worker.subprocess, "Popen", side_effect=AssertionError("must not spawn")):
        expired = hv.HostedFetchContext(budget=0)
        try:
            expired.fetch("https://example.com/")
            check("spent budget spawns no worker", False)
        except FetchError as exc:
            check("spent budget spawns no worker", exc.code == "fetch-budget-exhausted")

    request = FakeRequest({"url": "https://127.0.0.1/.well-known/assistant-guide.txt"})
    hv._rate_hits.clear()
    try:
        with contextlib.redirect_stdout(io.StringIO()):
            hv.handler.do_POST(request)  # type: ignore[arg-type]
    finally:
        hv._rate_hits.clear()
    body = request.body or {}
    check("handler refuses loopback through the worker",
          request.status == 400 and json.dumps(body).count("blocked-target") >= 1, f"{request.status} {body}")
    check("handler leaves no worker behind", worker._SUPERVISOR.active == {})


def test_not_found() -> None:
    request = run_post(
        {"url": "https://example.com/"},
        lambda checked: fetched(checked, 404, b"not found", "text/plain"),
    )
    body = request.body or {}
    check("not-found status", request.status == 200)
    check("not-found outcome", body.get("outcome") == "not-found")


def test_not_a_guide() -> None:
    request = run_post(
        {"url": "https://example.com/"},
        lambda checked: fetched(checked, 200, b"<!doctype html><html></html>", "text/html"),
    )
    body = request.body or {}
    check("not-a-guide status", request.status == 200)
    check("not-a-guide outcome", body.get("outcome") == "not-a-guide")


def test_errors() -> None:
    bad_json = run_post(b"{", lambda checked: None)
    check("bad json", bad_json.status == 400 and bad_json.body["error"]["code"] == "bad-request")

    bad_scheme = run_post({"url": "http://example.com/guide.txt"}, lambda checked: None)
    check("scheme rejected", bad_scheme.status == 400 and bad_scheme.body["error"]["code"] == "scheme")

    # The stage at which a connection failed is not disclosed to the caller.
    first = run_post(
        {"url": "https://example.com/guide.txt"},
        lambda checked: (_ for _ in ()).throw(FetchError("dns-failed", "the host could not be resolved")),
    )
    refusals = [(first.status, json.dumps(first.body, sort_keys=True))]
    for code in ("dns-failed", "connect-failed", "tls", "timeout", "read-failed"):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            refused = _post(
                {"url": "https://example.com/guide.txt"},
                lambda checked: (_ for _ in ()).throw(FetchError(code, f"detail for {code}")),
            )
        refusals.append((refused.status, json.dumps(refused.body, sort_keys=True)))
        check(f"fetch error {code} sanitized", refused.status == 400 and refused.body["error"]["code"] == "fetch-failed")
    check("fetch errors indistinguishable", len(set(refusals)) == 1, str(refusals))
    # A refusal the caller can act on keeps its own code.
    redirect = _post(
        {"url": "https://example.com/guide.txt"},
        lambda checked: (_ for _ in ()).throw(FetchError("cross-host-redirect", "the guide redirects to another host")),
    )
    check("actionable fetch error kept", redirect.body["error"]["code"] == "cross-host-redirect")


def test_rate_limit() -> None:
    original_fetch = hv.hosted_fetch
    data = (ROOT / "fixtures" / "valid" / "level-3" / "guide.txt").read_bytes()
    hv.hosted_fetch = adapt_fetcher(lambda checked: fetched(checked, 200, data))
    hv._rate_hits.clear()
    try:
        last = None
        for _ in range(hv._RATE_MAX + 1):
            request = FakeRequest({"url": "https://example.com/guide.txt"}, ip="203.0.113.20")
            hv.handler.do_POST(request)  # type: ignore[arg-type]
            last = request
        check("rate limit", last is not None and last.status == 429)
    finally:
        hv.hosted_fetch = original_fetch
        hv._rate_hits.clear()


def test_recommended_verifier_warnings() -> None:
    data = (ROOT / "fixtures" / "valid" / "level-3" / "guide.txt").read_text(encoding="utf-8")
    off_domain = data.replace(
        "recommended-verifier: https://guidecheck.org/verify",
        "recommended-verifier: https://verifier.example.net/verify",
    )
    standard = data
    off_findings, _level, _ready, _manifest, _anchors = hv.gv.evaluate_guide(off_domain.encode("utf-8"))
    standard_findings, _level, _ready, _manifest, _anchors = hv.gv.evaluate_guide(standard.encode("utf-8"))
    off_warnings = {finding.id for finding in off_findings if finding.severity == "warning"}
    standard_warnings = {finding.id for finding in standard_findings if finding.severity == "warning"}
    check("off-domain verifier warning", "metadata.recommended-verifier.off-domain" in off_warnings)
    check("standard verifier no warning", "metadata.recommended-verifier.off-domain" not in standard_warnings)


def test_version_constants() -> None:
    check("hosted legacy engine version", hv.HOSTED_VERSION == gc.LEGACY_ENGINE_VERSION == "0.7.1")
    check("local legacy engine version", hv.gv.VERIFIER_VERSION == gc.LEGACY_ENGINE_VERSION)
    check("legacy report profile version", hv.gv.GUIDE_PROFILE_VERSION == gc.LEGACY_ENGINE_VERSION)
    check("released corrected profile version", gc.LATEST_RELEASED_PROFILE_VERSION == gc.CORRECTED_ENGINE_VERSION)
    check("preserved fetch user agent", f"/{gc.LEGACY_ENGINE_VERSION} " in gf.USER_AGENT)


def main() -> int:
    test_evaluated()
    test_evaluated_with_warnings()
    test_evaluated_level4_package_registry()
    test_level4_unrecognized_registry_host_not_independent()
    test_package_registry_uses_assistant_guide_hash()
    test_package_registry_url_mismatch_warns()
    test_evaluated_level4_not_level5_ready()
    test_evaluated_level4_missing_anchor()
    test_evaluated_level4_repository_file_github()
    test_evaluated_level4_dns_txt()
    test_evaluated_level4_dns_txt_url_mismatch_not_counted()
    test_evaluated_level4_repository_file_github_ref_urls()
    test_repository_file_host_not_supported_info_finding()
    test_auto_resolved_origin()
    test_noncanonical_location_note()
    test_header_warnings()
    test_content_variation_warning()
    test_content_variation_profile_unbranded()
    test_variation_profile_selection_contract()
    test_fetch_budget_and_dedup()
    test_fetch_budget_exhaustion_evidence()
    test_shared_outbound_deadline()
    test_fetcher_type_error_not_retried()
    test_handler_shares_one_deadline()
    test_hosted_fetch_is_supervised()
    test_not_found()
    test_not_a_guide()
    test_errors()
    test_rate_limit()
    test_recommended_verifier_warnings()
    test_version_constants()
    print(f"\n{PASSED} passed, {FAILED} failed")
    return 1 if FAILED else 0


if __name__ == "__main__":
    raise SystemExit(main())
