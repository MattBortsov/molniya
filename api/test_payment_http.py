import os
import threading
import tempfile
import unittest
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch

import requests
from server import MolniyaApiHandler
from payments import config, store, acquiring

class CheckoutHttpTests(unittest.TestCase):
    def setUp(self):
        from payments.catalog import PLANS
        catalog = patch("payments.service.current_catalog", return_value=("v1", PLANS))
        catalog.start()
        self.addCleanup(catalog.stop)
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.db=Path(self.tmp.name)/"payment.sqlite"
        store.initialize(self.db)
        self.server=ThreadingHTTPServer(("127.0.0.1",0),MolniyaApiHandler)
        self.origin="http://127.0.0.1:"+str(self.server.server_address[1])
        self.thread=threading.Thread(target=self.server.serve_forever,daemon=True)
        self.thread.start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        self.env=patch.dict(os.environ,{"MOLNIYA_PAY_DB_PATH":str(self.db),"MOLNIYA_PAY_PUBLIC_ORIGIN":self.origin,
            "MOLNIYA_PAY_POLICY_DIR":str(Path(__file__).resolve().parents[1]),"MOLNIYA_PAY_ENV":"sandbox",
            "TBANK_TERMINAL_KEY":"TESTDEMO","TBANK_TERMINAL_PASSWORD":"fake","MOLNIYA_PAY_CARD_ENABLED":"1",
            "MOLNIYA_PAY_RECEIPT_MODE":"external",
            "SMTP_USER":"test@example.com","SMTP_PASSWORD":"fake","SMTP_HOST":"smtp.example.com","MAIL_FROM":"test@example.com"})
        self.env.start()
        self.addCleanup(self.env.stop)

    def post(self,session,route,data,**headers):
        return session.post(self.origin+"/api/payments/"+route,json=data,headers={"Origin":self.origin,**headers},timeout=3)

    def test_session_payment_callback_without_staff(self):
        customer=requests.Session()
        csrf=self.post(customer,"session",{}).json()["csrf"]
        data={"plan_id":"molniya_24","catalog_version":"v1","method":"card","contact":{"name":"Анна","phone":"+79990000000","email":"test@example.com"},"payer":{"group":"person"},"terms_version":"pay-2","privacy_version":"pay-1","terms_accepted":True,"privacy_accepted":True}
        headers={"X-CSRF-Token":csrf,"Idempotency-Key":"fake-key-123456789"}
        r=self.post(customer,"orders",data,**headers)
        self.assertEqual(r.status_code,201,r.text)
        ref=r.json()["ref"]
        self.assertEqual(self.post(customer,"orders",data,**headers).json()["ref"],ref)
        self.assertEqual(self.post(requests.Session(),"status",{"ref":ref},**headers).status_code,403)
        other=requests.Session()
        other_csrf=self.post(other,"session",{}).json()["csrf"]
        self.assertEqual(self.post(other,"status",{"ref":ref},**{"X-CSRF-Token":other_csrf}).status_code,404)
        with patch.object(acquiring,"call",side_effect=lambda method,fields,*args:{"Success":True,"OrderId":fields["OrderId"],"Amount":fields["Amount"],"PaymentId":"abc","PaymentURL":"https://securepayments.tinkoff.ru/test"}):
            r=self.post(customer,"pay",{"ref":ref},**headers)
        self.assertEqual(r.json()["action"],"redirect",r.text)
        db=store.connect(self.db)
        try:
            merchant=db.execute("SELECT merchant_order_id FROM attempts").fetchone()[0]
        finally:
            db.close()
        payload={"TerminalKey":"TESTDEMO","OrderId":merchant,"PaymentId":"abc","Amount":2800000,"Status":"CONFIRMED","Success":True,"ErrorCode":"0"}
        payload["Token"]="invalid"
        self.assertEqual(self.post(customer,"tbank/notify",payload).status_code,403)
        payload["Token"]=acquiring.signature(payload,"fake")
        self.assertEqual(self.post(customer,"tbank/notify",payload).text,"OK")
        self.assertEqual(self.post(customer,"status",{"ref":ref},**headers).json()["state"],"paid")
        for route in ("staff/orders","staff/confirm-transfer","staff/claim","staff/complete"):
            self.assertEqual(requests.get(self.origin+"/api/payments/"+route,timeout=3).status_code,404)
            self.assertEqual(self.post(customer,route,{"ref":ref},**headers).status_code,404)
