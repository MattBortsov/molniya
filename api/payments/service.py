"""Checkout, counterparty verification and management actions."""
import hashlib
import json
import re
import sqlite3
from contextlib import closing
from datetime import date, datetime, timezone
import requests
from . import acquiring, config, invoices, store
from .catalog import PLANS, CATALOG_VERSION

class Error(Exception):
    def __init__(self, status, message, code="invalid_request"):
        self.status, self.message, self.code = status, message, code
        super().__init__(message)

def check_keys(data, keys):
    if not isinstance(data, dict) or set(data) != set(keys):
        raise Error(400, "Проверьте поля запроса")

def check_inn(inn):
    if not isinstance(inn, str) or not re.fullmatch(r"\d{10}|\d{12}", inn, re.ASCII):
        raise Error(400,"Введите ИНН из 10 или 12 цифр")
    def check(weights, i):
        return sum(int(x)*w for x,w in zip(inn,weights)) % 11 % 10 == int(inn[i])
    if len(inn)==10:
        valid=check([2,4,10,3,5,9,4,6,8],9)
    else:
        valid=check([7,2,4,10,3,5,9,4,6,8],10) and check([3,7,2,4,10,3,5,9,4,6,8],11)
    if not valid:
        raise Error(400,"Проверьте контрольные цифры ИНН")
    return inn

def lookup(inn):
    check_inn(inn)
    try:
        with requests.Session() as session:
            session.headers.update({"User-Agent":"Mozilla/5.0", "Accept":"application/json"})
            response=session.post("https://egrul.nalog.ru/",data={"query":inn},timeout=7)
            response.raise_for_status()
            key=response.json()["t"]
            response=session.get(f"https://egrul.nalog.ru/search-result/{key}",timeout=7)
            response.raise_for_status()
            rows=response.json()["rows"]
    except (requests.RequestException, ValueError, KeyError, TypeError):
        raise Error(503,"Реестр временно недоступен. Повторите проверку")
    expected="ul" if len(inn)==10 else "fl"
    matches=[row for row in rows if row.get("i")==inn and row.get("k")==expected and not row.get("e")]
    if len(matches)!=1:
        raise Error(422,"Действующий ИП или организация не найдены. Проверьте ИНН")
    row=matches[0]
    name=row.get("n") or row.get("c")
    kpp=row.get("p") if expected=="ul" else None
    if not name or (expected=="ul" and not re.fullmatch(r"\d{9}",kpp or "")):
        raise Error(422,"Недостаточно реквизитов. Свяжитесь с менеджером")
    return {"kind":"company" if expected=="ul" else "ip","inn":inn,"name":name,"kpp":kpp}

def payer(path, session, inn):
    details=lookup(inn)
    ref=store.token()
    with store.transaction(path) as db:
        db.execute("INSERT INTO payers VALUES(?,?,?,?,?)",(ref,session,inn,json.dumps(details,ensure_ascii=False),store.now()+1800))
    return dict(details,payer_ref=ref)

def order_for(db, ref, session=None):
    row=db.execute("SELECT * FROM orders WHERE id=?", (ref,)).fetchone() if isinstance(ref,str) else None
    if not row or (session is not None and row["session_hash"]!=session):
        raise Error(404,"Заказ не найден")
    return row

def snapshot(path, ref, session=None):
    with closing(store.connect(path)) as db:
        order=order_for(db,ref,session)
        invoice=db.execute("SELECT number,due_at,pdf IS NOT NULL AS ready FROM invoices WHERE order_id=?",(ref,)).fetchone()
        task=db.execute("SELECT status,activated_on,end_exclusive FROM fulfillment WHERE order_id=?",(ref,)).fetchone()
        email=db.execute("SELECT sent_at FROM outbox WHERE order_id=? AND event='invoice_email'",(ref,)).fetchone()
        attempt=db.execute("SELECT state,payment_url FROM attempts WHERE order_id=? ORDER BY created_at DESC LIMIT 1",(ref,)).fetchone()
        return {"ref":ref,"number":ref[:10].upper(),"state":order["state"],"plan":order["plan_id"],
                "method":order["method"],"amount_kopecks":order["amount"],"paid_months":order["paid_months"],
                "bonus_months":order["bonus_months"],"total_months":order["paid_months"]+order["bonus_months"],
                "invoice_number":f"M-{invoice['number']:06d}" if invoice else None,
                "due_at":invoice["due_at"] if invoice else None,"invoice_ready":bool(invoice and invoice["ready"]),
                "email_sent":bool(email and email["sent_at"]),"fulfillment":dict(task) if task else None,
                "can_resume":bool(attempt and attempt["state"]=="awaiting_card" and acquiring.valid_url(attempt["payment_url"]))}

