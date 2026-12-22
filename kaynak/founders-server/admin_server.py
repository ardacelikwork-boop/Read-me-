"""Owner panel server (V8.7 panel, V8.9 Local Inventory, V9.0 sign-in and hardening). Standard library HTTP.

It listens on 127.0.0.1/::1 only (owner_console.assert_local_bind). For access from other devices a TLS reverse proxy on
the same machine is needed; ARDORA_PUBLIC_ORIGIN then names the one https address that is accepted.

Sign-in (staffauth.py): access key + second step -> session in an HttpOnly, SameSite=Strict cookie. Access keys and
Authorization headers are not accepted for anything else. Every change also needs Content-Type application/json, the
X-Ardora-Ops header, the session's X-CSRF-Token and, when the browser sends one, a matching Origin. Unknown Host names
are refused (DNS rebinding). Scripts run only with the per-response CSP nonce. Errors carry no internals.
There is no Shopify, Selfnamed, email, SMS or payment connection in this process.

Throw-away demo:    python3 admin_server.py --demo [--port 8787]
Lasting database:   python3 admin_server.py --db /path/ops.db [--init-owner arda]
                    needs SHOP_DOMAIN and ARDORA_SECRET_KEY; ARDORA_ENV=production also needs ARDORA_PUBLIC_ORIGIN
"""
import argparse
import json
import os
import re
import secrets
import sys
import tempfile
import time
import traceback
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

import localinv as LI
import memberops as MO
import opsadmin as O
import profit as PF
import staffauth as SA
import vault as V
from owner_console import assert_local_bind

HERE = os.path.dirname(os.path.abspath(__file__))
MAX_BODY = 256 * 1024
CSP = ("default-src 'self'; script-src 'nonce-%s'; object-src 'none'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; "
       "connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'")


def load_json(name, default=None):
    p = os.path.join(HERE, "web", "data", name)
    if os.path.exists(p):
        with open(p, encoding="utf-8") as f:
            return json.load(f)
    return default


