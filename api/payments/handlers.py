"""Same-origin payment HTTP endpoints."""
import hmac
import json
import re
import sqlite3
import threading
from collections import defaultdict, deque
from contextlib import closing
from http.cookies import SimpleCookie
from pathlib import Path
from urllib.parse import urlsplit
from . import config, service, store
from .catalog import current_catalog

COOKIE="__Host-molniya-pay"
limit_lock=threading.Lock()
limits=defaultdict(deque)

def limited(key, cap):
    with limit_lock:
        now=store.now()
        if len(limits)>5000:
            for old in list(limits):
                if not limits[old] or limits[old][-1]<now-60:
                    del limits[old]
        values=limits[key]
        while values and values[0]<now-60:
            values.popleft()
        if len(values)>=cap:
            raise service.Error(429,"Слишком много запросов. Повторите позже")
        values.append(now)

def cookie_name():
    return "molniya-pay-dev" if config.origin().startswith("http://127.0.0.1:") else COOKIE

def session(handler, create=False):
    raw=SimpleCookie()
    try:
        raw.load(handler.headers.get("Cookie",""))
        value=raw[cookie_name()].value if cookie_name() in raw else ""
    except Exception:
        value=""
    if not re.fullmatch(r"[A-Za-z0-9_-]{43}",value):
        value=""
    with store.transaction(config.path()) as db:
        found=db.execute("SELECT hash FROM sessions WHERE hash=? AND expires>?",(store.digest(value),store.now())).fetchone() if value else None
        if not found:
            if not create:
                raise service.Error(403,"Откройте страницу оформления заново")
            value=store.token()
            db.execute("INSERT INTO sessions VALUES(?,?)",(store.digest(value),store.now()+86400*30))
    csrf=store.digest("csrf:"+value)
    if not create and not hmac.compare_digest(handler.headers.get("X-CSRF-Token",""),csrf):
        raise service.Error(403,"Обновите страницу оформления")
    return value,csrf

def respond(handler,status,payload,headers=None,content_type="application/json; charset=utf-8"):
    content=json.dumps(payload,ensure_ascii=False).encode() if not isinstance(payload,bytes) else payload
    handler.send_response(status)
    handler.send_header("Content-Type",content_type)
    handler.send_header("Cache-Control","no-store")
    handler.send_header("Referrer-Policy","no-referrer")
    handler.send_header("X-Content-Type-Options","nosniff")
    handler.send_header("Content-Length",str(len(content)))
    for key,value in (headers or {}).items():
        handler.send_header(key,value)
    handler.end_headers()
    handler.wfile.write(content)

def body(handler):
    if handler.headers.get("Content-Type","").split(";")[0]!="application/json":
        raise service.Error(400,"Ожидается JSON")
    try:
        size=int(handler.headers.get("Content-Length","0"))
        if not 0<size<=16384:
            raise ValueError()
        data=json.loads(handler.rfile.read(size))
        if not isinstance(data,dict):
            raise ValueError()
        return data
    except (ValueError, UnicodeError):
        raise service.Error(400,"Некорректный запрос")

def public_plans():
    version, plans = current_catalog()
    return {"catalog_version":version,"terms_version":config.TERMS_VERSION,"privacy_version":config.PRIVACY_VERSION,
            "methods":{group:config.methods() for group in ("person","business")},
            "plans":[{"id":p.id,"amount_kopecks":p.amount,"paid_months":p.paid_months,"bonus_months":p.bonus_months} for p in plans.values()]}

def dispatch(handler, validate_contact):
    path=urlsplit(handler.path).path
    route=path.removeprefix("/api/payments")
    method=handler.command
    try:
        if route=="/plans" and method=="GET":
            return respond(handler,200,public_plans())
        if route=="/tbank/notify" and method=="POST":
            data=body(handler)
            terminal,password=config.terminal()
            result=store.apply_card_notification(config.path(),data,terminal,password)
            if result=="unauthorized":
                return respond(handler,403,{"error":"Invalid signature"})
            return respond(handler,200,b"OK",content_type="text/plain")
        if route.startswith("/staff/"):
            raise service.Error(404,"Не найдено")
        if method!="POST":
            raise service.Error(404,"Не найдено")
        if handler.headers.get("Origin")!=config.origin():
            raise service.Error(403,"Недопустимый источник запроса")
        data=body(handler)
        limited(route+":"+handler.client_address[0],120 if route=="/status" else 40)
        if route=="/session":
            service.check_keys(data,())
            raw,csrf=session(handler,create=True)
            flags="; Secure" if cookie_name()==COOKIE else ""
            return respond(handler,200,{"csrf":csrf},{"Set-Cookie":f"{cookie_name()}={raw}; Max-Age=2592000; Path=/; HttpOnly; SameSite=Lax{flags}"})
        raw,_=session(handler)
        sid=store.digest(raw)
        if route=="/payer":
            limited("payer-session:"+sid,12)
            service.check_keys(data,("inn",))
            return respond(handler,200,service.payer(config.path(),sid,data["inn"]))
        if route=="/orders":
            key=handler.headers.get("Idempotency-Key","")
            if not re.fullmatch(r"[A-Za-z0-9_-]{16,100}",key):
                raise service.Error(400,"Отсутствует ключ заказа")
            limited("order-session:"+sid,8)
            docs_dir=Path(config.env("MOLNIYA_PAY_POLICY_DIR",str(Path(__file__).resolve().parents[2])))
            docs=[(docs_dir/name).read_text() for name in ("payment-terms.html","payment-privacy.html")]
            return respond(handler,201,service.create(config.path(),sid,data,key,validate_contact,docs))
        service.check_keys(data,("ref",))
        ref=data["ref"]
        if route=="/pay":
            return respond(handler,200,service.start_payment(config.path(),sid,ref))
        if route=="/status":
            return respond(handler,200,service.snapshot(config.path(),ref,sid))
        if route=="/invoice":
            with closing(store.connect(config.path())) as db:
                service.order_for(db,ref,sid)
                inv=db.execute("SELECT number,pdf FROM invoices WHERE order_id=?",(ref,)).fetchone()
                if not inv or not inv["pdf"]:
                    raise service.Error(404,"Счёт ещё не сформирован")
                return respond(handler,200,inv["pdf"],{"Content-Disposition":f'attachment; filename="M-{inv["number"]:06d}.pdf"'}, "application/pdf")
        raise service.Error(404,"Не найдено")
    except service.Error as exc:
        headers={"Retry-After":"60"} if exc.status==429 else {}
        respond(handler,exc.status,{"code":exc.code,"message":exc.message},headers)
    except (sqlite3.Error,OSError,ValueError,TypeError,KeyError):
        respond(handler,503,{"code":"unavailable","message":"Сервис временно недоступен. Повторите позже"})
