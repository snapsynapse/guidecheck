#!/usr/bin/env python3
"""
SSRF-hardened public-web fetch for the GuideCheck hosted verifier.

The hosted verifier accepts a user-supplied guide URL. Fetching arbitrary
user-supplied URLs is the main risk surface, so this module enforces the
controls described in docs/vercel-migration-handoff.md:

- HTTPS only, plaintext HTTP rejected
- no cookies, authorization headers, or ambient credentials
- DNS resolved before connecting; private and metadata targets rejected
- resolved IP re-checked after every redirect
- port 443 only
- response size capped before and during buffering, headers and interim
  responses included; a body shorter than its Content-Length is rejected
- connect, read, and total request deadlines enforced
- redirects limited and recorded; a redirect to another host is rejected,
  except between a host and its www. form
- fetch errors sanitized before they reach the caller

Standard library only. Not a Vercel route. Imported by api/verify.py and
exercised by scripts/test_fetch_safety.py.
"""

from __future__ import annotations

import http.client
import hashlib
import io
import ipaddress
import math
import socket
import ssl
import time
from dataclasses import dataclass, field
from urllib.parse import urljoin, urlsplit

from guidecheck_constants import HOSTED_USER_AGENT


MAX_BYTES = 256 * 1024
# Status lines, headers and interim responses allowed on top of the body.
MAX_HEAD_BYTES = 64 * 1024
ALLOWED_PORTS = (443,)
CONNECT_TIMEOUT = 5.0
READ_TIMEOUT = 8.0
TOTAL_DEADLINE = 12.0
MAX_REDIRECTS = 5
USER_AGENT = HOSTED_USER_AGENT
VARIATION_PROFILES = {
    "variation-browser": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/126.0 Safari/537.36",
        "text/plain, application/octet-stream;q=0.8, */*;q=0.1",
    ),
    "variation-cli": (
        "curl/8.4.0",
        "text/plain;q=1.0, */*;q=0.2",
    ),
}
REPORT_HEADERS = {
    "content-type",
    "x-content-type-options",
    "strict-transport-security",
    "content-length",
}

class FetchError(Exception):
    """A fetch failure whose message is safe to return to API clients.

    The message never contains resolved IP addresses or internal network
    detail. The code is a short stable token for the API error response.
    """

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


@dataclass
class FetchResult:
    final_url: str
    status: int
    headers: dict[str, str]
    body: bytes
    redirects: list[dict[str, object]] = field(default_factory=list)
    tls_valid: bool = True


def redirect_host_allowed(origin_host: str, host: str) -> bool:
    """True when a redirect from origin_host to host stays on the same host.

    Redirects keep the exact host, compared case-insensitively without a
    trailing dot, with one exception: a host and its "www." form, in either
    direction. A registered-domain comparison cannot tell tenants of a
    shared suffix (github.io, vercel.app) apart without a maintained public
    suffix list, and compares IP literals and non-ASCII labels by text, so
    the exact host is the boundary (SEC-004, SEC-025).
    """
    left = origin_host.lower().rstrip(".")
    right = host.lower().rstrip(".")
    if not left or not right:
        return False
    if left == right:
        return True
    bare, prefixed = (left, right) if len(left) < len(right) else (right, left)
    # Only one www. step: www.example.com and www.www.example.com differ.
    return prefixed == "www." + bare and not bare.startswith("www.")


def ip_is_blocked(ip: ipaddress._BaseAddress) -> bool:
    """Return True for any address the verifier must not connect to."""
    if (
        ip.is_loopback
        or ip.is_private
        or ip.is_link_local
        or ip.is_multicast
        or ip.is_unspecified
        or ip.is_reserved
    ):
        return True
    if not ip.is_global:
        return True
    if isinstance(ip, ipaddress.IPv4Address):
        # Carrier-grade NAT space is not global but is not flagged above.
        if ip in ipaddress.ip_network("100.64.0.0/10"):
            return True
    if isinstance(ip, ipaddress.IPv6Address):
        mapped = ip.ipv4_mapped
        if mapped is not None and ip_is_blocked(mapped):
            return True
    return False


def _resolve(host: str, port: int) -> list[str]:
    """Resolve a host and reject it if any address is non-public."""
    try:
        infos = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except (socket.gaierror, ValueError):
        # ValueError: a label is empty, over 63 characters or not encodable,
        # or the name contains a null character.
        raise FetchError("dns-failed", "the host could not be resolved")
    addrs = [info[4][0] for info in infos]
    if not addrs:
        raise FetchError("dns-failed", "the host could not be resolved")
    for addr in addrs:
        try:
            parsed = ipaddress.ip_address(addr)
        except ValueError:
            raise FetchError("blocked-target", "the host resolved to an invalid address")
        if ip_is_blocked(parsed):
            raise FetchError("blocked-target", "the host resolves to a non-public address")
    return addrs