class App:
    def __init__(self, store, panel_path=None, services=None):
        self.s = store
        self.sv = services                   # V9.1 service.Services: member rights of a linked sale, worker health
        self.li = LI.LocalInventory(store)   # V8.9: own physical stock, separate tables, never Selfnamed
        self.panel_path = panel_path or os.path.join(HERE, "dist", "ardora-v9.1-owner-panel.html")
        self._members = None

    def members(self):
        if self._members is None:
            self._members = MO.build()
        return self._members

    def route(self, method, path, query, token, body):
        s = self.s
        m = re.fullmatch
        if method == "GET":
            if path == "/api/health":
                return 200, {"ok": True, "mode": "local-simulation", "shopify": "disconnected"}
            if path == "/api/whoami":
                return 200, s.whoami(token)
            if path == "/api/staff":
                return 200, s.auth.staff(token)
            if path == "/api/products":
                return 200, s.products(token)
            if path == "/api/rules":
                return 200, s.rules(token)
            if path == "/api/cards":
                return 200, s.cards(token)
            if path == "/api/audit":
                return 200, s.audit_log(token, int(query.get("limit", ["200"])[0]))
            if path == "/api/history":
                return 200, s.history(token, query.get("entity", [""])[0], query.get("key", [""])[0])
            if path == "/api/snapshot":
                return 200, s.snapshot(token)
            if path == "/api/report":
                return 200, {"html": s.report_html(token)}
            if path == "/api/members":
                s.whoami(token)
                return 200, self.members()
            if path == "/api/profit/scenarios":
                s.whoami(token)
                return 200, PF.scenario_book()
            if path in ("/api/launch", "/api/media", "/api/seo"):
                s.whoami(token)
                return 200, load_json(path.rsplit("/", 1)[1] + ".json", {})
            if path == "/api/system":
                s._require(s.authenticate(token), "staff", "system.health", None)
                return 200, self.sv.health() if self.sv else {"ok": None, "problems": ["worker_not_connected"]}
            if path.startswith("/api/local/"):
                return self.route_local_get(path, query, token)
            raise O.NotFound("not_found", "unknown endpoint")
        if method != "POST":
            raise O.OpsError("method_not_allowed")
        b = body
        if path.startswith("/api/local/"):
            return self.route_local_post(path, token, b)
        if path == "/api/session/logout":
            return 200, s.auth.logout(token)
        if path == "/api/staff":
            return 200, {"staff_id": b.get("staff_id"), "key": s.add_staff(token, b.get("staff_id"), b.get("role"))}
        x = m(r"/api/staff/([a-z][a-z0-9-]{2,40})/(rotate_key|deactivate|reset_mfa|end_sessions)", path)
        if x:
            return 200, s.auth.staff_action(token, x.group(1), x.group(2))
        if path == "/api/profit/calculate":
            s.whoami(token)
            try:
                return 200, PF.calculate(b.get("input"))
            except PF.ProfitError as e:
                raise O.Invalid("invalid_input", e.message, {e.field: e.message})
        if path == "/api/import/dry_run":
            return 200, s.import_dry_run(token, b.get("csv"))
        if path == "/api/import/apply":
            return 200, s.import_apply(token, b.get("plan_id"), b.get("plan_hash"))
        if path == "/api/cards/reserve":
            return 200, s.card_reserve(token, b.get("order_ref"), b.get("customer_ref"), b.get("phone_verified"))
        x = m(r"/api/products/([A-Z0-9]{3,12})(/rollback)?", path)
        if x:
            if x.group(2):
                return 200, s.rollback_product(token, x.group(1), b.get("to_version"), b.get("expected_version"))
            return 200, s.update_product(token, x.group(1), b.get("changes"), b.get("expected_version"), b.get("reason", ""))
        x = m(r"/api/rules/([a-z0-9-]{3,41})(?:/(submit|approve_demo|reject|activate|rollback|reserve_sim))?", path)
        if x:
            rid, act = x.group(1), x.group(2)
            ev = b.get("expected_version")
            if act is None:
                return 200, s.save_rule(token, rid, b.get("data") or {}, ev)
            if act == "submit":
                return 200, s.submit_rule(token, rid, ev)
            if act == "approve_demo":
                return 200, s.approve_rule_demo(token, rid, ev)
            if act == "reject":
                return 200, s.reject_rule(token, rid, ev)
            if act == "activate":
                return 200, s.activate_rule(token, rid)
            if act == "rollback":
                return 200, s.rollback_rule(token, rid, b.get("to_version"), ev)
            return 200, s.reserve_reward(token, rid, b.get("qty", 1))
        x = m(r"/api/cards/(\d{1,3})/(advance|release|flag|activate_sim)", path)
        if x:
            n, act = int(x.group(1)), x.group(2)
            if act == "advance":
                return 200, s.card_advance(token, n, b.get("expected_version"))
            if act == "release":
                return 200, s.card_release(token, n, b.get("expected_version"), b.get("reason"))
            if act == "flag":
                return 200, s.card_flag(token, n, b.get("expected_version"), b.get("to"), b.get("reason"))
            return 200, s.card_activate(token, n, b.get("customer_ref"), b.get("code"))
        raise O.NotFound("not_found", "unknown endpoint")


    # ------------------------------------------------------------------ V8.9 Local Inventory
    def route_local_get(self, path, query, token):
        li, q = self.li, (lambda k, d=None: query.get(k, [d])[0])
        if path == "/api/local/summary":
            return 200, li.summary(token)
        if path == "/api/local/items":
            return 200, li.items(token)
        if path == "/api/local/movements":
            return 200, li.movements(token, q("sku"), q("limit", "200"))
        if path == "/api/local/sales":
            return 200, li.sales(token, q("status"), q("limit", "100"))
        if path == "/api/local/report":
            return 200, li.report(token, q("period"), q("date"))
        if path == "/api/local/check":
            return 200, li.check(token)
        if path == "/api/local/lots":
            return 200, li.lots(token)
        if path == "/api/local/trace":
            return 200, li.trace(token, q("sku"), q("lot"))
        x = re.fullmatch(r"/api/local/sales/(LS-\d{6})/member", path)
        if x:
            cid = li.member_of(token, x.group(1))
            return 200, {"linked": cid is not None, "rights": self.sv.member_view(cid) if self.sv and cid not in (None, "redacted") else None}
        raise O.NotFound("not_found", "unknown endpoint")

    def route_local_post(self, path, token, b):
        li, m = self.li, re.fullmatch
        if path == "/api/local/items":
            return 200, li.create_item(token, b)
        if path == "/api/local/quote":
            return 200, li.quote(token, b)
        if path == "/api/local/sales":
            return 200, li.create_sale(token, b)
        x = m(r"/api/local/items/([A-Z0-9-]{3,22})/adjust", path)
        if x:
            return 200, li.adjust(token, x.group(1), b)
        x = m(r"/api/local/items/([A-Z0-9-]{3,22})", path)
        if x:
            return 200, li.update_item(token, x.group(1), b.get("changes"), b.get("expected_version"), b.get("request_id"))
        if path == "/api/local/budget":
            return 200, li.set_budget(token, b)
        x = m(r"/api/local/items/([A-Z0-9-]{3,22})/recall", path)
        if x:
            return 200, li.recall(token, x.group(1), b)
        x = m(r"/api/local/sales/(LS-\d{6})/(link|claim_code)", path)
        if x:
            return 200, (li.link_sale if x.group(2) == "link" else li.claim_code)(token, x.group(1), b)
        x = m(r"/api/local/sales/(LS-\d{6})/(reserve|pay|complete|cancel|refund)", path)
        if x:
            return 200, li.sale_action(token, x.group(1), x.group(2), b)
        raise O.NotFound("not_found", "unknown endpoint")


