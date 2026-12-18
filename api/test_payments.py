import hashlib
import os
import tempfile
import unittest
from unittest.mock import patch

from payments import acquiring, store


class PaymentDomainTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = os.path.join(self.tmp.name, "private", "payments.sqlite3")
        store.initialize(self.path)

    def test_prices_and_unknown_plan(self):
        order = store.create_order(self.path, "sessionhash", "molniya_24", "card")
        with store.connect(self.path) as db:
            row = db.execute("SELECT amount,paid_months,bonus_months FROM orders WHERE id=?", (order,)).fetchone()
            self.assertEqual(tuple(row), (2800000, 24, 3))
        with self.assertRaises(ValueError):
            store.create_order(self.path, "sessionhash", "unexpected", "card")

    def test_notification_validates_signature_amount_and_duplicates(self):
        order = store.create_order(self.path, "sessionhash", "molniya_12", "card")
        with store.connect(self.path) as db:
            db.execute("UPDATE orders SET state='pending' WHERE id=?", (order,))
            db.execute("INSERT INTO attempts(id,order_id,merchant_order_id,provider_payment_id,state,created_at) VALUES(?,?,?,?,?,?)", ("a", order, "merchant", "123", "awaiting_card", 1))
        event = {"TerminalKey": "terminal", "OrderId": "merchant", "PaymentId": "123",
                 "Amount": 1400000, "Status": "CONFIRMED", "Success": True, "ErrorCode": "0"}
        event["Token"] = acquiring.signature(event, "password")
        forged = dict(event, Amount=1)
        self.assertEqual(store.apply_card_notification(self.path, forged, "terminal", "password"), "unauthorized")
        wrong = dict(event, Amount=100)
        wrong["Token"] = acquiring.signature(wrong, "password")
        self.assertEqual(store.apply_card_notification(self.path, wrong, "terminal", "password"), "review")
        self.assertEqual(store.apply_card_notification(self.path, event, "terminal", "password"), "paid")
        self.assertEqual(store.apply_card_notification(self.path, event, "terminal", "password"), "duplicate")
        with store.connect(self.path) as db:
            self.assertEqual(db.execute("SELECT count(*) FROM fulfillment").fetchone()[0], 1)
            self.assertEqual(db.execute("SELECT count(*) FROM outbox WHERE event='payment_confirmed'").fetchone()[0], 1)

    def test_signature_excludes_nested_fields_and_formats_boolean(self):
        payload = {"Z": True, "Amount": 500, "DATA": {"key": "value"}, "Token": "ignored"}
        self.assertEqual(acquiring.signature(payload, "pw"), hashlib.sha256(b"500pwtrue").hexdigest())


if __name__ == "__main__":
    unittest.main()