def create(path, session, data, key, validate_contact, documents):
    check_keys(data,("plan_id","catalog_version","method","contact","payer","terms_version","terms_accepted","privacy_version","privacy_accepted"))
    if not isinstance(data["plan_id"],str) or data["plan_id"] not in PLANS or data["catalog_version"]!=CATALOG_VERSION:
        raise Error(409,"Тариф изменился. Выберите срок заново")
    if data["method"] not in ("invoice","card"):
        raise Error(400,"Выберите способ оплаты")
    if data["terms_version"]!=config.TERMS_VERSION or data["privacy_version"]!=config.PRIVACY_VERSION or data["terms_accepted"] is not True or data["privacy_accepted"] is not True:
        raise Error(400,"Подтвердите условия и согласие")
    check_keys(data["contact"],("name","email","phone"))
    try:
        contact=validate_contact(dict(data["contact"],consent=True))
        contact={k:contact[k] for k in ("name","email","phone")}
    except (ValueError, TypeError):
        raise Error(400,"Проверьте имя, телефон и почту")
    if not isinstance(data["payer"],dict):
        raise Error(400,"Укажите плательщика")
    body_hash=store.digest(json.dumps(data,sort_keys=True,ensure_ascii=False))
    with closing(store.connect(path)) as db:
        previous=db.execute("SELECT * FROM idempotency WHERE session_hash=? AND action='orders' AND key=?",(session,key)).fetchone()
        if previous:
            if previous["body_hash"]!=body_hash:
                raise Error(409,"Параметры заказа изменились")
            return snapshot(path,previous["order_id"],session)
        if not config.methods()[data["method"]]:
            raise Error(503,"Способ оплаты временно недоступен")
        if data["payer"].get("group")=="person":
            check_keys(data["payer"],("group",))
            details={"kind":"person","name":contact["name"]}
        else:
            check_keys(data["payer"],("group","inn","payer_ref"))
            if data["payer"]["group"]!="business":
                raise Error(400,"Выберите плательщика")
            inn=check_inn(data["payer"]["inn"])
            row=db.execute("SELECT * FROM payers WHERE ref=? AND session_hash=? AND inn=? AND expires>?",
                           (data["payer"]["payer_ref"],session,inn,store.now())).fetchone()
            if not row:
                raise Error(409,"Проверьте ИНН повторно")
            details=json.loads(row["details"])
    try:
        ref=store.create_order(path,session,data["plan_id"],data["method"],contact,details,key,body_hash,
                               (config.TERMS_VERSION, documents[0]),(config.PRIVACY_VERSION,documents[1]))
    except ValueError:
        raise Error(409,"Параметры заказа изменились")
    return snapshot(path,ref,session)

