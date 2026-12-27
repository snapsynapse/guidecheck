#!/usr/bin/env python3
"""Real-socket TLS tests for the synchronous transport (SEC-003 slice 3).

Each test starts a TLS server on 127.0.0.1 with a temporary test CA, so the
standard-library HTTPSConnection, SSL handshake and HTTPResponse parser run on
real sockets. Only three seams are replaced: `_resolve` maps the test host to
loopback, the client trust store holds the temporary CA, and the allowed ports
include the server's ephemeral one. Every other
policy, limit and error path is the production code.

Certificates are generated with the openssl CLI into a temporary directory
and removed afterwards; no key material is stored in the repository.
"""
from __future__ import annotations

import shutil
import socket
import ssl
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))

import guidecheck_fetch as gf  # noqa: E402
from guidecheck_constants import HOSTED_USER_AGENT  # noqa: E402

HOST = "guide.test"
LEAF_EXT = (
    "basicConstraints=critical,CA:FALSE\n"
    "keyUsage=critical,digitalSignature\n"
    "extendedKeyUsage=serverAuth\n"
    "subjectKeyIdentifier=hash\n"
    "authorityKeyIdentifier=keyid,issuer\n"
    "subjectAltName=DNS:{name}\n"
)


def _openssl(*args: str, cwd: Path) -> None:
    subprocess.run(["openssl", *args], cwd=cwd, check=True, capture_output=True, timeout=30)


def _make_ca(d: Path, name: str) -> None:
    _openssl("req", "-x509", "-newkey", "ec", "-pkeyopt", "ec_paramgen_curve:prime256v1", "-nodes",
             "-keyout", f"{name}.key", "-out", f"{name}.pem", "-days", "2", "-subj", f"/CN=GuideCheck {name}",
             "-addext", "basicConstraints=critical,CA:TRUE",
             "-addext", "keyUsage=critical,keyCertSign,cRLSign",
             "-addext", "subjectKeyIdentifier=hash", cwd=d)


def _make_leaf(d: Path, ca: str, name: str, out: str) -> None:
    (d / f"{out}.ext").write_text(LEAF_EXT.format(name=name))
    _openssl("req", "-newkey", "ec", "-pkeyopt", "ec_paramgen_curve:prime256v1", "-nodes",
             "-keyout", f"{out}.key", "-out", f"{out}.csr", "-subj", f"/CN={name}", cwd=d)
    _openssl("x509", "-req", "-in", f"{out}.csr", "-CA", f"{ca}.pem", "-CAkey", f"{ca}.key",
             "-CAcreateserial", "-out", f"{out}.pem", "-days", "2", "-extfile", f"{out}.ext", cwd=d)


class Server:
    """Loopback server; each accepted connection runs the next scripted handler."""

    def __init__(self, certdir: Path, leaf: str | None, scripts):
        self.scripts = list(scripts)
        self.requests: list[bytes] = []
        self.connections = 0
        self.release = threading.Event()
        self.ctx = None
        if leaf is not None:
            self.ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
            self.ctx.load_cert_chain(certdir / f"{leaf}.pem", certdir / f"{leaf}.key")
        self.sock = socket.create_server(("127.0.0.1", 0))
        self.port = self.sock.getsockname()[1]
        self.threads: list[threading.Thread] = []
        self.acceptor = threading.Thread(target=self._accept, daemon=True)
        self.acceptor.start()

    def _accept(self):
        while True:
            try:
                conn, _ = self.sock.accept()
            except OSError:
                return
            index = self.connections
            self.connections += 1
            t = threading.Thread(target=self._serve, args=(conn, index), daemon=True)
            self.threads.append(t)
            t.start()

    def _serve(self, conn, index):
        script = self.scripts[index] if index < len(self.scripts) else None
        try:
            conn.settimeout(10)
            if self.ctx is None:
                self.release.wait(10)  # plain TCP: never answer the handshake
                return
            try:
                conn = self.ctx.wrap_socket(conn, server_side=True)
            except (ssl.SSLError, OSError):
                return
            data = b""
            while b"\r\n\r\n" not in data and len(data) < 65536:
                chunk = conn.recv(4096)
                if not chunk:
                    break
                data += chunk
            self.requests.append(data)
            if script is not None:
                script(conn, self)
        except OSError:
            pass
        finally:
            try:
                conn.close()
            except OSError:
                pass

    def stall(self, seconds=10):
        self.release.wait(seconds)

    def close(self):
        self.release.set()
        self.sock.close()
        for t in self.threads:
            t.join(5)


