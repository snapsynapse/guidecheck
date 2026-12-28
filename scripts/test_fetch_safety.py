#!/usr/bin/env python3
"""
Offline tests for the hosted verifier's public-web fetch and input handling.

These exercise scripts/guidecheck_fetch and api/verify without making outbound
network connections: scheme rejection, the IP blocklist, registered-domain
scope, rejection of localhost, loopback, private, link-local, and cloud
metadata targets, bare-origin URL resolution, and HTML-document detection.
Run with: make test-fetch-safety
"""

from __future__ import annotations

import ipaddress
import ssl
import sys
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "api"))

import guidecheck_fetch as gf
import verify as hv


PASSED = 0
FAILED = 0


def check(name: str, condition: bool) -> None:
    global PASSED, FAILED
    if condition:
        PASSED += 1
        print(f"PASS {name}")
    else:
        FAILED += 1
        print(f"FAIL {name}")


def expect_fetch_error(name: str, url: str, code: str) -> None:
    try:
        gf.safe_fetch(url)
    except gf.FetchError as exc:
        check(f"{name} -> {exc.code}", exc.code == code)
    except Exception as exc:  # noqa: BLE001
        check(name, False)
        print(f"     unexpected {type(exc).__name__}: {exc}")
    else:
        check(name, False)
        print("     expected FetchError, fetch returned a result")


def test_redirect_host_allowed() -> None:
    allowed = gf.redirect_host_allowed
    check("redirect same host", allowed("example.com", "example.com"))
    check("redirect case and trailing dot", allowed("Example.COM.", "example.com"))
    check("redirect apex to www", allowed("example.com", "www.example.com"))
    check("redirect www to apex", allowed("www.example.com", "example.com"))
    check("redirect subdomain refused", not allowed("example.com", "docs.example.com"))
    check("redirect sibling subdomain refused", not allowed("a.example.com", "b.example.com"))
    check("redirect shared suffix tenants refused", not allowed("publisher.github.io", "other.github.io"))
    check("redirect double www refused", not allowed("example.com", "www.www.example.com"))
    check("redirect www of another host refused", not allowed("example.com", "www.example.net"))
    check("redirect ip literal refused", not allowed("203.0.113.7", "8.8.113.7"))
    check("redirect empty refused", not allowed("", "example.com"))


def test_ip_blocklist() -> None:
    blocked = [
        "127.0.0.1", "10.0.0.1", "192.168.1.1", "172.16.0.1",
        "169.254.169.254", "169.254.0.1", "100.64.0.1",
        "0.0.0.0", "224.0.0.1", "::1", "fc00::1", "fe80::1",
        "::ffff:127.0.0.1", "::ffff:10.0.0.1",
    ]
    for addr in blocked:
        check(f"blocked {addr}", gf.ip_is_blocked(ipaddress.ip_address(addr)))
    allowed = ["8.8.8.8", "1.1.1.1", "2606:4700:4700::1111"]
    for addr in allowed:
        check(f"allowed {addr}", not gf.ip_is_blocked(ipaddress.ip_address(addr)))


def test_scheme_rejection() -> None:
    expect_fetch_error("http rejected", "http://example.com/guide.txt", "scheme")
    expect_fetch_error("ftp rejected", "ftp://example.com/guide.txt", "scheme")


def test_ssrf_targets() -> None:
    expect_fetch_error("localhost", "https://localhost/guide.txt", "blocked-target")
    expect_fetch_error("loopback ip", "https://127.0.0.1/guide.txt", "blocked-target")
    expect_fetch_error("private ip", "https://10.0.0.1/guide.txt", "blocked-target")
    expect_fetch_error(
        "metadata ip", "https://169.254.169.254/latest/meta-data/", "blocked-target"
    )
    expect_fetch_error("ipv6 loopback", "https://[::1]/guide.txt", "blocked-target")


def test_resolve_target_url() -> None:
    well_known = "https://example.com/.well-known/assistant-guide.txt"
    cases = [
        ("https://example.com/", well_known, True),
        ("https://example.com", well_known, True),
        ("https://example.com/docs/guide.txt", "https://example.com/docs/guide.txt", False),
        (well_known, well_known, False),
    ]
    for submitted, expect_url, expect_resolved in cases:
        url, resolved = hv.resolve_target_url(submitted)
        check(f"resolve {submitted}", url == expect_url and resolved == expect_resolved)


def test_looks_like_html() -> None:
    check("html doctype", hv.looks_like_html(b"<!DOCTYPE html>\n<html></html>"))
    check("html tag", hv.looks_like_html(b'  \n<html lang="en">'))
    check("plain guide", not hv.looks_like_html(b"Assistant Guide: Example\n\nTask scope\n"))
    check("empty body", not hv.looks_like_html(b""))


def test_tls_minimum_is_stated() -> None:
    """The transport sets TLS 1.2 itself, whatever the default context allows."""
    context = mock.Mock(minimum_version=ssl.TLSVersion.MINIMUM_SUPPORTED)
    context.wrap_socket.side_effect = lambda raw, server_hostname: context.minimum_version
    with mock.patch.object(gf.socket, "create_connection"), mock.patch.object(gf.ssl, "create_default_context", return_value=context):
        check("tls 1.2 minimum set before the handshake", gf._open_tls("example.com", 443, "93.184.216.34") == ssl.TLSVersion.TLSv1_2)


def main() -> int:
    test_tls_minimum_is_stated()
    test_redirect_host_allowed()
    test_ip_blocklist()
    test_scheme_rejection()
    test_ssrf_targets()
    test_resolve_target_url()
    test_looks_like_html()
    print(f"\n{PASSED} passed, {FAILED} failed")
    return 1 if FAILED else 0


if __name__ == "__main__":
    raise SystemExit(main())