def _open_tls(host: str, port: int, ip: str, timeout: float = CONNECT_TIMEOUT) -> ssl.SSLSocket:
    """Connect to a vetted IP and complete a TLS handshake verified for host.

    `timeout` bounds the connect and the handshake separately; callers pass
    the remaining request budget when it is shorter than CONNECT_TIMEOUT.
    """
    raw = socket.create_connection((ip, port), timeout=timeout)
    context = ssl.create_default_context()
    # Python 3.10 and later default to this; state it so no default lowers it.
    context.minimum_version = ssl.TLSVersion.TLSv1_2
    try:
        return context.wrap_socket(raw, server_hostname=host)
    except Exception:
        raw.close()
        raise


def _remaining(expires: float) -> float:
    """Seconds left before `expires` (monotonic); expired raises timeout."""
    left = expires - time.monotonic()
    if left <= 0:
        raise FetchError("timeout", "the request exceeded the time limit")
    return left


def _phase_timeout(sock, expires: float) -> None:
    """Cap the next socket phase by the remaining budget.

    The per-operation ceiling stays CONNECT_TIMEOUT, the timeout the TLS socket
    already carries from create_connection. Each phase starts with no more than
    the time left, but a peer that keeps sending can still stretch one phase;
    an absolute bound needs the supervised worker.
    """
    setter = getattr(sock, "settimeout", None)
    if setter is not None:
        setter(min(CONNECT_TIMEOUT, _remaining(expires)))


class _CountedReader(io.RawIOBase):
    """Raw reader that stops once one response has sent more than its budget."""

    def __init__(self, raw, budget: int) -> None:
        self._raw = raw
        self._left = budget

    def readable(self) -> bool:
        return True

    def readinto(self, buffer):
        count = self._raw.readinto(buffer)
        if count:
            self._left -= count
            if self._left < 0:
                raise FetchError("too-large", "the guide exceeds the size limit")
        return count

    def close(self) -> None:
        if not self.closed:
            self._raw.close()
        super().close()


class _CountedSocket:
    """A TLS socket whose response stream is read against one byte budget.

    http.client discards interim responses and parses headers before the body
    cap applies, so the cap alone does not bound what a peer can send (SEC-058).
    """

    def __init__(self, sock, budget: int) -> None:
        self._sock = sock
        self._budget = budget

    def __getattr__(self, name):
        return getattr(self._sock, name)

    def makefile(self, mode="rb", *args, **kwargs):
        return io.BufferedReader(_CountedReader(self._sock.makefile("rb", buffering=0), self._budget))


def _declared_length(value: str | None) -> int | None:
    """The Content-Length value, or None when it is absent or not a number."""
    digits = (value or "").strip()
    if not digits.isascii() or not digits.isdigit():
        return None
    # Longer values exceed any cap and can be too long for int() to accept.
    return int(digits) if len(digits) <= 18 else MAX_BYTES + 1


def _request_headers(request_profile: str = "default", accept_override: str | None = None) -> dict[str, str]:
    # No cookies, no authorization, no ambient credentials. Identity encoding
    # keeps the size cap exact and avoids decompression bombs.
    user_agent = USER_AGENT
    accept = "text/plain, */*;q=0.1"
    if request_profile == "variation":
        request_profile = "variation-browser"
    if request_profile in VARIATION_PROFILES:
        # The content-variation re-fetch deliberately does NOT identify itself as
        # GuideCheck. A host that cloaks against the verifier (serving benign
        # bytes whenever it sees a "guidecheck" user agent, malicious bytes to
        # real agents) would defeat the check if both fetches were branded. A
        # neutral profile makes verifier-targeted cloaking more visible.
        user_agent, accept = VARIATION_PROFILES[request_profile]
    if accept_override:
        accept = accept_override
    return {
        "User-Agent": user_agent,
        "Accept": accept,
        "Accept-Encoding": "identity",
        "Connection": "close",
    }


def variation_request_profile(url: str, day: str) -> str:
    """Deterministically select one unbranded variation profile."""
    names = sorted(VARIATION_PROFILES)
    digest = hashlib.sha256(f"{url}\n{day}".encode("utf-8")).digest()
    return names[digest[0] % len(names)]


def safe_fetch(
    url: str,
    request_profile: str = "default",
    accept_override: str | None = None,
    *,
    deadline: float | None = None,
) -> FetchResult:
    """Fetch a public guide URL with SSRF, size, redirect, and timeout limits.

    Raises FetchError with a sanitized message on any rejection or failure.

    `accept_override` lets callers ask for a content type other than the
    text-plain default (currently used by the DNS-over-HTTPS anchor path,
    which needs `application/dns-json`). All other SSRF, size, redirect, and
    timeout controls are unchanged.

    `deadline` is an optional absolute `time.monotonic()` value. The fetch
    stops at the earlier of it and TOTAL_DEADLINE; callers use it to share one
    budget across several fetches. It caps each socket phase, not DNS
    resolution or a peer that keeps sending within one phase.
    """
    return _fetch_in_process(
        url, request_profile=request_profile, accept_override=accept_override, deadline=deadline
    )


