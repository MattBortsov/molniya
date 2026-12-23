"""Private, durable storage for lead applications and consent evidence."""

from __future__ import annotations

import hashlib
import json
import os
import sqlite3
import uuid
from contextlib import closing
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any


SITE_ROOT = Path(__file__).resolve().parent.parent
SUBMIT_CONSENT_TEXT = "Нажимая на кнопку, вы соглашаетесь на обработку персональных данных в соответствии с политикой конфиденциальности."
CONSENT_TEXT = "Я даю своё согласие на обработку персональных данных в соответствии с политикой конфиденциальности."
POLICY_URL = "https://molniya-tech.ru/privacy"
FORM_NAMES = {
    "home": "Главная — бесплатный доступ",
    "beta": "Главная — бета-тестирование",
    "auto": "Автобизнес — бесплатный доступ",
    "detailing": "Детейлинг — бесплатный доступ",
    "tire-service": "Шиномонтаж — бесплатный доступ",
    "beauty": "Красота — бесплатный доступ",
    "barbershop": "Барбершопы — бесплатный доступ",
    "nails": "Студии маникюра — бесплатный доступ",
    "brows": "Студии ресниц и бровей — бесплатный доступ",
    "epilation": "Студии эпиляции — бесплатный доступ",
    "tattoo": "Тату-студии — бесплатный доступ",
    "health": "Здоровье — бесплатный доступ",
    "massage": "Массажные салоны — бесплатный доступ",
    "spaces": "Аренда пространств — бесплатный доступ",
    "photostudios": "Фотостудии — бесплатный доступ",
    "videopavilion": "Видеопавильоны и студии — бесплатный доступ",
    "recording-studio": "Студии звукозаписи и подкастные — бесплатный доступ",
    "equipment-rental": "Рентал съемочной техники — бесплатный доступ",
    "quests": "Квесты и перформансы — бесплатный доступ",
    "vr-arena": "VR-арены и клубы — бесплатный доступ",
    "karting": "Картинг-центры — бесплатный доступ",
    "anticafe": "Антикафе и тайм-клубы — бесплатный доступ",
    "saunas": "Бани и сауны — бесплатный доступ",
    "glamping": "Глэмпинги и беседки — бесплатный доступ",
    "furniture-cleaning": "Химчистка мебели — бесплатный доступ",
    "window-cleaning": "Мойка окон — бесплатный доступ",
    "pest-control": "Дезинсекция и СЭС — бесплатный доступ",
    "cleaning": "Клининг — бесплатный доступ",
    "psychologist": "Психологи — бесплатный доступ",
    "psychotherapist": "Психотерапевты — бесплатный доступ",
    "stretching": "Студии растяжки — бесплатный доступ",
    "yoga": "Студии йоги — бесплатный доступ",
    "trainers": "Персональные тренеры — бесплатный доступ",
    "martial-arts": "Клубы единоборств — бесплатный доступ",
    "education": "Образование — бесплатный доступ",
    "dance": "Студии танцев — бесплатный доступ",
    "kids-center": "Детские центры — бесплатный доступ",
    "pets": "Груминг-салоны — бесплатный доступ",
    "repair": "Ремонт и сервис — бесплатный доступ",
    "pricing": "Тарифы — заявка на подключение",
    "dikidi": "Переход с DIKIDI — 3 месяца бесплатно",
    "yclients": "Переход с YCLIENTS — 3 месяца бесплатно",
    "about": "О компании — заявка на подключение",
    "calendar": "Производственный календарь — бесплатный доступ",
    "inn": "Проверка контрагента — бесплатный доступ",
    "margin": "Калькулятор доходности — бесплатный доступ",
    "carwash_weather": "Индекс мойки авто — бесплатный доступ",
    "qr": "Генератор QR-кодов — бесплатный доступ",
    "salary": "Калькулятор зарплат — бесплатный доступ",
    "pricelist": "Конструктор прайс-листов — бесплатный доступ",
    "acquiring": "Калькулятор эквайринга — бесплатный доступ",
    "tools": "Инструменты для бизнеса — бесплатный доступ",
    "shifts": "Генератор графиков смен — бесплатный доступ",
    "start": "Быстрый старт — заявка на подключение",
    "blog": "Блог — тестовый доступ",
}
SOURCE_PATHS = {
    "home": "/",
    "beta": "/#beta",
    "auto": "/auto",
    "detailing": "/detailing",
    "tire-service": "/tire-service",
    "beauty": "/beauty",
    "barbershop": "/barbershop",
    "nails": "/nails",
    "brows": "/brows",
    "epilation": "/epilation",
    "tattoo": "/tattoo",
    "health": "/health",
    "massage": "/massage",
    "spaces": "/spaces",
    "photostudios": "/photostudios",
    "videopavilion": "/videopavilion",
    "recording-studio": "/recording-studio",
    "equipment-rental": "/equipment-rental",
    "quests": "/quests",
    "vr-arena": "/vr-arena",
    "karting": "/karting",
    "anticafe": "/anticafe",
    "saunas": "/saunas",
    "glamping": "/glamping",
    "furniture-cleaning": "/furniture-cleaning",
    "window-cleaning": "/window-cleaning",
    "pest-control": "/pest-control",
    "cleaning": "/cleaning",
    "psychologist": "/psychologist",
    "psychotherapist": "/psychotherapist",
    "stretching": "/stretching",
    "yoga": "/yoga",
    "trainers": "/trainers",
    "martial-arts": "/martial-arts",
    "education": "/education",
    "dance": "/dance",
    "kids-center": "/kids-center",
    "pets": "/pets",
    "repair": "/repair",
    "pricing": "/pricing",
    "dikidi": "/dikidi",
    "yclients": "/yclients",
    "about": "/about",
    "calendar": "/tools/calendar",
    "inn": "/tools/inn",
    "margin": "/tools/margin",
    "carwash_weather": "/tools/carwash-weather",
    "qr": "/tools/qr",
    "salary": "/tools/salary",
    "pricelist": "/tools/pricelist",
    "acquiring": "/tools/acquiring",
    "tools": "/tools",
    "shifts": "/tools/shifts",
    "start": "/start",
    "blog": "/blog",
}


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _db_path() -> Path:
    return Path(os.getenv("LEADS_DB_PATH", SITE_ROOT / ".leads-data" / "leads.sqlite3"))


