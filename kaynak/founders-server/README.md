# Ardora Founders + Member Club service V9.1 (development only)

Python 3.11+ reference backend: standard library plus `cryptography` (requirements.txt). SQLite, no network calls; every Shopify / SMS / email action is queued in the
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
| localinv.py V9.0 | Every change needs a request id; value ledger per movement; reservations, payment and handover as separate states; partial refunds; tax and net breakdowns |
| staffauth.py, vault.py | V9.0: staff sign-in (90-day keys, TOTP for owners, sessions, limits); AES-256-GCM helper |
| backup.py | V9.0: encrypted backup, verify, restore into an empty folder, age check, prune |
| service.py | V9.1: wires every module to one data folder, checks production settings, runs due jobs (daily work, backup every 6 h, weekly restore test), health |
| edge_server.py | V9.1: public HTTP side: Shopify webhooks, signed app proxy, /healthz. Behind a TLS proxy |
| localmember.py, localerrors.py | V9.1: links a local sale to a verified member (10-minute member code or 30-day claim code); local orders give the same rights as online ones |
| localinv.py V9.1 | Lots with expiry, first expired first out, recall with the list of affected sales, starting stock budget |
| rules.py | V9.1: commercial rules the owner approved, and the ones still pending (not active) |
| backup_job.py | V9.1: scheduled backup, verified second copy, retention, restore test |

Lasting panel database: `python3 admin_server.py --db /data/owner.db --init-owner NAME` (see .env.example). Throw-away demo: `--demo`. Panel plus every module on one folder: `python3 admin_server.py --data /data --init-owner NAME`; public side: `python3 service.py --data /data`. After a restore start it once with `--after-restore`.

Secrets only from the environment: SHOPIFY_API_KEY, SHOPIFY_API_SECRET, SHOP_DOMAIN, PHONE_PEPPER, PRINT_KEY (32+ bytes in production), ARDORA_SECRET_KEY, ARDORA_BACKUP_KEY.

Run the tests:

    python3 -m unittest test_founders test_founders_owner test_founders_v7 test_founders_v8 test_loyalty test_ops test_rewards test_v81   # 216
    python3 -m unittest -v test_v82                                                                                                  # 47
    python3 -m unittest discover -p "test_*.py"                                                                                      # 670 (V9.1)
    node tests_js/localinv.test.js     # V8.9: Python = JS parity of Local Inventory (RANDOM=300 scenarios by default)
    node tests_js/panel.test.js        # owner panel, Playwright + axe (needs build_panel.py first)
    python3 tools/repro_v90.py .       # V9.0: audit findings F01-F08, expected 0 of 10
    python3 tools/restore_drill.py     # V9.0: backup, delete, restore, compare (add --v89 / --v90 <older server folder> for the rollback part)
    python3 tools/dr_scenarios.py      # V9.1: lost server, copies from different moments, power cut, damaged files
    python3 tools/routing_sim.py       # V9.1: where orders go, one mixed day of online and local sales
    python3 tools/db_compare.py --out r.json [--pg "..."]   # V9.1: SQLite against PostgreSQL, same workload
