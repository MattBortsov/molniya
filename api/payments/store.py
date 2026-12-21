"""SQLite payment ledger. Every financial transition is transactional."""
import hashlib
import json
import os
import secrets
import sqlite3
import time
from contextlib import closing, contextmanager
from pathlib import Path
from .catalog import PLANS

def now():
    return int(time.time())

def token():
    return secrets.token_urlsafe(32)

def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()

def connect(path):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    fd = os.open(path, os.O_CREAT | os.O_RDWR, 0o600)
    os.close(fd)
    db = sqlite3.connect(path, timeout=10)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys=ON")
    db.execute("PRAGMA busy_timeout=10000")
    return db

@contextmanager
def transaction(path):
    with closing(connect(path)) as db:
        db.execute("BEGIN IMMEDIATE")
        with db:
            yield db

def initialize(path):
    with closing(connect(path)) as db:
        db.execute("PRAGMA journal_mode=WAL")
        db.executescript("""
        CREATE TABLE IF NOT EXISTS orders (
            id TEXT PRIMARY KEY, session_hash TEXT NOT NULL, plan_id TEXT NOT NULL,
            amount INTEGER NOT NULL CHECK(amount > 0), paid_months INTEGER NOT NULL,
            bonus_months INTEGER NOT NULL, method TEXT NOT NULL CHECK(method IN ('card','invoice')),
            state TEXT NOT NULL DEFAULT 'created', created_at INTEGER NOT NULL, paid_at INTEGER
        );
        CREATE TABLE IF NOT EXISTS attempts (
            id TEXT PRIMARY KEY, order_id TEXT NOT NULL REFERENCES orders(id),
            merchant_order_id TEXT NOT NULL UNIQUE, provider_payment_id TEXT UNIQUE,
            state TEXT NOT NULL, created_at INTEGER NOT NULL
        );
        CREATE UNIQUE INDEX IF NOT EXISTS one_open_attempt ON attempts(order_id)
          WHERE state IN ('creating','awaiting_card','invoice_issued','unknown');
        CREATE TABLE IF NOT EXISTS fulfillment (
            order_id TEXT PRIMARY KEY REFERENCES orders(id), status TEXT NOT NULL DEFAULT 'queued',
            created_at INTEGER NOT NULL
        );
        CREATE TABLE IF NOT EXISTS outbox (
            id INTEGER PRIMARY KEY, order_id TEXT NOT NULL REFERENCES orders(id),
            event TEXT NOT NULL, created_at INTEGER NOT NULL, sent_at INTEGER,
            UNIQUE(order_id,event)
        );
        CREATE TABLE IF NOT EXISTS sessions (hash TEXT PRIMARY KEY, expires INTEGER NOT NULL);
        CREATE TABLE IF NOT EXISTS payers (
            ref TEXT PRIMARY KEY, session_hash TEXT NOT NULL, inn TEXT NOT NULL,
            details TEXT NOT NULL, expires INTEGER NOT NULL
        );
        CREATE TABLE IF NOT EXISTS idempotency (
            session_hash TEXT NOT NULL, action TEXT NOT NULL, key TEXT NOT NULL,
            body_hash TEXT NOT NULL, order_id TEXT NOT NULL REFERENCES orders(id),
            PRIMARY KEY(session_hash,action,key)
        );
        CREATE TABLE IF NOT EXISTS invoices (
            number INTEGER PRIMARY KEY AUTOINCREMENT, order_id TEXT UNIQUE NOT NULL REFERENCES orders(id),
            seller TEXT NOT NULL, due_at INTEGER NOT NULL, pdf BLOB, sha256 TEXT
        );
        CREATE TABLE IF NOT EXISTS receipts_in (
            operation_id TEXT PRIMARY KEY, order_id TEXT UNIQUE NOT NULL REFERENCES orders(id),
            amount INTEGER NOT NULL, operation_date TEXT NOT NULL, operator TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS audit (
            id INTEGER PRIMARY KEY, order_id TEXT, event TEXT NOT NULL, actor TEXT NOT NULL,
            detail TEXT NOT NULL, created_at INTEGER NOT NULL
        );
        CREATE TABLE IF NOT EXISTS bank_events (
            fingerprint TEXT PRIMARY KEY, order_id TEXT, status TEXT NOT NULL, result TEXT NOT NULL,
            received_at INTEGER NOT NULL
        );
        CREATE TABLE IF NOT EXISTS documents (
            hash TEXT PRIMARY KEY, html TEXT NOT NULL
        );
        """)
        # Upgrade the initial payment foundation in place.
        additions = {
            "orders": {"contact": "TEXT NOT NULL DEFAULT '{}'", "payer": "TEXT NOT NULL DEFAULT '{}'",
                       "terms_version": "TEXT", "privacy_version": "TEXT", "terms_hash": "TEXT", "privacy_hash": "TEXT"},
            "attempts": {"payment_url": "TEXT", "next_check": "INTEGER NOT NULL DEFAULT 0",
                         "terminal": "TEXT", "environment": "TEXT", "receipt_json": "TEXT"},
            "fulfillment": {"assigned_to": "TEXT", "activated_on": "TEXT", "end_exclusive": "TEXT",
                            "completed_at": "INTEGER", "completed_by": "TEXT"},
            "outbox": {"tries": "INTEGER NOT NULL DEFAULT 0", "next_try": "INTEGER NOT NULL DEFAULT 0",
                       "last_error": "TEXT"}
        }
        with db:
            for table, columns in additions.items():
                existing = {row["name"] for row in db.execute(f"PRAGMA table_info({table})")}
                for name, typ in columns.items():
                    if name not in existing:
                        db.execute(f"ALTER TABLE {table} ADD COLUMN {name} {typ}")
            db.execute("PRAGMA user_version=3")

