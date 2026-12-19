# Ardora Founders + Member Club service V8.5 (development only)

Standard-library Python 3.11+ reference backend. SQLite, no network calls; every Shopify / SMS / email action is queued in the
`outbox` table and sent only by `outbox.py` with real adapters (not configured here).

| Module | What it does |
|---|---|
| founders.py | Founders 100 membership, phone verification, card stock (encrypted activation numbers until printing), activation, counter reconcile, phone change, admin API + roles |
| rewards.py | Monthly Rewards: tiers, segments, campaigns (draft -> approved -> active / paused), one reward per month and per person, budgets, reminders |
| inventory.py | Ardora reward inventory: gifts, costs, stock, reservations, 3D capacity, alerts, production/purchase suggestions, CSV template |
| milestones.py | Founders Milestone Rewards on lifetime net spend ($250..$5,000 drafts), consent-based attach, revoke/reinstate, surprise gifts |
| gift_policy.py | Gift class minimums, cart offers (consent), check of $0 gift lines in paid orders |
| support.py | Support tickets ARD-XXXXXX, human request, SLA escalation, redaction, email queue |
| admin.py | Read-only owner overview (customers, rewards, gifts, support, profitability with missing-input reporting) |
| ops.py | Order cost model, local stock, single-parcel routing (Model D, not final) |
| outbox.py | Outbox worker (lease, retry, dead letter, reconcile) |
| adapters.py | Fakes for local tests + signed app proxy router |
| drops.py | Ritual Drops (V8.3 RD; V8.5: privilege levels Keepsake/Vanity/Atelier/Signature, no colour classes) |
| migrations.py | V8.5: versioned schema steps with checksums (schema_migrations) |
| club.py | V8.5: Member Club ledger: Ritual Points (pending/available/lifetime), badges, passport, backup/restore |
| inbox.py | V8.5: inbound webhook queue (HMAC, de-duplication, per-order ordering, retry, dead letter, replay) |
| security.py | V8.5: MemberGateway (signed app proxy + timestamp, isolation, rate limits, safe errors) |
| owner_console.py | V8.5: owner console simulation (roles, two-step approval, audit, hashed export) |
| catalog.py | V8.5: 7 + 2 catalog record, Selfnamed test adapter (no real calls) |
| checkout_sim.py | V8.5: local checkout simulation through the queue |
| opsadmin.py, admin_server.py | V8.7: owner/operations store and local owner panel server (127.0.0.1 only); build the panel with build_panel.py |
| localinv.py (+ web/localinv.js) | V8.9: Local Inventory: own physical stock (L- SKUs, Selfnamed SKUs refused), receive/decrease/correct, local sales (pickup/hand/Uber), reports, movement history |

Secrets only from the environment: SHOPIFY_API_KEY, SHOPIFY_API_SECRET, SHOP_DOMAIN, PHONE_PEPPER, PRINT_KEY (32+ bytes in production).

Run the tests:

    python3 -m unittest test_founders test_founders_owner test_founders_v7 test_founders_v8 test_loyalty test_ops test_rewards test_v81   # 216
    python3 -m unittest -v test_v82                                                                                                  # 47
    python3 -m unittest discover -p "test_*.py"                                                                                      # 563 (V8.9)
    node tests_js/localinv.test.js     # V8.9: Python = JS parity of Local Inventory (RANDOM=300 scenarios by default)
    node tests_js/panel.test.js        # owner panel, Playwright + axe (needs build_panel.py first)
