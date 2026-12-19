BEGIN TRANSACTION;
CREATE TABLE activation_attempts (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  at INTEGER NOT NULL,
  kind TEXT NOT NULL CHECK (kind IN ('start','fail','ok')),
  customer_id TEXT NOT NULL,
  serial TEXT,
  ip_hash TEXT
);
CREATE TABLE admin_audit (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  at INTEGER NOT NULL,
  actor TEXT NOT NULL,
  action TEXT NOT NULL,
  allowed INTEGER NOT NULL,
  detail TEXT
);
CREATE TABLE candidates (
  order_id TEXT PRIMARY KEY,
  customer_id TEXT NOT NULL,
  paid_at INTEGER NOT NULL,
  expires_at INTEGER NOT NULL
);
CREATE TABLE card_events (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  serial TEXT NOT NULL,
  at INTEGER NOT NULL,
  status TEXT NOT NULL,
  actor TEXT NOT NULL,
  carrier TEXT,
  tracking_number TEXT,
  note TEXT
);
INSERT INTO "card_events" VALUES(1,'AWF-001-D02F19',1800000000,'preparing','system',NULL,NULL,NULL);
CREATE TABLE card_holders (          -- lifetime: survives membership removal
  customer_id TEXT PRIMARY KEY,
  phone_hash TEXT NOT NULL UNIQUE,
  first_serial TEXT NOT NULL,
  replacements INTEGER NOT NULL DEFAULT 0,
  created_at INTEGER NOT NULL
);
INSERT INTO "card_holders" VALUES('1','0664d2eabb6711ebeb8ece6c3a5dd590e8b6925fa9ad10e66aae77ad3e3862fc','AWF-001-D02F19',0,1800000000);
CREATE TABLE cards (
  serial TEXT PRIMARY KEY,
  seat_no INTEGER NOT NULL,
  member_id INTEGER,
  customer_id TEXT,
  status TEXT NOT NULL CHECK (status IN ('preparing','packed','shipped','delivered','void')),
  activation_hash TEXT NOT NULL UNIQUE,        -- V8: HMAC(pepper, number); the number itself is never stored
  activation_last4 TEXT NOT NULL,
  activated_at INTEGER,
  activated_customer TEXT,
  replaces TEXT,
  void_reason TEXT,
  carrier TEXT,
  tracking_number TEXT,
  updated_at INTEGER NOT NULL
);
INSERT INTO "cards" VALUES('AWF-001-D02F19',1,1,'1','preparing','cff43846195ae33ced0d887c7a223adc9b117e188cbc2b6e348300a3ad096120','2876',NULL,NULL,NULL,NULL,NULL,NULL,1800000000);
CREATE TABLE discount_uses (
  order_id TEXT PRIMARY KEY,
  code TEXT NOT NULL,
  member_id INTEGER,
  amount REAL,
  used_at INTEGER NOT NULL
);
CREATE TABLE events (topic TEXT NOT NULL, event_id TEXT NOT NULL, received_at INTEGER, PRIMARY KEY (topic, event_id));
CREATE TABLE history (id INTEGER PRIMARY KEY AUTOINCREMENT, at INTEGER, kind TEXT, customer_id TEXT, seat_no INTEGER, detail TEXT);
INSERT INTO "history" VALUES(1,1800000000,'phone_verified','1',NULL,NULL);
INSERT INTO "history" VALUES(2,1800000000,'joined','1',1,'{"order": "9001"}');
INSERT INTO "history" VALUES(3,1800000000,'card_preparing','1',1,'{"serial": "AWF-001-D02F19", "replaces": null}');
CREATE TABLE members (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  customer_id TEXT NOT NULL UNIQUE,
  phone_hash TEXT NOT NULL UNIQUE,
  seat_no INTEGER NOT NULL UNIQUE REFERENCES seats(seat_no),
  order_id TEXT NOT NULL UNIQUE,
  status TEXT NOT NULL CHECK (status IN ('provisional','active')),
  joined_at INTEGER NOT NULL,
  final_at INTEGER NOT NULL,
  discount_code TEXT NOT NULL UNIQUE
);
INSERT INTO "members" VALUES(1,'1','0664d2eabb6711ebeb8ece6c3a5dd590e8b6925fa9ad10e66aae77ad3e3862fc',1,'9001','active',1800000000,1800000000,'FOUNDER-001-5F3405');
CREATE TABLE orders (
  order_id TEXT PRIMARY KEY,
  customer_id TEXT,
  total REAL,                                  -- NULL until orders/paid arrives (refund/cancel may come first)
  current_total REAL,
  refunded REAL NOT NULL DEFAULT 0,
  cancelled INTEGER NOT NULL DEFAULT 0,
  financial_status TEXT,
  paid_processed INTEGER NOT NULL DEFAULT 0,
  paid_at INTEGER,
  test INTEGER NOT NULL DEFAULT 0,
  min_applied REAL                             -- the minimum in force when the order was paid
);
INSERT INTO "orders" VALUES('9001','1',120.0,120.0,0.0,0,'paid',1,1800000000,0,100.0);
CREATE TABLE outbox (id INTEGER PRIMARY KEY AUTOINCREMENT, at INTEGER, action TEXT, payload TEXT, done INTEGER DEFAULT 0);
INSERT INTO "outbox" VALUES(1,1800000000,'customer_metafields_set','{"customer_id": "1", "ardora.founders_number": 1, "ardora.founders_status": "active", "ardora.founders_card_activated": false, "ardora.founders_discount_code": "FOUNDER-001-5F3405"}',0);
INSERT INTO "outbox" VALUES(2,1800000000,'discount_code_create','{"code": "FOUNDER-001-5F3405", "percent": 10, "customer_id": "1", "usage_limit": 1, "applies_once_per_customer": true}',0);
INSERT INTO "outbox" VALUES(3,1800000000,'shop_metafields_set','{"ardora.founders_claimed": 1, "ardora.founders_remaining": 99, "ardora.founders_open": true}',0);
INSERT INTO "outbox" VALUES(4,1800000000,'card_print_queue','{"seat_no": 1, "serial": "AWF-001-D02F19", "order_id": "9001", "ship_with_order": "9001"}',0);
CREATE TABLE phone_attempts (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  at INTEGER NOT NULL,
  kind TEXT NOT NULL CHECK (kind IN ('send','fail','ok')),
  customer_id TEXT NOT NULL,
  phone_hash TEXT NOT NULL,
  ip_hash TEXT
);
CREATE TABLE phones (
  customer_id TEXT PRIMARY KEY,
  phone_hash TEXT NOT NULL UNIQUE,
  phone_last2 TEXT NOT NULL,
  verified_at INTEGER NOT NULL
);
INSERT INTO "phones" VALUES('1','0664d2eabb6711ebeb8ece6c3a5dd590e8b6925fa9ad10e66aae77ad3e3862fc','01',1800000000);
CREATE TABLE print_jobs (          -- V8: the only place the clear activation number exists, deleted once packed
  serial TEXT PRIMARY KEY,
  activation_number TEXT NOT NULL,
  created_at INTEGER NOT NULL
);
CREATE TABLE seats (
  seat_no INTEGER PRIMARY KEY CHECK (seat_no BETWEEN 1 AND 1000),
  state TEXT NOT NULL DEFAULT 'free' CHECK (state IN ('free','assigned','retired')),
  member_id INTEGER UNIQUE
);
INSERT INTO "seats" VALUES(1,'assigned',1);
INSERT INTO "seats" VALUES(2,'free',NULL);
INSERT INTO "seats" VALUES(3,'free',NULL);
INSERT INTO "seats" VALUES(4,'free',NULL);
INSERT INTO "seats" VALUES(5,'free',NULL);
INSERT INTO "seats" VALUES(6,'free',NULL);
INSERT INTO "seats" VALUES(7,'free',NULL);
INSERT INTO "seats" VALUES(8,'free',NULL);
INSERT INTO "seats" VALUES(9,'free',NULL);
INSERT INTO "seats" VALUES(10,'free',NULL);
INSERT INTO "seats" VALUES(11,'free',NULL);
INSERT INTO "seats" VALUES(12,'free',NULL);
INSERT INTO "seats" VALUES(13,'free',NULL);
INSERT INTO "seats" VALUES(14,'free',NULL);
INSERT INTO "seats" VALUES(15,'free',NULL);
INSERT INTO "seats" VALUES(16,'free',NULL);
INSERT INTO "seats" VALUES(17,'free',NULL);
INSERT INTO "seats" VALUES(18,'free',NULL);
INSERT INTO "seats" VALUES(19,'free',NULL);
INSERT INTO "seats" VALUES(20,'free',NULL);
INSERT INTO "seats" VALUES(21,'free',NULL);
INSERT INTO "seats" VALUES(22,'free',NULL);
INSERT INTO "seats" VALUES(23,'free',NULL);
INSERT INTO "seats" VALUES(24,'free',NULL);
INSERT INTO "seats" VALUES(25,'free',NULL);
INSERT INTO "seats" VALUES(26,'free',NULL);
INSERT INTO "seats" VALUES(27,'free',NULL);
INSERT INTO "seats" VALUES(28,'free',NULL);
INSERT INTO "seats" VALUES(29,'free',NULL);
INSERT INTO "seats" VALUES(30,'free',NULL);
INSERT INTO "seats" VALUES(31,'free',NULL);
INSERT INTO "seats" VALUES(32,'free',NULL);
INSERT INTO "seats" VALUES(33,'free',NULL);
INSERT INTO "seats" VALUES(34,'free',NULL);
INSERT INTO "seats" VALUES(35,'free',NULL);
INSERT INTO "seats" VALUES(36,'free',NULL);
INSERT INTO "seats" VALUES(37,'free',NULL);
INSERT INTO "seats" VALUES(38,'free',NULL);
INSERT INTO "seats" VALUES(39,'free',NULL);
INSERT INTO "seats" VALUES(40,'free',NULL);
INSERT INTO "seats" VALUES(41,'free',NULL);
INSERT INTO "seats" VALUES(42,'free',NULL);
INSERT INTO "seats" VALUES(43,'free',NULL);
INSERT INTO "seats" VALUES(44,'free',NULL);
INSERT INTO "seats" VALUES(45,'free',NULL);
INSERT INTO "seats" VALUES(46,'free',NULL);
INSERT INTO "seats" VALUES(47,'free',NULL);
INSERT INTO "seats" VALUES(48,'free',NULL);
INSERT INTO "seats" VALUES(49,'free',NULL);
INSERT INTO "seats" VALUES(50,'free',NULL);
INSERT INTO "seats" VALUES(51,'free',NULL);
INSERT INTO "seats" VALUES(52,'free',NULL);
INSERT INTO "seats" VALUES(53,'free',NULL);
INSERT INTO "seats" VALUES(54,'free',NULL);
INSERT INTO "seats" VALUES(55,'free',NULL);
INSERT INTO "seats" VALUES(56,'free',NULL);
INSERT INTO "seats" VALUES(57,'free',NULL);
INSERT INTO "seats" VALUES(58,'free',NULL);
INSERT INTO "seats" VALUES(59,'free',NULL);
INSERT INTO "seats" VALUES(60,'free',NULL);
INSERT INTO "seats" VALUES(61,'free',NULL);
INSERT INTO "seats" VALUES(62,'free',NULL);
INSERT INTO "seats" VALUES(63,'free',NULL);
INSERT INTO "seats" VALUES(64,'free',NULL);
INSERT INTO "seats" VALUES(65,'free',NULL);
INSERT INTO "seats" VALUES(66,'free',NULL);
INSERT INTO "seats" VALUES(67,'free',NULL);
INSERT INTO "seats" VALUES(68,'free',NULL);
INSERT INTO "seats" VALUES(69,'free',NULL);
INSERT INTO "seats" VALUES(70,'free',NULL);
INSERT INTO "seats" VALUES(71,'free',NULL);
INSERT INTO "seats" VALUES(72,'free',NULL);
INSERT INTO "seats" VALUES(73,'free',NULL);
INSERT INTO "seats" VALUES(74,'free',NULL);
INSERT INTO "seats" VALUES(75,'free',NULL);
INSERT INTO "seats" VALUES(76,'free',NULL);
INSERT INTO "seats" VALUES(77,'free',NULL);
INSERT INTO "seats" VALUES(78,'free',NULL);
INSERT INTO "seats" VALUES(79,'free',NULL);
INSERT INTO "seats" VALUES(80,'free',NULL);
INSERT INTO "seats" VALUES(81,'free',NULL);
INSERT INTO "seats" VALUES(82,'free',NULL);
INSERT INTO "seats" VALUES(83,'free',NULL);
INSERT INTO "seats" VALUES(84,'free',NULL);
INSERT INTO "seats" VALUES(85,'free',NULL);
INSERT INTO "seats" VALUES(86,'free',NULL);
INSERT INTO "seats" VALUES(87,'free',NULL);
INSERT INTO "seats" VALUES(88,'free',NULL);
INSERT INTO "seats" VALUES(89,'free',NULL);
INSERT INTO "seats" VALUES(90,'free',NULL);
INSERT INTO "seats" VALUES(91,'free',NULL);
INSERT INTO "seats" VALUES(92,'free',NULL);
INSERT INTO "seats" VALUES(93,'free',NULL);
INSERT INTO "seats" VALUES(94,'free',NULL);
INSERT INTO "seats" VALUES(95,'free',NULL);
INSERT INTO "seats" VALUES(96,'free',NULL);
INSERT INTO "seats" VALUES(97,'free',NULL);
INSERT INTO "seats" VALUES(98,'free',NULL);
INSERT INTO "seats" VALUES(99,'free',NULL);
INSERT INTO "seats" VALUES(100,'free',NULL);
CREATE TABLE security_events (       -- V8: append-only security log (no personal data, see redact())
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  at INTEGER NOT NULL,
  kind TEXT NOT NULL,
  severity TEXT NOT NULL CHECK (severity IN ('info','warning','critical')),
  subject TEXT,
  detail TEXT
);
CREATE TABLE settings (key TEXT PRIMARY KEY, value TEXT NOT NULL, updated_at INTEGER, actor TEXT);
CREATE UNIQUE INDEX cards_live_seat ON cards(seat_no) WHERE status != 'void';
CREATE INDEX phone_attempts_c ON phone_attempts(customer_id, kind, at);
CREATE INDEX phone_attempts_p ON phone_attempts(phone_hash, kind, at);
CREATE INDEX phone_attempts_i ON phone_attempts(ip_hash, kind, at);
CREATE INDEX act_c ON activation_attempts(customer_id, kind, at);
CREATE INDEX act_i ON activation_attempts(ip_hash, kind, at);
CREATE INDEX sec_k ON security_events(kind, at);
DELETE FROM "sqlite_sequence";
INSERT INTO "sqlite_sequence" VALUES('history',3);
INSERT INTO "sqlite_sequence" VALUES('members',1);
INSERT INTO "sqlite_sequence" VALUES('outbox',4);
INSERT INTO "sqlite_sequence" VALUES('card_events',1);
COMMIT;
