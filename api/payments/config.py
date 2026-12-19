"""Payment configuration. New sales are disabled until explicitly enabled."""
import json
import os
from pathlib import Path

def env(name, default=""):
    return os.getenv(name, default).strip()

def enabled(name):
    return env(name).lower() in {"1", "true", "yes"}

def origin():
    return env("MOLNIYA_PAY_PUBLIC_ORIGIN", "https://molniya-tech.ru").rstrip("/")

def mode():
    return env("MOLNIYA_PAY_ENV", "production")

def path():
    return Path(env("MOLNIYA_PAY_DB_PATH", "/payments-data/payments.sqlite3"))

def terminal():
    return env("TBANK_TERMINAL_KEY"), env("TBANK_TERMINAL_PASSWORD")

def seller():
    return json.loads(env("MOLNIYA_PAY_SELLER_CONFIG") or "{}")

def methods():
    from .mail import configured
    try:
        company = seller()
        invoice = (enabled("MOLNIYA_PAY_INVOICE_ENABLED") and
                   all(company.get(k) for k in ("name", "inn", "kpp", "address", "account", "bank", "bik", "corr", "vat")) and
                   configured())
    except (ValueError, TypeError, AttributeError):
        invoice = False
    key, password = terminal()
    card = (enabled("MOLNIYA_PAY_CARD_ENABLED") and bool(key and password) and
            ((mode() == "sandbox" and key.endswith("DEMO")) or
             (mode() == "production" and not key.endswith("DEMO")
              and not enabled("MOLNIYA_PAY_RECEIPT_DEMO_ONLY"))) and
            env("MOLNIYA_PAY_RECEIPT_MODE") in {"bank", "external"} and configured() and
            (env("MOLNIYA_PAY_RECEIPT_MODE") != "bank" or all(env(k) for k in (
                "MOLNIYA_PAY_TAXATION","MOLNIYA_PAY_TAX","MOLNIYA_PAY_PAYMENT_METHOD","MOLNIYA_PAY_PAYMENT_OBJECT"))))
    return {"card": bool(card), "invoice": bool(invoice)}

TERMS_VERSION = "pay-1"
PRIVACY_VERSION = "pay-1"
