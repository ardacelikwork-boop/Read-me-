"""
Ardora premium customer service (V8.2). Standard library only; shares the Founders database. Development only:
emails are QUEUED in the outbox (the sender is off), nothing is sent to a customer.

  * tickets with a public tracking number ARD-XXXXXX (random, not guessable from the order number);
  * kinds: where is my order, missing item, damaged item, missing gift, return, cancellation, lost / stolen / wrong
    card, phone change, other; damaged and missing items ask for a photo link (stored as a reference only);
  * one open ticket per customer + order + kind (a second form opens nothing new, it adds to the open ticket);
  * "talk to a person" is always available: it sets human_requested and the ticket goes to the staff queue at once;
  * service levels (drafts): first answer within 24 h, 4 h when a person was requested; a ticket without a staff answer
    in time is ESCALATED to the owner (alert + outbox), once;
  * free text is redacted (emails, phone numbers, long digit runs such as card numbers) before it is stored;
  * the customer sees only their own tickets (customer id from the signed app proxy request).
"""
import json
import re
import secrets

import founders as F

KINDS = ("where_is_order", "missing_item", "damaged_item", "missing_gift", "return_request", "cancel_request",
         "lost_card", "stolen_card", "wrong_card", "phone_change", "collection_piece", "other")   # V8.3: collection_piece
NEEDS_ORDER = {"where_is_order", "missing_item", "damaged_item", "missing_gift", "return_request", "cancel_request"}
PRIORITY = {"stolen_card": "high", "cancel_request": "high", "damaged_item": "normal", "missing_gift": "normal"}
SLA_HOURS = {"normal": 24, "high": 8, "human": 4}   # drafts; owner to confirm
STATUSES = ("open", "waiting_customer", "answered", "escalated", "resolved", "closed")

SCHEMA = """
CREATE TABLE IF NOT EXISTS support_tickets (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  number TEXT NOT NULL UNIQUE,
  customer_id TEXT NOT NULL,
  order_id TEXT,
  kind TEXT NOT NULL,
  status TEXT NOT NULL CHECK (status IN ('open','waiting_customer','answered','escalated','resolved','closed')),
  priority TEXT NOT NULL DEFAULT 'normal',
  human_requested INTEGER NOT NULL DEFAULT 0,
  created_at INTEGER NOT NULL,
  updated_at INTEGER NOT NULL,
  due_at INTEGER NOT NULL,
  first_staff_reply_at INTEGER,
  escalated_at INTEGER,
  assigned_to TEXT
);
CREATE UNIQUE INDEX IF NOT EXISTS one_open_ticket ON support_tickets(customer_id, IFNULL(order_id,''), kind)
  WHERE status NOT IN ('resolved','closed');
CREATE TABLE IF NOT EXISTS support_messages (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  ticket_id INTEGER NOT NULL REFERENCES support_tickets(id),
  at INTEGER NOT NULL,
  author TEXT NOT NULL,              -- 'customer' or 'staff:<name>'
  body TEXT NOT NULL,
  attachment_ref TEXT
);
"""

_EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")
_DIGITS = re.compile(r"(?:\d[ -]?){8,}")


def clean(text, limit=2000):
    t = (text or "").strip()[:limit]
    t = _EMAIL.sub("[email]", t)
    return _DIGITS.sub("[number]", t)


def new_number():
    alphabet = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
    return "ARD-" + "".join(secrets.choice(alphabet) for _ in range(6))


EMAIL_TEMPLATES = {   # queued only; texts are drafts in docs (customer-facing English)
    "ticket_received": "We have your request {number}. A member of our team will answer by {due}.",
    "ticket_answered": "There is a new answer on your request {number}.",
    "order_shipped": "Your Ardora order is on its way.",
    "order_delivered": "Your Ardora order was delivered.",
    "reward_reminder": "Your monthly reward expires on {expires}.",
}


