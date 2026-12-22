"""Durable e-mail invoice and Telegram notification delivery."""
import json
from contextlib import closing
import requests
from . import config,store

def deliver(path,event):
    with closing(store.connect(path)) as db:
        order=db.execute("SELECT * FROM orders WHERE id=?",(event["order_id"],)).fetchone()
        invoice=db.execute("SELECT * FROM invoices WHERE order_id=?",(order["id"],)).fetchone()
    contact=json.loads(order["contact"])
    if event["event"]=="invoice_email":
        from .mail import send
        number=f"M-{invoice['number']:06d}"
        send(contact["email"],f"Счёт Молнии {number}",
             "Счёт во вложении. После поступления оплаты менеджер свяжется с вами и подключит вас к Молнии.",
             (number+".pdf",invoice["pdf"]))
        return
    if event["event"]=="payment_email":
        from .mail import send
        total=order["paid_months"]+order["bonus_months"]
        send(contact["email"],"Оплата Молнии подтверждена",
             f"Здравствуйте, {contact['name']}!\n\nМы получили оплату за доступ к CRM «Молния» на {total} месяцев. Менеджер свяжется с вами и подключит доступ.\n\nНомер заказа: {order['id'][:10].upper()}\nСумма: {order['amount']/100:.0f} ₽\n\nСпасибо, что выбрали Молнию!\nКоманда Молнии")
        return
    key=config.env("TELEGRAM_BOT_TOKEN")
    chat=config.env("MOLNIYA_PAY_MANAGER_CHAT_ID") or config.env("TELEGRAM_LEADS_CHAT_ID")
    if not key or not chat:
        raise RuntimeError("Notification channel not configured")
    heading={"invoice_issued":"Выставлен счёт, ожидает оплаты","payment_confirmed":"Оплата подтверждена",
             "bank_review":"Платёж требует сверки","duplicate_payment_review":"Повторная оплата требует сверки",
             "refunded":"Возврат платежа","partially_refunded":"Частичный возврат"}.get(event["event"],"Заказ")
    payer=json.loads(order["payer"])
    number=f"M-{invoice['number']:06d}" if invoice else order["id"][:10].upper()
    method="Банковская карта" if order["method"]=="card" else "По счёту"
    message=(f"{heading}\nЗаказ {number}\n{order['amount']/100:.0f} ₽ · "
             f"{order['paid_months']+order['bonus_months']} мес. · {method}\n"
             f"Имя: {contact.get('name','')}\nТелефон: {contact.get('phone','')}\nEmail: {contact.get('email','')}")
    if payer.get("inn"):
        message+=f"\nПлательщик: {payer.get('name','')}\nИНН: {payer['inn']}"
    if payer.get("source") == "manual":
        message += "\nРеквизиты введены вручную. Сверьте их перед подключением."
    if event["event"]=="invoice_issued":
        message+="\nПроверьте поступление по счёту в Т-Бизнесе перед подключением."
    elif event["event"]=="payment_confirmed":
        message+="\nСвяжитесь с клиентом и подключите оплаченный срок."
    proxy=config.env("TELEGRAM_PROXY_URL") or config.env("OPENROUTER_PROXY_URL")
    if proxy.startswith("socks5://"):
        proxy="socks5h://"+proxy.removeprefix("socks5://")
    response=requests.post(f"https://api.telegram.org/bot{key}/sendMessage",json={"chat_id":chat,"text":message},
                           proxies={"https":proxy} if proxy else None,timeout=10)
    response.raise_for_status()
    if response.json().get("ok") is not True:
        raise RuntimeError("Notification rejected")

def retry(path):
    with store.transaction(path) as db:
        event=db.execute("SELECT * FROM outbox WHERE sent_at IS NULL AND next_try<=? ORDER BY id LIMIT 1",(store.now(),)).fetchone()
        if not event:
            return
        db.execute("UPDATE outbox SET tries=tries+1,next_try=? WHERE id=?",(store.now()+120,event["id"]))
    try:
        deliver(path,event)
    except Exception:
        with store.transaction(path) as db:
            db.execute("UPDATE outbox SET next_try=?,last_error='delivery_failed' WHERE id=?",(store.now()+min(3600,60*2**min(6,event["tries"])),event["id"]))
    else:
        with store.transaction(path) as db:
            db.execute("UPDATE outbox SET sent_at=?,last_error=NULL WHERE id=?",(store.now(),event["id"]))
