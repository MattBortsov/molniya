import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from payments import acquiring, config, service, store


class ReceiptTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "demo.db"
        store.initialize(self.path)
        env = patch.dict(os.environ, {
            "MOLNIYA_PAY_CARD_ENABLED": "1", "MOLNIYA_PAY_ENV": "sandbox",
            "TBANK_TERMINAL_KEY": "TESTDEMO", "TBANK_TERMINAL_PASSWORD": "fake",
            "MOLNIYA_PAY_RECEIPT_MODE": "bank", "MOLNIYA_PAY_TAXATION": "usn_income",
            "MOLNIYA_PAY_TAX": "none", "MOLNIYA_PAY_PAYMENT_OBJECT": "service",
            "MOLNIYA_PAY_PAYMENT_METHOD": "full_payment",
            "SMTP_HOST": "smtp.example.org", "SMTP_USER": "test@example.org", "SMTP_PASSWORD": "fake",
        }, clear=True)
        env.start()
        self.addCleanup(env.stop)

    def order(self, months, payer):
        return store.create_order(self.path, "s", f"molniya_{months}", "card",
                                  {"email":"test@example.org", "phone":"8 (999) 123-45-67"}, payer)

    @staticmethod
    def fake_init(method, fields, *args):
        assert method=="Init"
        return {"Success":True, "OrderId":fields["OrderId"], "Amount":fields["Amount"],
                "PaymentId":fields["OrderId"], "PaymentURL":"https://pay.tbank-online.com/test"}

    def test_receipt_parity_and_storage(self):
        for months, amount in [(12,1400000),(24,2800000)]:
            for payer in ({"kind":"person"}, {"kind":"company","name":"ООО Тест","inn":"7806637461"},
                          {"kind":"ip","name":"ИП Тест","inn":"001234567887"}):
                expected = None
                for mode,key in (("sandbox","TESTDEMO"),("production","LIVE_STUB")):
                    with self.subTest(months=months, payer=payer["kind"], mode=mode), patch.dict(
                            os.environ, {"MOLNIYA_PAY_ENV":mode,"TBANK_TERMINAL_KEY":key}), patch.object(
                            acquiring, "call", side_effect=self.fake_init) as bank:
                        ref = self.order(months,payer)
                        self.assertEqual(service.start_payment(self.path,"s",ref)["action"],"redirect")
                        service.start_payment(self.path,"s",ref)
                        self.assertEqual(bank.call_count,1)
                        fields = bank.call_args.args[1]
                        receipt = fields["Receipt"]
                        if expected is not None:
                            self.assertEqual(receipt,expected)
                        expected = receipt
                        self.assertEqual(receipt["Taxation"],"usn_income")
                        self.assertEqual(receipt["Phone"],"+79991234567")
                        self.assertEqual(receipt["Email"],"test@example.org")
                        self.assertEqual(receipt["Payments"],{"Electronic":amount})
                        if payer["kind"]=="person":
                            self.assertNotIn("CustomerInn",receipt)
                            self.assertNotIn("Customer",receipt)
                        else:
                            self.assertEqual(receipt["CustomerInn"],payer["inn"])
                            self.assertEqual(receipt["Customer"],payer["name"])
                        self.assertEqual(len(receipt["Items"]),1)
                        item = receipt["Items"][0]
                        self.assertEqual(item["Name"],fields["Description"])
                        self.assertEqual("3 месяца в подарок" in item["Name"],months==24)
                        self.assertEqual(item["Price"]*item["Quantity"],fields["Amount"])
                        self.assertEqual(item["Amount"],amount)
                        self.assertEqual(item["MeasurementUnit"],"шт")
                        self.assertEqual(item["Tax"],"none")
                        self.assertEqual(item["PaymentMethod"],"full_payment")
                        self.assertEqual(item["PaymentObject"],"service")
                        with store.connect(self.path) as db:
                            saved = db.execute("SELECT receipt_json FROM attempts WHERE order_id=?", (ref,)).fetchone()
                        self.assertEqual(json.loads(saved[0]),receipt)
                        self.assertNotIn("Receipt",service.snapshot(self.path,ref,"s"))

    def test_demo_profile_blocks_live_terminal(self):
        with patch.dict(os.environ, {"MOLNIYA_PAY_RECEIPT_DEMO_ONLY":"1"}):
            self.assertTrue(config.methods()["card"])
            with patch.dict(os.environ, {"MOLNIYA_PAY_ENV":"production","TBANK_TERMINAL_KEY":"LIVE_STUB"}):
                self.assertFalse(config.methods()["card"])

    def test_missing_config_prevents_init(self):
        ref=self.order(12,{"kind":"person"})
        with patch.dict(os.environ, {"MOLNIYA_PAY_TAXATION":""}), patch.object(acquiring,"call") as bank:
            self.assertFalse(config.methods()["card"])
            with self.assertRaises(service.Error):
                service.start_payment(self.path,"s",ref)
            bank.assert_not_called()

    def test_previous_link_is_not_reused_without_receipt(self):
        ref=self.order(12,{"kind":"person"})
        with patch.object(acquiring,"call",side_effect=self.fake_init) as bank:
            with patch.dict(os.environ, {"MOLNIYA_PAY_RECEIPT_MODE":"external"}):
                service.start_payment(self.path,"s",ref)
                self.assertNotIn("Receipt",bank.call_args.args[1])
            store.initialize(self.path)
            status = service.snapshot(self.path,ref,"s")
            self.assertTrue(status["stale_link"])
            self.assertFalse(status["can_resume"])
            with self.assertRaises(service.Error) as result:
                service.start_payment(self.path,"s",ref)
            self.assertEqual(result.exception.status,409)
            self.assertEqual(bank.call_count,1)
