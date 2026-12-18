"""T-Bank acquiring request signing and notification authentication."""
import hashlib
import hmac
from pathlib import Path

# https://gu-st.ru/content/lending/russian_trusted_root_ca_pem.crt
# Scope this trust anchor to securepay requests only.
BANK_CA = str(Path(__file__).with_name("russian-trusted-root.pem"))


def signature(payload, password):
    if not password:
        raise ValueError("Terminal password is not configured")
    fields = {k: v for k, v in payload.items()
              if k != "Token" and v is not None
              and isinstance(v, (str, int, float, bool))}
    fields["Password"] = password
    def canonical(value):
        if isinstance(value, bool):
            return str(value).lower()
        return str(value)
    value = "".join(canonical(fields[k]) for k in sorted(fields))
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def authentic(payload, terminal, password):
    token = payload.get("Token")
    if not isinstance(token, str) or not password or not terminal:
        return False
    if not hmac.compare_digest(str(payload.get("TerminalKey", "")), terminal):
        return False
    return hmac.compare_digest(signature(payload, password), token)


def call(method, fields, terminal, password, mode):
    import requests
    # T-Bank routes DEMO terminals through securepay, including the card test cases.
    if mode not in ("sandbox", "production") or (mode == "sandbox") != terminal.endswith("DEMO"):
        raise ValueError("Terminal and payment mode do not match")
    base = "https://securepay.tinkoff.ru"
    payload = dict(fields, TerminalKey=terminal)
    payload["Token"] = signature(payload, password)
    res = requests.post(f"{base}/v2/{method}", json=payload, verify=BANK_CA, timeout=(4,12), allow_redirects=False)
    res.raise_for_status()
    result = res.json()
    if not isinstance(result, dict):
        raise ValueError("Invalid bank response")
    return result


def valid_url(value):
    from urllib.parse import urlsplit
    try:
        url = urlsplit(value)
        return (url.scheme == "https" and not url.username and not url.password and url.port in (None,443)
                and url.hostname in {"securepayments.tinkoff.ru","securepay.tinkoff.ru","securepayment.tinkoff.ru",
                                     "securepayments.tbank.ru","securepay.tbank.ru","payment.tbank.ru",
                                     "pay.tbank-online.com"})
    except (TypeError, ValueError):
        return False