def _fetch_in_process(
    url: str,
    request_profile: str = "default",
    accept_override: str | None = None,
    *,
    deadline: float | None = None,
) -> FetchResult:
    """Run the synchronous transport directly, including inside the fixed worker."""
    start = time.monotonic()
    expires = start + TOTAL_DEADLINE
    if deadline is not None:
        if isinstance(deadline, bool) or not isinstance(deadline, (int, float)) or not math.isfinite(deadline):
            raise FetchError("timeout", "the request exceeded the time limit")
        expires = min(expires, deadline)
    current = url
    redirects: list[dict[str, object]] = []
    origin_host: str | None = None

    for _ in range(MAX_REDIRECTS + 1):
        _remaining(expires)

        try:
            parts = urlsplit(current)
            host = parts.hostname
        except ValueError:
            raise FetchError("invalid-url", "the URL could not be read")
        if parts.scheme != "https":
            raise FetchError("scheme", "only https guide URLs are accepted")
        if not host:
            raise FetchError("invalid-url", "the URL has no host")
        try:
            port = parts.port if parts.port is not None else 443
        except ValueError:
            raise FetchError("invalid-url", "the URL has an invalid port")
        if port not in ALLOWED_PORTS:
            # Any other port would let a caller probe services on a public
            # host through the difference between connection errors (SEC-026).
            raise FetchError("blocked-port", "only port 443 is accepted")

        if origin_host is None:
            origin_host = host
        elif not redirect_host_allowed(origin_host, host):
            raise FetchError(
                "cross-host-redirect",
                "the URL redirected to a different host",
            )

        addrs = _resolve(host, port)
        connect_budget = min(CONNECT_TIMEOUT, _remaining(expires))
        path = parts.path or "/"
        if parts.query:
            path = f"{path}?{parts.query}"
        if not path.isascii():
            raise FetchError("invalid-url", "the URL path must be ASCII; percent-encode other characters")

        try:
            tls = _open_tls(host, port, addrs[0], timeout=connect_budget)
        except ssl.SSLError:
            raise FetchError("tls", "the TLS certificate could not be verified")
        except (socket.timeout, TimeoutError):
            raise FetchError("timeout", "the connection timed out")
        except OSError:
            raise FetchError("connect-failed", "the host could not be reached")

        conn = http.client.HTTPSConnection(host, port, timeout=READ_TIMEOUT)
        conn.sock = _CountedSocket(tls, MAX_BYTES + MAX_HEAD_BYTES)
        try:
            _phase_timeout(tls, expires)
            conn.request("GET", path, headers=_request_headers(request_profile, accept_override))
            _phase_timeout(tls, expires)
            response = conn.getresponse()
            status = response.status

            if status in (301, 302, 303, 307, 308):
                location = response.getheader("Location")
                # Each hop uses a fresh connection. Close the unused stream
                # without draining an unbounded redirect body, including when
                # http.client has detached it from the connection.
                response.close()
                if not location:
                    raise FetchError("bad-redirect", "a redirect response had no target")
                try:
                    nxt = urljoin(current, location)
                except ValueError:
                    raise FetchError("bad-redirect", "a redirect response had an unreadable target")
                redirects.append({"from": current, "to": nxt, "status": status})
                current = nxt
                continue

            length = _declared_length(response.getheader("Content-Length"))
            if length is not None and length > MAX_BYTES:
                raise FetchError("too-large", "the guide exceeds the size limit")
            _phase_timeout(tls, expires)
            body = response.read(MAX_BYTES + 1)
            if len(body) > MAX_BYTES:
                raise FetchError("too-large", "the guide exceeds the size limit")

            if (
                length is not None
                and response.getheader("Transfer-Encoding") is None
                and len(body) < length
            ):
                # http.client returns a short body without an error (SEC-059).
                raise FetchError("read-failed", "the response could not be read")

            headers = {
                key.lower(): value
                for key, value in response.getheaders()
                if key.lower() in REPORT_HEADERS
            }
            return FetchResult(
                final_url=current,
                status=status,
                headers=headers,
                body=body,
                redirects=redirects,
                tls_valid=True,
            )
        except FetchError:
            raise
        except (socket.timeout, TimeoutError):
            raise FetchError("timeout", "the connection timed out")
        except (OSError, http.client.HTTPException, ValueError):
            # ValueError: http.client cannot convert an overlong length.
            raise FetchError("read-failed", "the response could not be read")
        finally:
            try:
                conn.close()
            except Exception:
                pass

    raise FetchError("too-many-redirects", "the URL redirected too many times")
