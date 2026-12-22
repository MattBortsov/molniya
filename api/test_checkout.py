import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from payments import store, service, config, acquiring, notifications, mail

SELLER={"name":"ООО Тест","inn":"7806637461","kpp":"780601001","address":"Тестовый адрес",
        "account":"40702810110002359085","bank":"Т-Банк","bik":"044525974","corr":"30101810145250000974","vat":"Без НДС"}

class CheckoutTests(unittest.TestCase):
    def setUp(self):
        from payments.catalog import PLANS
        catalog = patch("payments.service.current_catalog", return_value=("v1", PLANS))
        catalog.start()
        self.addCleanup(catalog.stop)
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.db=Path(self.tmp.name)/"db.sqlite"
        store.initialize(self.db)
        self.env=patch.dict(os.environ,{"MOLNIYA_PAY_SELLER_CONFIG":json.dumps(SELLER),
             "MOLNIYA_PAY_INVOICE_ENABLED":"1","MOLNIYA_PAY_CARD_ENABLED":"1",

             "SMTP_HOST":"smtp.example.com","SMTP_USER":"example@example.com","SMTP_PASSWORD":"fake","MAIL_FROM":"example@example.com",
             "MOLNIYA_PAY_ENV":"sandbox","TBANK_TERMINAL_KEY":"TESTDEMO","TBANK_TERMINAL_PASSWORD":"fake",
             "MOLNIYA_PAY_RECEIPT_MODE":"external",
             "MOLNIYA_PAY_PDF_FONT":os.getenv("MOLNIYA_PAY_PDF_FONT","/usr/share/fonts/ttf-dejavu/DejaVuSans.ttf")})
        self.env.start()
        self.addCleanup(self.env.stop)

    def test_december_gift(self):
        from payments import catalog
        from datetime import datetime, timezone
        with patch("datetime.datetime", wraps=datetime) as clock, patch("payments.service.current_catalog", catalog.current_catalog):
            clock.now.return_value = datetime(2026,12,31,23,59)
            for method in ("card", "invoice"):
                data = self.data(method, "molniya_12")
                data["catalog_version"] = "dec-2026"
                order = self.create(data, "promo-" + method)
                self.assertEqual((order["total_months"], order["amount_kopecks"]), (15, 1400000))
            clock.now.return_value = datetime(2027,1,1)
            with self.assertRaises(service.Error):
                self.create(data, "expired")
            self.assertEqual(self.create(self.data("card","molniya_12"))["total_months"], 12)
            self.assertEqual(service.snapshot(self.db, order["ref"], "s")["total_months"], 15)

    def data(self, method, plan="molniya_24", payer=None):
        return {"plan_id":plan,"catalog_version":"v1","method":method,
                "contact":{"name":"Тестовый клиент","email":"buyer@example.com","phone":"+79990000000"},
                "payer":payer or {"group":"person"},"terms_version":"pay-2","privacy_version":"pay-1",
                "terms_accepted":True,"privacy_accepted":True}

    def create(self,data,key="testkey"):
        return service.create(self.db,"s",data,key,lambda x:x,["terms","privacy"])

    def test_invoice_immutable_and_single_transfer(self):
        data=self.data("invoice")
        first=self.create(data)
        self.assertEqual(self.create(data)["ref"],first["ref"])
        with self.assertRaises(service.Error):
            self.create(self.data("card"))
        ref=first["ref"]
        self.assertEqual(service.start_payment(self.db,"s",ref)["action"],"invoice")
        with store.connect(self.db) as db:
            pdf=db.execute("SELECT pdf FROM invoices").fetchone()[0]
        self.assertTrue(pdf.startswith(b"%PDF"))
        self.assertEqual(service.start_payment(self.db,"s",ref)["action"],"invoice")
        self.assertEqual(service.snapshot(self.db,ref,"s")["state"],"pending")
        with self.assertRaises(service.Error):
            service.snapshot(self.db,ref,"other")
        payment={"operation_id":"test-123","amount_kopecks":2800000,"operation_date":"2026-01-01","checked":True}
        with self.assertRaises(service.Error):
            service.confirm_transfer(self.db,ref,dict(payment,amount_kopecks=1),"operator")
        service.confirm_transfer(self.db,ref,payment,"operator")
        service.confirm_transfer(self.db,ref,payment,"operator")


        state=service.snapshot(self.db,ref,"s")
        self.assertEqual(state["total_months"],27)
        with store.connect(self.db) as db:
            self.assertEqual(db.execute("SELECT count(*) FROM receipts_in").fetchone()[0],1)
            self.assertEqual(db.execute("SELECT pdf FROM invoices").fetchone()[0],pdf)
            self.assertEqual(db.execute("SELECT count(*) FROM fulfillment").fetchone()[0],1)

    def test_demo_uses_securepay_only_with_demo_terminal(self):
        with patch("requests.post") as post:
            post.return_value.json.return_value = {"Success": True}
            acquiring.call("Init", {"Amount": 1400000}, "TESTDEMO", "fake", "sandbox")
            self.assertEqual(post.call_args.args[0], "https://securepay.tinkoff.ru/v2/Init")
            self.assertTrue(Path(post.call_args.kwargs["verify"]).is_file())
            self.assertTrue(acquiring.valid_url("https://pay.tbank-online.com/test"))
            self.assertFalse(acquiring.valid_url("https://pay.tbank-online.com.example.org/test"))
            for key, mode in (("TESTDEMO", "production"), ("LIVE", "sandbox")):
                with self.assertRaises(ValueError):
                    acquiring.call("Init", {}, key, "fake", mode)
            self.assertEqual(post.call_count, 1)

    def test_card_verified_flow_and_ambiguity(self):
        ref=self.create(self.data("card"))["ref"]
        with patch.object(acquiring,"call",side_effect=lambda method,fields,*args:{"Success":True,"OrderId":fields["OrderId"],"Amount":fields["Amount"],"PaymentId":"123","PaymentURL":"https://securepayments.tinkoff.ru/test"}) as bank:
            self.assertEqual(service.start_payment(self.db,"s",ref)["action"],"redirect")
            self.assertEqual(service.start_payment(self.db,"s",ref)["action"],"redirect")
            self.assertEqual(bank.call_count,1)
        with store.connect(self.db) as db:
            attempt=db.execute("SELECT * FROM attempts").fetchone()
        event={"TerminalKey":"TESTDEMO","OrderId":attempt["merchant_order_id"],"PaymentId":"123",
               "Amount":2800000,"Status":"CONFIRMED","Success":True,"ErrorCode":"0"}
        event["Token"]=acquiring.signature(event,"fake")
        self.assertEqual(store.apply_card_notification(self.db,event,"TESTDEMO","fake"),"paid")
        self.assertEqual(store.apply_card_notification(self.db,event,"TESTDEMO","fake"),"duplicate")
        self.assertEqual(service.snapshot(self.db,ref,"s")["total_months"],27)
        with store.connect(self.db) as db:
            self.assertEqual(db.execute("SELECT count(*) FROM outbox WHERE event='payment_email'").fetchone()[0],1)
        with self.assertRaises(service.Error):
            service.confirm_transfer(self.db,ref,{"operation_id":"test","amount_kopecks":2800000,"operation_date":"2026-01-01","checked":True},"x")

    def test_business_lookup_binding_and_amount_tampering(self):
        details={"kind":"company","inn":"7806637461","name":"Тест","kpp":"780601001"}
        with patch.object(service,"lookup",return_value=details):
            verified=service.payer(self.db,"s",details["inn"])
        payer={"group":"business","inn":details["inn"],"payer_ref":verified["payer_ref"]}
        self.assertEqual(self.create(self.data("card",payer=payer))["amount_kopecks"],2800000)
        with self.assertRaises(service.Error):
            service.create(self.db,"other",self.data("card",payer=payer),"key",lambda x:x,["t","p"])
        with self.assertRaises(service.Error):
            self.create(dict(self.data("invoice"),amount=1),"another")

    def test_mail_body(self):
        with patch.object(mail,"send") as send:
            mail.lead_confirmation({"name":"Анна","email":"buyer@example.com"})
        self.assertEqual(send.call_args.args[0],"buyer@example.com")
        self.assertIn("Менеджер свяжется",send.call_args.args[2])

    def test_all_twelve_variants(self):
        for plan in ("molniya_12","molniya_24"):
            for kind in ("person","ip","company"):
                for method in ("card","invoice"):
                    with self.subTest(plan=plan,kind=kind,method=method):
                        payer={"group":"person"}
                        if kind!="person":
                            inn="001234567887" if kind=="ip" else "7806637461"
                            with patch.object(service,"lookup",return_value={"kind":kind,"inn":inn,"name":"Тест","kpp":None if kind=="ip" else "780601001"}):
                                record=service.payer(self.db,"s",inn)
                            payer={"group":"business","inn":inn,"payer_ref":record["payer_ref"]}
                        ref=self.create(self.data(method,plan,payer),key=plan+kind+method)["ref"]
                        order=service.snapshot(self.db,ref,"s")
                        self.assertEqual(order["total_months"],12 if plan=="molniya_12" else 27)
                        self.assertEqual(order["amount_kopecks"],1400000 if plan=="molniya_12" else 2800000)
                        if method=="invoice":
                            service.start_payment(self.db,"s",ref)
                            self.assertTrue(service.snapshot(self.db,ref,"s")["invoice_ready"])
                        else:
                            with patch.object(acquiring,"call",side_effect=lambda method,fields,*args:{"Success":True,"OrderId":fields["OrderId"],"Amount":fields["Amount"],"PaymentId":fields["OrderId"],"PaymentURL":"https://securepayments.tinkoff.ru/test"}):
                                self.assertEqual(service.start_payment(self.db,"s",ref)["action"],"redirect")

    def test_lead_email_is_queued_only_for_new_submissions(self):
        import leads
        from payments import mail
        with patch.dict(os.environ,{"LEADS_DB_PATH":str(Path(self.tmp.name)/"leads.sqlite"),
                                   "LEADS_POLICY_PATH":str(Path(__file__).resolve().parents[1]/"privacy.html")}):
            leads.init_db()
            lead=leads.save_lead({"name":"Анна","phone":"+79990000000","email":"buyer@example.com"})
            with patch.object(mail,"lead_confirmation") as send:
                leads.retry_lead_email()
                leads.retry_lead_email()
            self.assertEqual(send.call_count,1)
            self.assertEqual(send.call_args.args[0]["id"],lead["id"])


    def test_configured_molniya_mail_aliases(self):
        from payments import mail
        with patch.dict(os.environ,{"EMAIL_INFO":"info@molniya-tech.ru","EMAIL_INFO_PASSWORD":"test-password"},clear=True):
            self.assertEqual(mail.settings(),("smtp.yandex.ru","info@molniya-tech.ru","test-password","info@molniya-tech.ru"))

    def test_notification_contains_contacts_and_invoice(self):
        ref=self.create(self.data("invoice"))["ref"]
        service.start_payment(self.db,"s",ref)
        with store.connect(self.db) as db:
            event=db.execute("SELECT * FROM outbox WHERE event='invoice_issued'").fetchone()
        with patch.dict(os.environ,{"TELEGRAM_BOT_TOKEN":"fake","TELEGRAM_LEADS_CHAT_ID":"123","MOLNIYA_PAY_MANAGER_CHAT_ID":""}), patch.object(notifications.requests,"post") as post:
            post.return_value.json.return_value={"ok":True}
            notifications.deliver(self.db,event)
        message=post.call_args.kwargs["json"]["text"]
        self.assertIn("buyer@example.com",message)
        self.assertIn("M-000001",message)
        self.assertIn("Т-Бизнесе",message)
        self.assertNotIn("/staff",message)

    def test_manual_business_payers(self):
        cases = [
            ({"inn":"7806637461", "name":"ООО «Пример»", "kpp":"780601001"}, "company", "ООО «Пример»"),
            ({"inn":"001234567887", "name":"Иванов Иван"}, "ip", "ИП Иванов Иван"),
        ]
        for fields, kind, name in cases:
            for method in ("invoice", "card"):
                payer = dict(fields, group="business", source="manual")
                with self.subTest(kind=kind, method=method), patch.object(service, "lookup", side_effect=AssertionError):
                    data = self.data(method, payer=payer)
                    ref = self.create(data, kind+method)["ref"]
                    self.assertEqual(self.create(data, kind+method)["ref"], ref)
                    with store.connect(self.db) as db:
                        row = service.order_for(db, ref, "s")
                        details = json.loads(row["payer"])
                        self.assertEqual(details, {"source":"manual", "kind":kind, "inn":fields["inn"],
                                                   "name":name, "kpp":fields.get("kpp")})
                        self.assertEqual(db.execute("SELECT count(*) FROM payers").fetchone()[0], 0)
                    if method == "invoice":
                        service.start_payment(self.db, "s", ref)
                        self.assertTrue(service.snapshot(self.db, ref, "s")["invoice_ready"])
                    else:
                        receipt = service.card_receipt(row, "Доступ")
                        self.assertEqual(receipt["Customer"], name)
                        self.assertEqual(receipt["CustomerInn"], fields["inn"])

    def test_invalid_manual_details(self):
        payer = dict(group="business", source="manual", inn="7806637461", name="ООО Тест", kpp="780601001")
        for override in ({"inn":"7806637462"}, {"inn":"0000000000"}, {"name":" "}, {"name":"Тест\nПодмена"},
                         {"name":123}, {"kpp":None}, {"kpp":"123"}, {"payer_ref":"fake"}, {"kind":"ip"},
                         {"inn":"001234567887"}, {"source":"verified"}):
            with self.subTest(override=override), self.assertRaises(service.Error):
                self.create(self.data("card", payer=dict(payer, **override)))
        with self.assertRaises(service.Error):
            self.create(self.data("invoice", payer=dict(group="business", source="manual", inn="001234567887", name="Иван")))