def send(raw: bytes, then_stall=False):
    def script(conn, server):
        conn.sendall(raw)
        if then_stall:
            server.stall()
    return script


class LoopbackTransport(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if shutil.which("openssl") is None:
            raise unittest.SkipTest("openssl CLI is required to create temporary test certificates")
        cls.tmp = tempfile.TemporaryDirectory()
        d = Path(cls.tmp.name)
        _make_ca(d, "ca")
        _make_ca(d, "rogue")
        _make_leaf(d, "ca", HOST, "leaf")
        _make_leaf(d, "ca", "other.test", "mismatch")
        _make_leaf(d, "rogue", HOST, "untrusted")
        cls.certdir = d
        cls.client_ctx = ssl.create_default_context(cafile=str(d / "ca.pem"))

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def setUp(self):
        self.servers = []
        patches = [
            # Test servers listen on ephemeral ports; production accepts 443.
            mock.patch.object(gf, "ALLOWED_PORTS", range(1, 65536)),
            mock.patch.object(gf, "_resolve", self._resolve),
            mock.patch.object(gf.ssl, "create_default_context", lambda: self.client_ctx),
        ]
        for p in patches:
            p.start()
            self.addCleanup(p.stop)

    def tearDown(self):
        for s in self.servers:
            s.close()

    @staticmethod
    def _resolve(host, port):
        if host not in (HOST,):
            raise gf.FetchError("dns-failed", "the host could not be resolved")
        return ["127.0.0.1"]

    def serve(self, *scripts, leaf="leaf"):
        server = Server(self.certdir, leaf, scripts)
        self.servers.append(server)
        return server, f"https://{HOST}:{server.port}"

    def assertFetchError(self, code, url, **kwargs):
        with self.assertRaises(gf.FetchError) as caught:
            gf.safe_fetch(url, **kwargs)
        self.assertEqual(caught.exception.code, code)
        self.assertNotIn("127.0.0.1", caught.exception.message)
        return caught.exception

    # Status, headers and body ------------------------------------------------

    def test_content_length_body_and_reported_headers(self):
        server, base = self.serve(send(
            b"HTTP/1.1 200 OK\r\nContent-Type: text/plain\r\nContent-Length: 5\r\n"
            b"X-Content-Type-Options: nosniff\r\nSet-Cookie: a=b\r\nX-Other: y\r\n\r\nhello"))
        result = gf.safe_fetch(base + "/guide.txt?x=1")
        self.assertEqual((result.status, result.body, result.tls_valid, result.redirects), (200, b"hello", True, []))
        self.assertEqual(result.final_url, base + "/guide.txt?x=1")
        self.assertEqual(result.headers, {"content-type": "text/plain", "content-length": "5",
                                          "x-content-type-options": "nosniff"})
        request = server.requests[0].decode("latin-1").lower()
        self.assertTrue(request.startswith("get /guide.txt?x=1 http/1.1\r\n"))
        self.assertIn(f"host: {HOST}:{server.port}", request)
        self.assertIn("user-agent: " + HOSTED_USER_AGENT.lower(), request)
        self.assertIn("accept-encoding: identity", request)
        self.assertIn("connection: close", request)
        self.assertNotIn("cookie", request)
        self.assertNotIn("authorization", request)

    def test_accept_override_and_variation_profile_on_the_wire(self):
        ok = b"HTTP/1.1 200 OK\r\nContent-Length: 2\r\n\r\nok"
        server, base = self.serve(send(ok), send(ok))
        gf.safe_fetch(base + "/a", accept_override="application/dns-json")
        gf.safe_fetch(base + "/b", request_profile="variation-cli")
        first, second = (r.decode("latin-1").lower() for r in server.requests)
        self.assertIn("accept: application/dns-json", first)
        self.assertIn("user-agent: curl/8.4.0", second)
        self.assertNotIn("guidecheck", second)

    def test_non_success_status_is_returned(self):
        _, base = self.serve(send(b"HTTP/1.1 404 Not Found\r\nContent-Length: 4\r\n\r\ngone"))
        result = gf.safe_fetch(base + "/missing")
        self.assertEqual((result.status, result.body), (404, b"gone"))

    def test_close_delimited_body(self):
        _, base = self.serve(send(b"HTTP/1.1 200 OK\r\nContent-Type: text/plain\r\n\r\nuntil close"))
        self.assertEqual(gf.safe_fetch(base + "/").body, b"until close")

    def test_body_at_limit_is_accepted(self):
        body = b"a" * gf.MAX_BYTES
        _, base = self.serve(send(b"HTTP/1.1 200 OK\r\nContent-Length: %d\r\n\r\n" % len(body) + body))
        self.assertEqual(len(gf.safe_fetch(base + "/").body), gf.MAX_BYTES)

    def test_declared_length_over_limit_is_rejected_without_reading(self):
        _, base = self.serve(send(b"HTTP/1.1 200 OK\r\nContent-Length: %d\r\n\r\n" % (gf.MAX_BYTES + 1),
                                  then_stall=True))
        start = time.monotonic()
        self.assertFetchError("too-large", base + "/")
        self.assertLess(time.monotonic() - start, 2)

    def test_undeclared_body_over_limit_is_rejected(self):
        _, base = self.serve(send(b"HTTP/1.1 200 OK\r\n\r\n" + b"a" * (gf.MAX_BYTES + 1)))
        self.assertFetchError("too-large", base + "/")

    def test_body_shorter_than_its_declared_length_is_rejected(self):
        _, base = self.serve(send(b"HTTP/1.1 200 OK\r\nContent-Length: 100\r\n\r\nten bytes."))
        self.assertFetchError("read-failed", base + "/")

    def test_interim_responses_and_headers_count_toward_the_budget(self):
        interim = b"HTTP/1.1 100 Continue\r\n" + b"X-Pad: " + b"a" * 4000 + b"\r\n\r\n"
        with mock.patch.object(gf, "MAX_BYTES", 4096), mock.patch.object(gf, "MAX_HEAD_BYTES", 16384):
            _, base = self.serve(send(interim * 12 + b"HTTP/1.1 200 OK\r\nContent-Length: 2\r\n\r\nok"))
            self.assertFetchError("too-large", base + "/")
            _, base = self.serve(send(interim * 2 + b"HTTP/1.1 200 OK\r\nContent-Length: 2\r\n\r\nok"))
            self.assertEqual(gf.safe_fetch(base + "/").body, b"ok")

    # Chunked framing and trailers ---------------------------------------------

    def test_chunked_body_with_trailers(self):
        _, base = self.serve(send(
            b"HTTP/1.1 200 OK\r\nTransfer-Encoding: chunked\r\nContent-Type: text/plain\r\n\r\n"
            b"5;ext=1\r\nhello\r\n6\r\n world\r\n0\r\nX-Trailer: t\r\nContent-Type: text/html\r\n\r\n"))
        result = gf.safe_fetch(base + "/")
        self.assertEqual(result.body, b"hello world")
        self.assertEqual(result.headers, {"content-type": "text/plain"})

    def test_chunked_body_over_limit_is_rejected(self):
        half = gf.MAX_BYTES // 2 + 1
        chunk = b"%x\r\n" % half + b"a" * half + b"\r\n"
        _, base = self.serve(send(b"HTTP/1.1 200 OK\r\nTransfer-Encoding: chunked\r\n\r\n" + chunk + chunk
                                  + b"0\r\n\r\n"))
        self.assertFetchError("too-large", base + "/")

    def test_truncated_chunk_is_a_sanitized_read_failure(self):
        _, base = self.serve(send(b"HTTP/1.1 200 OK\r\nTransfer-Encoding: chunked\r\n\r\n10\r\nabc"))
        self.assertFetchError("read-failed", base + "/")

    def test_malformed_chunk_size_is_a_sanitized_read_failure(self):
        _, base = self.serve(send(b"HTTP/1.1 200 OK\r\nTransfer-Encoding: chunked\r\n\r\nzz\r\nabc\r\n0\r\n\r\n"))
        self.assertFetchError("read-failed", base + "/")

    # Malformed status and headers ----------------------------------------------

    def test_malformed_status_line_is_a_sanitized_read_failure(self):
        _, base = self.serve(send(b"HTTX/1.1 200 OK\r\n\r\n"))
        self.assertFetchError("read-failed", base + "/")

    def test_oversized_header_line_is_a_sanitized_read_failure(self):
        _, base = self.serve(send(b"HTTP/1.1 200 OK\r\nX-Long: " + b"a" * 70000 + b"\r\n\r\nbody"))
        self.assertFetchError("read-failed", base + "/")

    def test_too_many_headers_is_a_sanitized_read_failure(self):
        headers = b"".join(b"X-%d: v\r\n" % i for i in range(150))
        _, base = self.serve(send(b"HTTP/1.1 200 OK\r\n" + headers + b"\r\nbody"))
        self.assertFetchError("read-failed", base + "/")

    def test_connection_closed_before_status_is_a_read_failure(self):
        _, base = self.serve(send(b""))
        self.assertFetchError("read-failed", base + "/")

    # Redirects ----------------------------------------------------------------

    def test_redirect_uses_a_fresh_connection_without_reading_the_redirect_body(self):
        server, base = self.serve(
            send(b"HTTP/1.1 302 Found\r\nLocation: /final\r\nContent-Length: 1000000000\r\n\r\npartial",
                 then_stall=True),
            send(b"HTTP/1.1 200 OK\r\nContent-Length: 4\r\n\r\ndone"))
        start = time.monotonic()
        result = gf.safe_fetch(base + "/start")
        self.assertLess(time.monotonic() - start, 2)
        self.assertEqual(result.body, b"done")
        self.assertEqual(result.redirects, [{"from": base + "/start", "to": base + "/final", "status": 302}])
        self.assertEqual(server.connections, 2)

    def test_redirect_to_another_host_is_rejected_before_connecting(self):
        server, base = self.serve(send(b"HTTP/1.1 301 Moved\r\nLocation: https://elsewhere.example/\r\n\r\n"))
        self.assertFetchError("cross-host-redirect", base + "/")
        self.assertEqual(server.connections, 1)

    # TLS ----------------------------------------------------------------------

    def test_untrusted_certificate_is_rejected(self):
        server, base = self.serve(send(b"HTTP/1.1 200 OK\r\n\r\n"), leaf="untrusted")
        self.assertFetchError("tls", base + "/")
        self.assertEqual(server.requests, [])

    def test_hostname_mismatch_is_rejected(self):
        server, base = self.serve(send(b"HTTP/1.1 200 OK\r\n\r\n"), leaf="mismatch")
        self.assertFetchError("tls", base + "/")
        self.assertEqual(server.requests, [])

    # Remaining-budget socket timeouts -----------------------------------------
    # TOTAL_DEADLINE is shortened so the per-operation ceiling (5 s) would
    # otherwise dominate; each case must end close to the shortened budget.

    def _bounded(self, url, budget=0.6, limit=1.6):
        with mock.patch.object(gf, "TOTAL_DEADLINE", budget):
            start = time.monotonic()
            self.assertFetchError("timeout", url)
            elapsed = time.monotonic() - start
        self.assertLess(elapsed, limit)
        return elapsed

    def test_expired_budget_does_not_connect(self):
        server, base = self.serve(send(b"HTTP/1.1 200 OK\r\n\r\n"))
        with mock.patch.object(gf, "TOTAL_DEADLINE", 0):
            self.assertFetchError("timeout", base + "/")
        time.sleep(0.05)
        self.assertEqual(server.connections, 0)

    def test_stalled_handshake_is_bounded_by_remaining_budget(self):
        _, base = self.serve(None, leaf=None)
        self._bounded(base + "/")

    def test_stalled_status_line_is_bounded_by_remaining_budget(self):
        _, base = self.serve(lambda conn, server: server.stall())
        self._bounded(base + "/")

    def test_stalled_headers_are_bounded_by_remaining_budget(self):
        _, base = self.serve(send(b"HTTP/1.1 200 OK\r\nContent-Type: text/plain\r\n", then_stall=True))
        self._bounded(base + "/")

    def test_stalled_body_is_bounded_by_remaining_budget(self):
        _, base = self.serve(send(b"HTTP/1.1 200 OK\r\nContent-Length: 100\r\n\r\npartial", then_stall=True))
        self._bounded(base + "/")

    def test_stalled_chunk_is_bounded_by_remaining_budget(self):
        _, base = self.serve(send(b"HTTP/1.1 200 OK\r\nTransfer-Encoding: chunked\r\n\r\n5\r\nhel",
                                  then_stall=True))
        self._bounded(base + "/")

    def test_stalled_trailer_is_bounded_by_remaining_budget(self):
        _, base = self.serve(send(b"HTTP/1.1 200 OK\r\nTransfer-Encoding: chunked\r\n\r\n2\r\nok\r\n0\r\nX-T: 1\r\n",
                                  then_stall=True))
        self._bounded(base + "/")

    def test_stalled_redirect_target_uses_what_is_left(self):
        _, base = self.serve(
            lambda conn, server: (time.sleep(0.3), conn.sendall(b"HTTP/1.1 302 Found\r\nLocation: /next\r\n\r\n")),
            lambda conn, server: server.stall())
        # 0.3 s goes to the first hop, so the second must stop near 0.8 s total.
        self.assertLess(self._bounded(base + "/", budget=0.8, limit=1.6), 1.6)

    # Caller deadline (SEC-003 slice 5) ----------------------------------------

    def test_caller_deadline_bounds_a_stall(self):
        _, base = self.serve(send(b"HTTP/1.1 200 OK\r\nContent-Length: 100\r\n\r\npartial", then_stall=True))
        start = time.monotonic()
        self.assertFetchError("timeout", base + "/", deadline=start + 0.6)
        self.assertLess(time.monotonic() - start, 1.6)

    def test_expired_caller_deadline_does_not_connect(self):
        server, base = self.serve(send(b"HTTP/1.1 200 OK\r\n\r\n"))
        self.assertFetchError("timeout", base + "/", deadline=time.monotonic() - 1)
        time.sleep(0.05)
        self.assertEqual(server.connections, 0)

    def test_invalid_caller_deadline_is_refused(self):
        server, base = self.serve(send(b"HTTP/1.1 200 OK\r\n\r\n"))
        for bad in (float("nan"), float("inf"), "soon", True):
            self.assertFetchError("timeout", base + "/", deadline=bad)
        time.sleep(0.05)
        self.assertEqual(server.connections, 0)

    def test_later_caller_deadline_keeps_total_deadline(self):
        _, base = self.serve(lambda conn, server: server.stall())
        with mock.patch.object(gf, "TOTAL_DEADLINE", 0.6):
            start = time.monotonic()
            self.assertFetchError("timeout", base + "/", deadline=start + 60)
        self.assertLess(time.monotonic() - start, 1.6)

    def test_caller_deadline_with_ample_time_succeeds(self):
        _, base = self.serve(send(b"HTTP/1.1 200 OK\r\nContent-Length: 2\r\n\r\nok"))
        self.assertEqual(gf.safe_fetch(base + "/", deadline=time.monotonic() + 5).body, b"ok")


if __name__ == "__main__":
    unittest.main(verbosity=2)