def _policy_path() -> Path:
    return Path(os.getenv("LEADS_POLICY_PATH", SITE_ROOT / "privacy.html"))


def _connect() -> sqlite3.Connection:
    path = _db_path()
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    try:
        fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_RDWR, 0o600)
    except FileExistsError:
        pass
    else:
        os.close(fd)
    connection = sqlite3.connect(path, timeout=5)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    return connection


def init_db() -> None:
    with closing(_connect()) as connection, connection:
        connection.executescript("""
            CREATE TABLE IF NOT EXISTS consent_documents (
                sha256 TEXT PRIMARY KEY,
                url TEXT NOT NULL,
                html TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS leads (
                id TEXT PRIMARY KEY,
                received_at_utc TEXT NOT NULL,
                name TEXT NOT NULL,
                email TEXT NOT NULL,
                phone TEXT NOT NULL,
                source_slug TEXT NOT NULL DEFAULT 'home',
                form_name TEXT NOT NULL DEFAULT 'Главная — бесплатный доступ',
                consent_checked INTEGER NOT NULL CHECK (consent_checked = 1),
                consent_text TEXT NOT NULL,
                consent_document_sha256 TEXT NOT NULL REFERENCES consent_documents(sha256),
                telegram_sent_at_utc TEXT,
                telegram_attempts INTEGER NOT NULL DEFAULT 0,
                telegram_last_attempt_at_utc TEXT,
                utm_json TEXT NOT NULL DEFAULT '{}'
            );
            CREATE INDEX IF NOT EXISTS leads_pending_telegram
            ON leads(telegram_sent_at_utc, telegram_last_attempt_at_utc);
        """)
        connection.execute("""CREATE TABLE IF NOT EXISTS lead_email_outbox (lead_id TEXT PRIMARY KEY REFERENCES leads(id), sent_at TEXT, attempts INTEGER DEFAULT 0, next_try INTEGER DEFAULT 0)""")
        columns = {row["name"] for row in connection.execute("PRAGMA table_info(leads)")}
        if "source_slug" not in columns:
            connection.execute("ALTER TABLE leads ADD COLUMN source_slug TEXT NOT NULL DEFAULT 'home'")
        if "form_name" not in columns:
            connection.execute("ALTER TABLE leads ADD COLUMN form_name TEXT NOT NULL DEFAULT 'Главная — бесплатный доступ'")
        if "consent_method" not in columns:
            connection.execute("ALTER TABLE leads ADD COLUMN consent_method TEXT NOT NULL DEFAULT 'checkbox'")
        if "utm_json" not in columns:
            connection.execute("ALTER TABLE leads ADD COLUMN utm_json TEXT NOT NULL DEFAULT '{}'")