def create_order(path, session_hash, plan_id, method, contact=None, payer=None, key=None,
                 body_hash=None, terms=None, privacy=None, *, plan=None):
    if not session_hash or plan_id not in PLANS or method not in ("card", "invoice"):
        raise ValueError("Invalid order")
    plan = plan or PLANS[plan_id]
    if plan.id != plan_id:
        raise ValueError("Plan mismatch")
    order_id = token()
    with transaction(path) as db:
        if key:
            found = db.execute("SELECT * FROM idempotency WHERE session_hash=? AND action='orders' AND key=?",
                               (session_hash, key)).fetchone()
            if found:
                if found["body_hash"] != body_hash:
                    raise ValueError("Idempotency conflict")
                return found["order_id"]
        hashes = []
        for doc in (terms, privacy):
            if doc:
                checksum = digest(doc[1])
                db.execute("INSERT OR IGNORE INTO documents VALUES(?,?)", (checksum, doc[1]))
                hashes.append(checksum)
            else:
                hashes.append(None)
        db.execute("""INSERT INTO orders(id,session_hash,plan_id,amount,paid_months,bonus_months,method,created_at,
            contact,payer,terms_version,privacy_version,terms_hash,privacy_hash) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (order_id, session_hash, plan.id, plan.amount, plan.paid_months, plan.bonus_months, method, now(),
             json.dumps(contact or {}, ensure_ascii=False), json.dumps(payer or {}, ensure_ascii=False),
             terms[0] if terms else None, privacy[0] if privacy else None, *hashes))
        if key:
            db.execute("INSERT INTO idempotency VALUES(?,?,?,?,?)", (session_hash, "orders", key, body_hash, order_id))
    return order_id

def audit(db, order, event, actor, detail=""):
    db.execute("INSERT INTO audit(order_id,event,actor,detail,created_at) VALUES(?,?,?,?,?)",
               (order, event, actor, detail, now()))

def queue(db, order, event):
    db.execute("INSERT OR IGNORE INTO outbox(order_id,event,created_at) VALUES(?,?,?)", (order,event,now()))

def mark_paid(db, order, actor):
    if order["state"] == "paid":
        return "duplicate"
    if order["state"] in ("refunded", "partially_refunded"):
        return "review"
    db.execute("UPDATE orders SET state='paid',paid_at=? WHERE id=?", (now(), order["id"]))
    db.execute("INSERT OR IGNORE INTO fulfillment(order_id,created_at) VALUES(?,?)", (order["id"],now()))
    queue(db, order["id"], "payment_confirmed")
    if json.loads(order["contact"]).get("email"):
        queue(db, order["id"], "payment_email")
    audit(db, order["id"], "paid", actor)
    return "paid"

def apply_card_notification(path, payload, terminal, password, *, verified=False):
    from .acquiring import authentic
    if not verified and not authentic(payload, terminal, password):
        return "unauthorized"
    merchant_id = str(payload.get("OrderId", ""))
    payment_id = str(payload.get("PaymentId", ""))
    status = str(payload.get("Status", ""))
    fingerprint = digest(json.dumps([terminal, merchant_id, payment_id, status, payload.get("Amount"),
                                     payload.get("Success"), payload.get("ErrorCode")]))
    with transaction(path) as db:
        seen = db.execute("SELECT result FROM bank_events WHERE fingerprint=?", (fingerprint,)).fetchone()
        if seen:
            return "duplicate" if seen["result"] == "paid" else seen["result"]
        attempt = db.execute("SELECT * FROM attempts WHERE merchant_order_id=?", (merchant_id,)).fetchone()
        order = db.execute("SELECT * FROM orders WHERE id=?", (attempt["order_id"],)).fetchone() if attempt else None
        result = "review"
        if attempt and order and order["method"] == "card" and payment_id and (
            not attempt["terminal"] or attempt["terminal"] == terminal
        ):
            # An authenticated notification can precede Init's response.
            consistent = attempt["provider_payment_id"] in (None, payment_id)
            raw_amount = payload.get("Amount")
            amount_ok = (type(raw_amount) is int and raw_amount == order["amount"]) or (
                isinstance(raw_amount, str) and raw_amount == str(order["amount"]))
            successful = payload.get("Success") is True and str(payload.get("ErrorCode")) == "0"
            if consistent and amount_ok and successful and status == "CONFIRMED":
                if attempt["provider_payment_id"] is None and db.execute("SELECT id FROM attempts WHERE provider_payment_id=?", (payment_id,)).fetchone():
                    audit(db, order["id"], "bank_review", "tbank", "payment_id_conflict")
                    queue(db, order["id"], "bank_review")
                    return "review"
                if attempt["provider_payment_id"] is None:
                    db.execute("UPDATE attempts SET provider_payment_id=? WHERE id=?", (payment_id, attempt["id"]))
                if order["state"] == "paid" and attempt["state"] != "confirmed":
                    queue(db, order["id"], "duplicate_payment_review")
                    result = "review"
                elif order["state"] not in ("refunded", "partially_refunded"):
                    db.execute("UPDATE attempts SET state='confirmed' WHERE id=?", (attempt["id"],))
                    result = mark_paid(db, order, "tbank")
                else:
                    result = "ignored"
            elif consistent and status in ("REFUNDED", "PARTIAL_REFUNDED") and successful and order["state"] in ("paid","partially_refunded","refunded") and attempt["state"] in ("confirmed","partially_refunded","refunded") and (
                attempt["provider_payment_id"] == payment_id
            ):
                state = "refunded" if status == "REFUNDED" else "partially_refunded"
                db.execute("UPDATE attempts SET state=? WHERE id=?", (state, attempt["id"]))
                db.execute("UPDATE orders SET state=? WHERE id=? AND state!='refunded'", (state, order["id"]))
                db.execute("UPDATE fulfillment SET status='on_hold' WHERE order_id=? AND status!='connected'", (order["id"],))
                queue(db, order["id"], state)
                result = "refund"
            elif consistent and amount_ok and status in ("REJECTED","CANCELED","DEADLINE_EXPIRED") and order["state"] in ("created","pending"):
                db.execute("UPDATE attempts SET state='failed' WHERE id=?", (attempt["id"],))
                db.execute("UPDATE orders SET state='failed' WHERE id=?", (order["id"],))
                result = "failed"
            elif consistent and amount_ok and status in ("NEW","FORM_SHOWED","AUTHORIZING","AUTHORIZED","CONFIRMING","3DS_CHECKING","3DS_CHECKED","AUTH_FAIL"):
                result = "ignored"
            if result == "review":
                audit(db, order["id"], "bank_review", "tbank", status)
                queue(db, order["id"], "bank_review")
        db.execute("INSERT INTO bank_events VALUES(?,?,?,?,?)",
                   (fingerprint, order["id"] if order else None, status, result, now()))
        return result
