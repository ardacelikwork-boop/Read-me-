"""V9.1 public HTTP side: Shopify webhooks and the app proxy (member pages). Only for use behind a TLS proxy on the same machine.

  POST /webhooks/shopify        raw body -> Inbox.receive (signature, shop, size, repeat check), answered before any work is done
  GET|POST /apps/club/...       signed by Shopify -> MemberGateway (customer id only from the signature)
  GET /healthz                  {"ok": true|false}, nothing else
Everything else is 404. The owner panel is a different server on a different host name and is never reachable from here.
Limits: body size, slow clients (10 s), open requests at once, and an address that keeps failing the signature check is refused
before it can write to the database. If the database is busy the answer is 503, so Shopify sends the webhook again."""
import json
import sqlite3
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse

import inbox as I
from admin_server import Gate
from owner_console import assert_local_bind

MAX_OPEN = 40
MAX_PROXY_BODY = 16 * 1024


def make_handler(sv):
    origin = (sv.env.get("ARDORA_EDGE_ORIGIN") or "").rstrip("/") or None
    gate, room = Gate(limit=30), threading.BoundedSemaphore(MAX_OPEN)
    seen = {"at": -1e9, "ok": False}

    class H(BaseHTTPRequestHandler):
        server_version, sys_version, timeout = "Ardora", "", 10

        def log_message(self, fmt, *args):     # queries carry customer ids and signatures: never logged
            return

        def _send(self, status, body, retry=None):
            data = json.dumps(body).encode()
            self.send_response(status)
            for k, v in (("Content-Type", "application/json; charset=utf-8"), ("Content-Length", str(len(data))), ("Cache-Control", "no-store"),
                         ("X-Content-Type-Options", "nosniff"), ("X-Robots-Tag", "noindex"), ("Referrer-Policy", "no-referrer"),
                         ("Content-Security-Policy", "default-src 'none'; frame-ancestors 'none'")):
                self.send_header(k, v)
            if origin:
                self.send_header("Strict-Transport-Security", "max-age=31536000")
            if retry:
                self.send_header("Retry-After", str(retry))
            self.end_headers()
            self.wfile.write(data)

        def _ip(self):
            return (self.headers.get("X-Forwarded-For") or "").split(",")[-1].strip()[:60] or "unknown" if origin else self.client_address[0]

        def _refuse(self, status, error):
            self.close_connection = True       # the unread body is dropped with the connection
            return self._send(status, {"error": error})

        def _read(self, most):
            """-> (body, None) or (None, (status, error))"""
            if self.headers.get("Transfer-Encoding"):
                return None, (411, "length_required")
            try:
                n = int(self.headers.get("Content-Length") or 0)
            except ValueError:
                n = -1
            if n < 0:
                return None, (400, "bad_length")
            return (None, (413, "body_too_large")) if n > most else (self.rfile.read(n), None)

        def _handle(self, method):
            if not room.acquire(blocking=False):
                self.close_connection = True
                return self._send(503, {"error": "busy"}, retry=2)
            try:
                return self._route(method)
            except sqlite3.OperationalError:
                return self._send(503, {"error": "busy"}, retry=5)
            except (TimeoutError, ConnectionError):
                self.close_connection = True
            except Exception:                  # nothing about the inside of the server goes out
                sv.founders.security_event("edge_error", "critical", detail={"path": urlparse(self.path).path[:80]})
                return self._refuse(500, "internal")
            finally:
                room.release()

        def _route(self, method):
            host = self.headers.get("Host") or ""
            if origin and ("https://" + host != origin or self.headers.get("X-Forwarded-Proto") != "https"):
                return self._refuse(421, "unknown_host")
            u, ip = urlparse(self.path), self._ip()
            if u.path == "/healthz" and method == "GET":
                if time.monotonic() - seen["at"] > 30:      # the full check reads whole databases: at most twice a minute
                    seen.update(at=time.monotonic(), ok=sv.health()["ok"])
                return self._send(200, {"ok": seen["ok"]})      # false = look at the alarms; the server itself still answers
            if gate.blocked(ip):
                return self._refuse(429, "too_many_attempts")
            if u.path == "/webhooks/shopify":
                if method != "POST":
                    return self._refuse(405, "method_not_allowed")
                body, bad = self._read(I.MAX_BODY)
                if bad:
                    return self._refuse(*bad)
                out = sv.inbox.receive(body, dict(self.headers.items()))
                if out["http"] == 401:
                    gate.fail(ip)
                return self._send(out["http"], {"status": out["status"]})
            if u.path.startswith("/apps/"):
                body, bad = self._read(MAX_PROXY_BODY)
                if bad:
                    return self._refuse(*bad)
                # no address limit here: these requests come from Shopify's own servers, the limit is per signed-in customer
                status, out = sv.gateway.handle(u.path, u.query, body.decode("utf-8", "replace"), method=method)
                if status == 401 and out.get("error") != "login_required":
                    gate.fail(ip)
                return self._send(status, out)
            return self._refuse(404, "not_found")

        def do_GET(self):
            self._handle("GET")

        def do_POST(self):
            self._handle("POST")

        def do_PUT(self):
            self._refuse(405, "method_not_allowed")

        do_DELETE = do_PATCH = do_OPTIONS = do_PUT

    return H


class Server(ThreadingHTTPServer):
    daemon_threads = True
    request_queue_size = 128         # the default of 5 resets connections when a burst of webhooks arrives


def serve(services, host="127.0.0.1", port=8788):
    assert_local_bind(host)
    return Server((host, port), make_handler(services))
