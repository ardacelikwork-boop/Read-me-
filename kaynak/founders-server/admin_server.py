"""V8.7 local owner panel server (development only, stdlib). V8.9 adds the Local Inventory API (/api/local/*).

Serves the owner/operations panel and a JSON API over opsadmin.OpsStore. It refuses to listen on anything but
127.0.0.1/::1 (owner_console.assert_local_bind). Every API call needs a staff bearer token; write calls also need
Content-Type application/json and the X-Ardora-Ops header (blocks plain cross-site form posts), and a matching
Origin when the browser sends one. Responses carry noindex, no-store and a strict CSP. Errors are short JSON with no
stack traces. There is no Shopify, Selfnamed, email, SMS or payment connection in this process.

Run a throw-away demo:  python3 admin_server.py --demo [--port 8787]
  -> creates a temp database, seeds the 9 reference SKUs (draft scenario costs), the synthetic card pool and
     prints one owner, one operator and one viewer token for this run only.
"""
import argparse
import json
import os
import re
import sys
import tempfile
import traceback
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

import localinv as LI
import memberops as MO
import opsadmin as O
import profit as PF
from owner_console import assert_local_bind

HERE = os.path.dirname(os.path.abspath(__file__))
MAX_BODY = 256 * 1024
CSP = ("default-src 'self'; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; "
       "connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'")


def load_json(name, default=None):
    p = os.path.join(HERE, "web", "data", name)
    if os.path.exists(p):
        with open(p, encoding="utf-8") as f:
            return json.load(f)
    return default


class App:
    def __init__(self, store, panel_path=None):
        self.s = store
        self.li = LI.LocalInventory(store)   # V8.9: own physical stock, separate tables, never Selfnamed
        self.panel_path = panel_path or os.path.join(HERE, "dist", "ardora-v8.9-owner-panel.html")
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
            if path.startswith("/api/local/"):
                return self.route_local_get(path, query, token)
            raise O.NotFound("not_found", "unknown endpoint")
        if method != "POST":
            raise O.OpsError("method_not_allowed")
        b = body
        if path.startswith("/api/local/"):
            return self.route_local_post(path, token, b)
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
            return 200, li.update_item(token, x.group(1), b.get("changes"), b.get("expected_version"))
        x = m(r"/api/local/sales/(LS-\d{6})/(complete|cancel|refund)", path)
        if x:
            return 200, li.sale_action(token, x.group(1), x.group(2), b)
        raise O.NotFound("not_found", "unknown endpoint")


def make_handler(app):
    class H(BaseHTTPRequestHandler):
        server_version = "ArdoraOps"
        sys_version = ""

        def log_message(self, fmt, *args):  # no request logs with tokens or query strings
            return

        def _send(self, status, payload, ctype="application/json; charset=utf-8"):
            data = payload if isinstance(payload, bytes) else json.dumps(payload).encode()
            self.send_response(status)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Robots-Tag", "noindex, nofollow")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header("Content-Security-Policy", CSP)
            self.end_headers()
            self.wfile.write(data)

        def _static(self, path):
            if path in ("/", "/index.html"):
                try:
                    with open(app.panel_path, encoding="utf-8") as f:
                        html = f.read()
                except OSError:
                    return self._send(500, {"error": "panel_not_built"})
                html = html.replace('<meta name="ardora-mode" content="demo">', '<meta name="ardora-mode" content="server">', 1)
                return self._send(200, html.encode(), "text/html; charset=utf-8")
            if path == "/robots.txt":
                return self._send(200, b"User-agent: *\nDisallow: /\n", "text/plain")
            return self._send(404, {"error": "not_found"})

        def _handle(self, method):
            u = urlparse(self.path)
            if not u.path.startswith("/api/"):
                if method != "GET":
                    return self._send(405, {"error": "method_not_allowed"})
                return self._static(u.path)
            auth = self.headers.get("Authorization", "")
            token = auth[7:] if auth.startswith("Bearer ") else None
            body = {}
            if method == "POST":
                if self.headers.get("Content-Type", "").split(";")[0].strip() != "application/json" or \
                        self.headers.get("X-Ardora-Ops") != "1":
                    return self._send(415, {"error": "json_and_header_required"})
                origin = self.headers.get("Origin")
                if origin and origin != "http://" + (self.headers.get("Host") or ""):
                    return self._send(403, {"error": "bad_origin"})
                try:
                    n = int(self.headers.get("Content-Length") or 0)
                except ValueError:
                    n = -1
                if n < 0 or n > MAX_BODY:
                    return self._send(413, {"error": "body_too_large"})
                try:
                    body = json.loads(self.rfile.read(n) or b"{}")
                    if not isinstance(body, dict):
                        raise ValueError
                except ValueError:
                    return self._send(400, {"error": "invalid_json"})
            try:
                if u.path == "/api/health":
                    status, out = app.route(method, u.path, {}, None, body)
                else:
                    status, out = app.route(method, u.path, parse_qs(u.query), token, body)
                return self._send(status, out)
            except O.OpsError as e:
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
    s = O.OpsStore(os.path.join(workdir, "ops-demo.db"), shop)
    owner = s.bootstrap_owner()
    tokens = {"owner": owner, "operator": s.add_staff(owner, "operator-demo", "operator"),
              "viewer": s.add_staff(owner, "viewer-demo", "viewer")}
    s.seed_catalog(owner)
    s.card_pool_create(owner)
    LI.LocalInventory(s).seed_demo(owner)   # synthetic local stock (3 SKUs, 25 units), no real purchase
    return s, tokens


def serve(store, host="127.0.0.1", port=8787):
    assert_local_bind(host)
    httpd = ThreadingHTTPServer((host, port), make_handler(App(store)))
    return httpd


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--demo", action="store_true", help="throw-away demo database with synthetic data")
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8787)
    ap.add_argument("--tokens-file", help="write this run's demo tokens to a local file (never commit it)")
    a = ap.parse_args(argv)
    if not a.demo:
        print("Only --demo is available in V8.7 (no real store connection).", file=sys.stderr)
        return 2
    store, tokens = demo_store()
    httpd = serve(store, a.host, a.port)
    if a.tokens_file:
        with open(a.tokens_file, "w", encoding="utf-8") as f:
            json.dump(tokens, f)
    print(f"Ardora owner panel (local simulation): http://{a.host}:{httpd.server_port}/")
    for role, t in tokens.items():
        print(f"  {role:8s} token: {t}")
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