def save_lead(lead: dict[str, Any]) -> dict[str, Any]:
    """Save the accepted application and the exact policy shown at submission."""
    policy_bytes = _policy_path().read_bytes()
    policy_sha256 = hashlib.sha256(policy_bytes).hexdigest()
    policy_html = policy_bytes.decode("utf-8")
    utm = lead.get("utm") if isinstance(lead.get("utm"), dict) else {}
    record = {
        "id": uuid.uuid4().hex,
        "received_at_utc": _now(),
        "name": lead["name"],
        "email": lead["email"],
        "phone": lead["phone"],
        "source_slug": lead.get("source_slug", "home"),
        "form_name": lead.get("form_name", FORM_NAMES["home"]),
        "consent_method": lead.get("consent_method", "checkbox"),
        "consent_text": SUBMIT_CONSENT_TEXT if lead.get("consent_method") == "submit_v1" else CONSENT_TEXT,
        "consent_document_sha256": policy_sha256,
        "utm": utm,
    }
    with closing(_connect()) as connection, connection:
        connection.execute(
            "INSERT OR IGNORE INTO consent_documents (sha256, url, html) VALUES (?, ?, ?)",
            (policy_sha256, POLICY_URL, policy_html),
        )
        connection.execute(
            """INSERT INTO leads
               (id, received_at_utc, name, email, phone, source_slug, form_name,
                consent_checked, consent_method, consent_text, consent_document_sha256, utm_json)
               VALUES (?, ?, ?, ?, ?, ?, ?, 1, ?, ?, ?, ?)""",
            (
                record["id"], record["received_at_utc"], record["name"], record["email"],
                record["phone"], record["source_slug"], record["form_name"],
                record["consent_method"], record["consent_text"], record["consent_document_sha256"],
                json.dumps(utm, ensure_ascii=False),
            ),
        )
        connection.execute("INSERT OR IGNORE INTO lead_email_outbox(lead_id) VALUES(?)", (record["id"],))
    return record


def mark_telegram_attempt(lead_id: str, sent: bool) -> None:
    now = _now()
    with closing(_connect()) as connection, connection:
        connection.execute(
            """UPDATE leads SET telegram_attempts = telegram_attempts + 1,
               telegram_last_attempt_at_utc = ?,
               telegram_sent_at_utc = CASE WHEN ? THEN ? ELSE telegram_sent_at_utc END
               WHERE id = ?""",
            (now, sent, now, lead_id),
        )


def pending_telegram_leads(limit: int = 20) -> list[dict[str, Any]]:
    cutoff = (datetime.now(timezone.utc) - timedelta(seconds=60)).isoformat(timespec="seconds")
    with closing(_connect()) as connection:
        rows = connection.execute(
            """SELECT id, received_at_utc, name, email, phone, source_slug, form_name,
                      consent_method, consent_text, consent_document_sha256, utm_json
               FROM leads
               WHERE telegram_sent_at_utc IS NULL
                 AND (telegram_last_attempt_at_utc IS NULL OR telegram_last_attempt_at_utc <= ?)
               ORDER BY received_at_utc LIMIT ?""",
            (cutoff, limit),
        ).fetchall()
    result: list[dict[str, Any]] = []
    for row in rows:
        item = dict(row)
        raw_utm = item.pop("utm_json", "{}")
        try:
            parsed_utm = json.loads(raw_utm) if isinstance(raw_utm, str) else {}
        except json.JSONDecodeError:
            parsed_utm = {}
        item["utm"] = parsed_utm if isinstance(parsed_utm, dict) else {}
        result.append(item)
    return result


def retry_lead_email() -> None:
    import time
    if __package__:
        from .payments import mail
    else:
        from payments import mail
    if not mail.configured():
        return
    now = int(time.time())
    with closing(_connect()) as connection, connection:
        connection.execute("BEGIN IMMEDIATE")
        row = connection.execute("""SELECT l.id,l.name,l.email,q.attempts FROM lead_email_outbox q
            JOIN leads l ON l.id=q.lead_id WHERE q.sent_at IS NULL AND q.next_try<=?
            ORDER BY q.next_try LIMIT 1""", (now,)).fetchone()
        if not row:
            return
        connection.execute("UPDATE lead_email_outbox SET attempts=attempts+1,next_try=? WHERE lead_id=?",
                           (now+120,row["id"]))
    try:
        mail.lead_confirmation(dict(row))
    except Exception:
        with closing(_connect()) as connection, connection:
            connection.execute("UPDATE lead_email_outbox SET next_try=? WHERE lead_id=?",
                               (now+min(3600,60*2**min(6,row["attempts"])),row["id"]))
    else:
        with closing(_connect()) as connection, connection:
            connection.execute("UPDATE lead_email_outbox SET sent_at=? WHERE lead_id=?", (_now(),row["id"]))


def run_email_worker() -> None:
    import time
    while True:
        try:
            retry_lead_email()
        except (OSError, sqlite3.Error):
            pass
        time.sleep(5)