class Support:
    def __init__(self, founders):
        self.f = founders
        db = self.f._connect()
        db.executescript(SCHEMA)
        db.close()

    def open_ticket(self, customer_id, kind, message, order_id=None, human=False, attachment_ref=None):
        cid = str(customer_id)
        if kind not in KINDS:
            raise F.Rejected("bad_ticket", "Please choose what the request is about.")
        if kind in NEEDS_ORDER and not order_id:
            raise F.Rejected("bad_ticket", "Please choose the order.")
        body = clean(message)
        if len(body) < 3:
            raise F.Rejected("bad_ticket", "Please tell us a little more.")

        def tx(db):
            now = self.f._now()
            if order_id:
                row = db.execute("SELECT customer_id FROM orders WHERE order_id=?", (str(order_id),)).fetchone()
                if not row or row[0] != cid:   # never reveal or touch another customer's order
                    raise F.Rejected("bad_ticket", "We could not find this order in your account.")
            same = db.execute("SELECT id, number FROM support_tickets WHERE customer_id=? AND IFNULL(order_id,'')=? AND kind=? "
                              "AND status NOT IN ('resolved','closed')", (cid, str(order_id or ""), kind)).fetchone()
            if same:
                db.execute("INSERT INTO support_messages(ticket_id,at,author,body,attachment_ref) VALUES (?,?,?,?,?)",
                           (same[0], now, "customer", body, attachment_ref))
                if human:
                    self._human(db, same[0], now)
                db.execute("UPDATE support_tickets SET status=CASE WHEN status='waiting_customer' THEN 'open' ELSE status END, "
                           "updated_at=? WHERE id=?", (now, same[0]))
                return {"number": same[1], "new": False}
            pr = PRIORITY.get(kind, "normal")
            due = now + SLA_HOURS["human" if human else pr] * 3600
            num = new_number()
            while db.execute("SELECT 1 FROM support_tickets WHERE number=?", (num,)).fetchone():
                num = new_number()  # pragma: no cover
            tid = db.execute("INSERT INTO support_tickets(number,customer_id,order_id,kind,status,priority,human_requested,created_at,"
                             "updated_at,due_at) VALUES (?,?,?,?,?,?,?,?,?,?)",
                             (num, cid, str(order_id) if order_id else None, kind, "open", pr, int(bool(human)), now, now, due)).lastrowid
            db.execute("INSERT INTO support_messages(ticket_id,at,author,body,attachment_ref) VALUES (?,?,?,?,?)",
                       (tid, now, "customer", body, attachment_ref))
            self.f._outbox(db, "email_support", {"template": "ticket_received", "customer_id": cid, "number": num, "due": due},
                           key="ticket-received:" + num)
            if kind == "stolen_card":
                self.f._sec(db, "card_reported_stolen", "warning", "customer:" + cid, {"ticket": num})
            return {"number": num, "new": True, "due_at": due}
        return self.f._run(tx)

    def _human(self, db, tid, now):
        db.execute("UPDATE support_tickets SET human_requested=1, due_at=MIN(due_at, ?), updated_at=? WHERE id=?",
                   (now + SLA_HOURS["human"] * 3600, now, tid))

    def request_human(self, customer_id, number):
        def tx(db):
            row = db.execute("SELECT id FROM support_tickets WHERE number=? AND customer_id=?", (number, str(customer_id))).fetchone()
            if not row:
                raise F.Rejected("not_found", "Request not found.")
            self._human(db, row[0], self.f._now())
            return "human_requested"
        return self.f._run(tx)

    def staff_reply(self, number, staff, message, status="answered"):
        if status not in ("answered", "waiting_customer", "resolved"):
            raise F.Rejected("bad_state", "Unknown status.")

        def tx(db):
            now = self.f._now()
            row = db.execute("SELECT id, customer_id FROM support_tickets WHERE number=?", (number,)).fetchone()
            if not row:
                raise F.Rejected("not_found", "Request not found.")
            db.execute("INSERT INTO support_messages(ticket_id,at,author,body) VALUES (?,?,?,?)", (row[0], now, "staff:" + staff, clean(message)))
            db.execute("UPDATE support_tickets SET status=?, assigned_to=?, first_staff_reply_at=IFNULL(first_staff_reply_at, ?), updated_at=? "
                       "WHERE id=?", (status, staff, now, now, row[0]))
            self.f._outbox(db, "email_support", {"template": "ticket_answered", "customer_id": row[1], "number": number},
                           key="ticket-answer:%s:%d" % (number, now))
            return status
        return self.f._run(tx)

    def escalate_overdue(self):
        """Run every 15 minutes (idempotent): open tickets without a staff answer by their due time go to the owner."""
        def tx(db):
            now = self.f._now()
            rows = db.execute("SELECT id, number, kind, human_requested FROM support_tickets WHERE status IN ('open') "
                              "AND first_staff_reply_at IS NULL AND due_at<=? AND escalated_at IS NULL", (now,)).fetchall()
            for tid, num, kind, human in rows:
                db.execute("UPDATE support_tickets SET status='escalated', escalated_at=?, updated_at=? WHERE id=?", (now, now, tid))
                self.f._sec(db, "support_escalated", "warning", "ticket:" + num, {"kind": kind, "human": bool(human)})
                self.f._outbox(db, "owner_alert", {"kind": "support_escalated", "ticket": num}, key="escalate:" + num)
            return len(rows)
        return self.f._run(tx)

    def my_tickets(self, customer_id):
        db = self.f._connect()
        try:
            rows = db.execute("SELECT number, kind, status, order_id, created_at, due_at, human_requested FROM support_tickets "
                              "WHERE customer_id=? ORDER BY id DESC", (str(customer_id),)).fetchall()
        finally:
            db.close()
        return [dict(zip(("number", "kind", "status", "order_id", "created_at", "due_at", "human_requested"), r)) for r in rows]

    def ticket(self, customer_id, number):
        db = self.f._connect()
        try:
            row = db.execute("SELECT id, number, kind, status FROM support_tickets WHERE number=? AND customer_id=?",
                             (number, str(customer_id))).fetchone()
            if not row:
                raise F.Rejected("not_found", "Request not found.")
            msgs = db.execute("SELECT at, CASE WHEN author='customer' THEN 'you' ELSE 'Ardora' END, body FROM support_messages "
                              "WHERE ticket_id=? ORDER BY id", (row[0],)).fetchall()
        finally:
            db.close()
        return {"number": row[1], "kind": row[2], "status": row[3], "messages": [dict(zip(("at", "from", "body"), m)) for m in msgs]}

    def queue(self):
        """Staff view: escalated first, then person requested, then due time."""
        db = self.f._connect()
        try:
            rows = db.execute("SELECT number, kind, status, priority, human_requested, due_at FROM support_tickets "
                              "WHERE status NOT IN ('resolved','closed') ORDER BY status='escalated' DESC, human_requested DESC, due_at").fetchall()
        finally:
            db.close()
        return [dict(zip(("number", "kind", "status", "priority", "human_requested", "due_at"), r)) for r in rows]

    def stats(self):
        db = self.f._connect()
        try:
            r = db.execute("SELECT COUNT(*), SUM(status NOT IN ('resolved','closed')), SUM(status='escalated'), SUM(human_requested), "
                           "AVG(first_staff_reply_at-created_at) FROM support_tickets").fetchone()
        finally:
            db.close()
        return {"total": r[0], "open": r[1] or 0, "escalated": r[2] or 0, "human_requested": r[3] or 0,
                "avg_first_reply_h": None if r[4] is None else round(r[4] / 3600, 1)}


def queue_order_email(founders, template, customer_id, order_id, extra=None):
    """Order shipped / delivered emails: queued once per order + template (never sent in development)."""
    if template not in EMAIL_TEMPLATES:
        raise F.Rejected("bad_template", "Unknown template.")
    payload = dict(extra or {}, template=template, customer_id=str(customer_id), order_id=str(order_id))
    return founders._run(lambda db: founders._outbox(db, "email_order", payload, key="%s:%s" % (template, order_id)))


def to_json(x):
    return json.dumps(x)