class Gate:
    """Per address limit on calls that fail sign-in checks. In memory, so a flood costs no database work."""

    def __init__(self, limit=60, window=300, clock=time.time):
        self.limit, self.window, self.clock, self.seen = limit, window, clock, {}

    def blocked(self, ip):
        start, n = self.seen.get(ip, (0, 0))
        return n >= self.limit and self.clock() - start < self.window

    def fail(self, ip):
        now = self.clock()
        if len(self.seen) > 5000:
            self.seen = {k: v for k, v in self.seen.items() if now - v[0] < self.window}
        start, n = self.seen.get(ip, (now, 0))
        self.seen[ip] = (start, n + 1) if now - start < self.window else (now, 1)


class Server(ThreadingHTTPServer):
    daemon_threads = True
    request_queue_size = 128


def make_handler(app, public_origin=None):
    if public_origin and not re.fullmatch(r"https://[a-z0-9.-]+(:[0-9]+)?", public_origin):
        raise ValueError("ARDORA_PUBLIC_ORIGIN must look like https://panel.example.com")
    cookie = "__Host-ardora" if public_origin else "ardora_session"     # __Host-: https only, this host only
    gate = Gate()

    class H(BaseHTTPRequestHandler):
        server_version = "ArdoraOps"
        sys_version = ""
        timeout = 15           # a stalled client can't hold a thread

        def log_message(self, fmt, *args):  # no request logs with tokens or query strings
            return

        def _send(self, status, payload, ctype="application/json; charset=utf-8", nonce="none", headers=()):
            data = payload if isinstance(payload, bytes) else json.dumps(payload).encode()
            self.send_response(status)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Robots-Tag", "noindex, nofollow")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
            self.send_header("Cross-Origin-Opener-Policy", "same-origin")
            self.send_header("Content-Security-Policy", CSP % nonce)
            if public_origin:
                self.send_header("Strict-Transport-Security", "max-age=31536000")
            for k, v in headers:
                self.send_header(k, v)
            self.end_headers()
            self.wfile.write(data)

        def _origin(self):
            return public_origin or "http://" + (self.headers.get("Host") or "")

        def _host_ok(self):
            host = self.headers.get("Host") or ""
            if public_origin:
                return "https://" + host == public_origin and self.headers.get("X-Forwarded-Proto") == "https"
            return host in {f"{h}:{self.server.server_port}" for h in ("127.0.0.1", "localhost", "[::1]")}

        def _ip(self):
            """Behind the proxy: the address the proxy itself added (last entry); a client can't choose it."""
            if public_origin:
                return (self.headers.get("X-Forwarded-For") or "").split(",")[-1].strip()[:60] or "unknown"
            return self.client_address[0]

        def _session(self):
            for part in (self.headers.get("Cookie") or "").split(";"):
                k, _, v = part.strip().partition("=")
                if k == cookie and v.startswith(SA.SESSION_PREFIX) and len(v) < 200:
                    return v
            return None

        def _cookie(self, value, age):
            return ("Set-Cookie", f"{cookie}={value}; Path=/; HttpOnly; SameSite=Strict; Max-Age={age}" + ("; Secure" if public_origin else ""))

        def _static(self, path):
            if path in ("/", "/index.html"):
                try:
                    with open(app.panel_path, encoding="utf-8") as f:
                        html = f.read()
                except OSError:
                    return self._send(500, {"error": "panel_not_built"})
                html = html.replace('<meta name="ardora-mode" content="demo">', '<meta name="ardora-mode" content="server">', 1)
                nonce = secrets.token_urlsafe(18)
                html = re.sub(r"<script(?=[ >])", f'<script nonce="{nonce}"', html)
                return self._send(200, html.encode(), "text/html; charset=utf-8", nonce=nonce)
            if path == "/robots.txt":
                return self._send(200, b"User-agent: *\nDisallow: /\n", "text/plain")
            return self._send(404, {"error": "not_found"})

        def _body(self):
            """-> (body, None) or (None, (status, error))"""
            if self.headers.get("Content-Type", "").split(";")[0].strip() != "application/json" or \
                    self.headers.get("X-Ardora-Ops") != "1":
                return None, (415, "json_and_header_required")
            origin = self.headers.get("Origin")
            if origin and origin != self._origin():
                return None, (403, "bad_origin")
            try:
                n = int(self.headers.get("Content-Length") or 0)
            except ValueError:
                n = -1
            if n < 0 or n > MAX_BODY:
                return None, (413, "body_too_large")
            try:
                body = json.loads(self.rfile.read(n) or b"{}")
            except ValueError:
                return None, (400, "invalid_json")
            return (body, None) if isinstance(body, dict) else (None, (400, "invalid_json"))

        def _handle(self, method):
            if not self._host_ok():
                self.close_connection = True
                return self._send(421, {"error": "unknown_host"})
            u = urlparse(self.path)
            if not u.path.startswith("/api/"):
                if method != "GET":
                    return self._send(405, {"error": "method_not_allowed"})
                return self._static(u.path)
            body, ip, sess = {}, self._ip(), self._session()
            if method == "POST":
                body, bad = self._body()
                if bad:
                    self.close_connection = True
                    return self._send(bad[0], {"error": bad[1]})
            try:
                if u.path == "/api/health":
                    return self._send(200, app.route(method, u.path, {}, None, body)[1])
                if gate.blocked(ip):
                    return self._send(429, {"error": "too_many_attempts", "message": "too many failed calls; try again later"})
                if u.path == "/api/session/login" and method == "POST":
                    out = app.s.auth.login(body.get("staff_id"), body.get("key"), body.get("code"), ip)
                    token = out.pop("session", None)
                    return self._send(200, out, headers=[self._cookie(token, SA.ABSOLUTE)] if token else ())
                if sess is None:
                    return self._send(401, {"error": "unauthorized", "message": "login required"})
                if method == "POST" and not secrets.compare_digest((self.headers.get("X-CSRF-Token") or "").encode(), SA.csrf_for(sess).encode()):
                    return self._send(403, {"error": "bad_csrf_token", "message": "reload the page"})
                status, out = app.route(method, u.path, parse_qs(u.query), sess, body)
                if u.path == "/api/whoami":
                    out = dict(out, csrf=SA.csrf_for(sess))
                return self._send(status, out, headers=[self._cookie("", 0)] if u.path == "/api/session/logout" else ())
            except O.OpsError as e:
                if e.status == 401:
                    gate.fail(ip)
                return self._send(e.status, {"error": e.code, "message": O.redact(e.message), "fields": O.redact(e.fields)})
            except Exception:  # never leak internals
                if os.environ.get("ARDORA_DEBUG") == "1":
                    traceback.print_exc()
                return self._send(500, {"error": "internal"})

        def do_GET(self):
            self._handle("GET")

        def do_POST(self):
            self._handle("POST")

        def do_PUT(self):
            self._send(405, {"error": "method_not_allowed"})

        do_DELETE = do_PATCH = do_PUT

    return H