def start_payment(path, session, ref):
    with store.transaction(path) as db:
        order=order_for(db,ref,session)
        if order["state"] in ("paid","refunded","partially_refunded","review"):
            return {"action":"status"}
        attempt=db.execute("SELECT * FROM attempts WHERE order_id=? ORDER BY created_at DESC LIMIT 1",(ref,)).fetchone()
        if attempt and attempt["state"]=="awaiting_card" and acquiring.valid_url(attempt["payment_url"]):
            return {"action":"redirect","payment_url":attempt["payment_url"]}
        if order["method"]=="invoice":
            invoice=db.execute("SELECT * FROM invoices WHERE order_id=?",(ref,)).fetchone()
            if invoice and invoice["pdf"]:
                return {"action":"invoice"}
            if not invoice:
                if not config.methods()["invoice"]:
                    raise Error(503,"Выставление счетов временно недоступно")
                db.execute("INSERT INTO invoices(order_id,seller,due_at) VALUES(?,?,?)",
                           (ref,json.dumps(config.seller(),ensure_ascii=False),store.now()+86400*int(config.env("MOLNIYA_PAY_INVOICE_DUE_DAYS","10"))))
                invoice=db.execute("SELECT * FROM invoices WHERE order_id=?",(ref,)).fetchone()
            # Rendering creates no external side effects. Persist document and notifications atomically.
            pdf=invoices.render(order,invoice)
            db.execute("UPDATE invoices SET pdf=?,sha256=? WHERE order_id=?",(pdf,hashlib.sha256(pdf).hexdigest(),ref))
            db.execute("UPDATE orders SET state='pending' WHERE id=?",(ref,))
            store.queue(db,ref,"invoice_email")
            store.queue(db,ref,"invoice_issued")
            return {"action":"invoice"}
        if attempt and attempt["state"] not in ("failed",):
            return {"action":"wait"}
        if not config.methods()["card"]:
            raise Error(503,"Оплата картой временно недоступна")
        merchant=store.token()[:32]
        terminal,password=config.terminal()
        db.execute("INSERT INTO attempts(id,order_id,merchant_order_id,state,created_at,next_check,terminal,environment) VALUES(?,?,?,'creating',?,?,?,?)",
                   (merchant,ref,merchant,store.now(),store.now()+30,terminal,config.mode()))
        db.execute("UPDATE orders SET state='pending' WHERE id=?",(ref,))
    description=f"CRM Молния, {order['paid_months']} мес."
    if order["bonus_months"]:
        description+=" + 3 мес. в подарок"
    status_url=config.origin()+"/payment/status"
    fields={"Amount":order["amount"],"OrderId":merchant,"Description":description,"PayType":"O","Language":"ru",
            "NotificationURL":config.origin()+"/api/payments/tbank/notify","SuccessURL":status_url,"FailURL":status_url,
            "DATA":{"OperationInitiatorType":"0"}}
    if config.env("MOLNIYA_PAY_RECEIPT_MODE")=="bank":
        contact=json.loads(order["contact"])
        fields["Receipt"]={"Email":contact["email"],"Taxation":config.env("MOLNIYA_PAY_TAXATION"),
            "Items":[{"Name":description,"Price":order["amount"],"Quantity":1,"Amount":order["amount"],
                      "Tax":config.env("MOLNIYA_PAY_TAX"),"PaymentMethod":config.env("MOLNIYA_PAY_PAYMENT_METHOD"),
                      "PaymentObject":config.env("MOLNIYA_PAY_PAYMENT_OBJECT")}]}
    try:
        result=acquiring.call("Init",fields,terminal,password,config.mode())
    except (requests.RequestException,ValueError):
        result={}
    with store.transaction(path) as db:
        current=db.execute("SELECT * FROM attempts WHERE id=?",(merchant,)).fetchone()
        if current["state"]=="confirmed":
            return {"action":"status"}
        if current["state"]!="creating":
            return {"action":"wait"}
        pid=str(result.get("PaymentId",""))
        url=result.get("PaymentURL")
        if result.get("Success") is True and result.get("OrderId")==merchant and result.get("Amount")==order["amount"] and pid and acquiring.valid_url(url) and current["provider_payment_id"] in (None,pid):
            db.execute("UPDATE attempts SET provider_payment_id=?,payment_url=?,state='awaiting_card' WHERE id=?",(pid,url,merchant))
            return {"action":"redirect","payment_url":url}
        if result.get("Success") is False and not pid and str(result.get("ErrorCode","")) not in ("","0"):
            db.execute("UPDATE attempts SET state='failed' WHERE id=?",(merchant,))
            db.execute("UPDATE orders SET state='failed' WHERE id=? AND state='pending'",(ref,))
            return {"action":"status"}
        db.execute("UPDATE attempts SET state='unknown' WHERE id=?",(merchant,))
        return {"action":"wait"}

def confirm_transfer(path, ref, data, actor):
    check_keys(data,("operation_id","amount_kopecks","operation_date","checked"))
    if data["checked"] is not True or type(data["amount_kopecks"]) is not int or not isinstance(data["operation_id"],str) or not re.fullmatch(r"[\w./-]{3,100}",data["operation_id"]):
        raise Error(400,"Укажите проверенную операцию")
    try:
        day=date.fromisoformat(data["operation_date"])
        if day>date.today():
            raise ValueError()
    except (ValueError,TypeError):
        raise Error(400,"Проверьте дату поступления")
    with store.transaction(path) as db:
        order=order_for(db,ref)
        invoice=db.execute("SELECT * FROM invoices WHERE order_id=? AND pdf IS NOT NULL",(ref,)).fetchone()
        if order["method"]!="invoice" or not invoice or order["state"] not in ("pending","paid"):
            raise Error(409,"Этот заказ нельзя подтвердить вручную")
        if order["amount"]!=data["amount_kopecks"]:
            raise Error(409,"Сумма не совпадает")
        seen=db.execute("SELECT * FROM receipts_in WHERE operation_id=? OR order_id=?",(data["operation_id"],ref)).fetchone()
        if seen:
            if seen["order_id"]==ref and seen["operation_id"]==data["operation_id"] and order["state"]=="paid":
                return
            raise Error(409,"Поступление уже учтено")
        if order["state"]=="paid":
            raise Error(409,"Счёт уже оплачен")
        db.execute("INSERT INTO receipts_in VALUES(?,?,?,?,?)",(data["operation_id"],ref,order["amount"],day.isoformat(),actor))
        store.mark_paid(db,order,actor)
