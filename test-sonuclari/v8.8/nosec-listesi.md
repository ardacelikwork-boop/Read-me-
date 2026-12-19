# Bandit nosec bastırmaları (üretim modülleri, V8.7 kodu = V8.8)

Toplam 30. Örnekleme kontrolü V8_8_DENETIM_VE_TEST_RAPORU.md bölüm 4'te. Satırlar ham:

```text
club.py:483:        assert delta <= 0, "a refund can never add points"  # nosec B101 - invariant, also covered by tests
club.py:798:                cur = db.execute("SELECT * FROM %s WHERE customer_id=?" % t, (cid,))  # nosec B608 - fixed table names
club.py:803:                "SELECT refund_id, order_id, amount_cents, at FROM club_refunds WHERE order_id IN (%s)" % ",".join("?" * len(oids)), oids)] if oids else []  # nosec B608
club.py:818:                n += db.execute("DELETE FROM %s WHERE customer_id=?" % t, (cid,)).rowcount  # nosec B608
club.py:820:                n += db.execute("UPDATE %s SET customer_id=? WHERE customer_id=?" % t, (tomb, cid)).rowcount  # nosec B608
club.py:830:                n += db.execute("DELETE FROM %s" % t).rowcount  # nosec B608 - fixed table names
collection.py:113:                db.execute("INSERT INTO collection_pieces(%s) VALUES (%s)" % (",".join(cols), ",".join("?" * len(cols))),  # nosec B608
collection.py:124:                    db.execute("UPDATE collection_pieces SET %s, updated_at=? WHERE code=?" % ",".join(k + "=?" for k in sets),  # nosec B608
drops.py:132:        db.execute("INSERT INTO drop_pool SELECT month, %s, gift_sku, priority FROM drop_pool_v83" % case)  # nosec B608
drops.py:136:        db.execute("INSERT INTO drop_entitlements(%s) SELECT %s FROM drop_entitlements_v83" % (", ".join(cols), sel))  # nosec B608
founders.py:401:    return {r[1] for r in db.execute("PRAGMA table_info(%s)" % table)}  # nosec B608
founders.py:422:        db.execute("INSERT INTO cards(%s) SELECT %s FROM cards_v8" % (cols, cols))  # nosec B608
founders.py:635:        return db.execute("SELECT COUNT(*) FROM phone_attempts WHERE %s=? AND kind=? AND at>=?" % col,  # nosec B608 - allow-listed column
founders.py:642:            rows = [r[0] for r in db.execute("SELECT at FROM phone_attempts WHERE %s=? AND kind='fail' AND at>=? ORDER BY at" % col,  # nosec B608 - fixed tuple
inventory.py:181:                db.execute("INSERT INTO reward_gifts(%s) VALUES (%s)" % (",".join(cols), ",".join("?" * len(cols))),  # nosec B608
inventory.py:188:                db.execute("UPDATE reward_gifts SET %s, updated_at=? WHERE sku=?" % ",".join(k + "=?" for k in sets),  # nosec B608
inventory.py:315:            cur = db.execute("SELECT %s FROM reward_gifts ORDER BY sku" % ",".join(TEMPLATE_COLUMNS))  # nosec B608
milestones.py:182:        n = self.f._run(lambda db: db.execute("UPDATE %s SET accepted=1, updated_at=? WHERE id=? AND customer_id=? AND status='earned'" % table,  # nosec B608
milestones.py:205:                for aid, sku in db.execute("SELECT id, gift_sku FROM %s WHERE customer_id=? AND status='earned' AND accepted=1 ORDER BY id" % table,  # nosec B608
milestones.py:212:                    db.execute("UPDATE %s SET status='attached', order_id=?, updated_at=? WHERE id=? AND status='earned'" % table,  # nosec B608
milestones.py:234:                    for aid, sku in db.execute("SELECT id, gift_sku FROM %s WHERE order_id=? AND status='attached'" % table, (oid,)).fetchall():  # nosec B608
milestones.py:236:                        db.execute("UPDATE %s SET status='earned', order_id=NULL, updated_at=? WHERE id=?" % table, (now, aid))  # nosec B608
milestones.py:247:            row = db.execute("SELECT gift_sku, status FROM %s WHERE id=?" % table, (award_id,)).fetchone()  # nosec B608
milestones.py:251:            db.execute("UPDATE %s SET status='shipped', updated_at=? WHERE id=?" % table, (self.f._now(), award_id))  # nosec B608
privacy.py:140:                n += db.execute('DELETE FROM "%s"' % t.replace('"', '')).rowcount  # nosec B608 - names from sqlite_master
production.py:120:                db.execute("UPDATE production_specs SET %s, updated_at=? WHERE sku=?" % ",".join(k + "=?" for k in fields),  # nosec B608
production.py:171:            specs = [self._spec(db, s[0]) for s in db.execute("SELECT sku FROM production_specs" + (" WHERE sku=?" if sku else ""),  # nosec B608
rewards.py:173:            db.execute("INSERT INTO reward_campaigns_v82(%s) SELECT %s FROM reward_campaigns" % (cols, cols))  # nosec B608
rewards.py:628:            db.execute("UPDATE reward_campaigns SET %s WHERE id=?" % ",".join(k + "=?" for k in fields),  # nosec B608
security.py:98:            except Exception:  # nosec B110
shopify_sync.py:131:                cur = db.execute("SELECT %s FROM %s WHERE %s=?" % (cols, table, col), (cid,))  # nosec B608 - fixed identifiers above
```