def demo_store(workdir=None, shop="ardora-dev.myshopify.com"):
    workdir = workdir or tempfile.mkdtemp(prefix="ardora-ops-")
    s = O.OpsStore(os.path.join(workdir, "ops-demo.db"), shop, secret_key=os.urandom(32))
    owner = s.bootstrap_owner()
    tokens = {"owner": owner, "operator": s.add_staff(owner, "operator-demo", "operator"),
              "viewer": s.add_staff(owner, "viewer-demo", "viewer")}
    s.seed_catalog(owner)
    s.card_pool_create(owner)
    LI.LocalInventory(s).seed_demo(owner)   # synthetic local stock (3 SKUs, 25 units), no real purchase
    return s, tokens


def serve(store, host="127.0.0.1", port=8787, public_origin=None, services=None):
    assert_local_bind(host)
    if store.env == "production" and not public_origin:
        raise ValueError("production needs ARDORA_PUBLIC_ORIGIN (the https address of the TLS proxy)")
    httpd = Server((host, port), make_handler(App(store, services=services), public_origin))
    httpd.daemon_threads = True
    return httpd


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--demo", action="store_true", help="throw-away demo database with synthetic data")
    ap.add_argument("--db", help="lasting database file (created on first use)")
    ap.add_argument("--data", help="folder of service.py with all databases (instead of --db)")
    ap.add_argument("--init-owner", metavar="STAFF_ID", help="with --db or --data: create the first owner and print the access key once")
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8787)
    ap.add_argument("--tokens-file", help="demo only: write this run's demo keys to a local file (never commit it)")
    a = ap.parse_args(argv)
    env = os.environ.get("ARDORA_ENV", "development")
    if sum(map(bool, (a.demo, a.db, a.data))) != 1 or (a.demo and env == "production"):
        print("Use one of --demo (never in production), --data FOLDER or --db PATH.", file=sys.stderr)
        return 2
    services = None
    try:
        if a.demo:
            store, keys = demo_store()
        elif a.data:
            import service                 # here, because service.py is not needed for the other two ways to start
            os.umask(0o077)
            services = service.Services(a.data)
            store = services.store
            keys = {a.init_owner: store.bootstrap_owner(a.init_owner)} if a.init_owner else {}
        else:
            os.umask(0o077)            # the database and its -wal file are readable by this user only
            store = O.OpsStore(a.db, os.environ.get("SHOP_DOMAIN", ""), env=env, secret_key=V.load_key(os.environ.get("ARDORA_SECRET_KEY")))
            keys = {a.init_owner: store.bootstrap_owner(a.init_owner)} if a.init_owner else {}
        httpd = serve(store, a.host, a.port, os.environ.get("ARDORA_PUBLIC_ORIGIN") or None, services)
    except (V.VaultError, ValueError, RuntimeError, O.OpsError) as e:
        print("Not started:", e, file=sys.stderr)
        return 2
    if a.tokens_file and a.demo:
        with open(os.open(a.tokens_file, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w", encoding="utf-8") as f:
            json.dump(keys, f)
    print(f"Ardora owner panel (Shopify and Selfnamed disconnected): http://{a.host}:{httpd.server_port}/", flush=True)
    for who, k in keys.items():
        name = who + "-demo" if a.demo else who
        print(f"  staff id: {name:16s} access key (shown once): {k}", flush=True)
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
