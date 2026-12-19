"""Generate pricing with the site's common navigation and the authoritative catalog."""
import json
import sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from api.payments.catalog import PLANS

def render(nav_html, footer_html):
    title="Тарифы CRM Молния — 1 год за 14 000 ₽ или 2 года за 28 000 ₽"
    description="CRM Молния: год доступа за 14 000 ₽, два года за 28 000 ₽ и три месяца в подарок. Оплата картой или по счёту."
    faq=[("Что входит в доступ?","Онлайн-запись, журнал визитов, база клиентов, графики и учёт времени сотрудников, учёт зарплат, напоминания, отчёты и другие возможности. Состав дополнительных блоков уточнит менеджер."),
         ("Сколько стоит доступ к Молнии?","14 000 ₽ за год или 28 000 ₽ за два года и ещё три месяца в подарок."),
         ("Как подключат доступ?","После подтверждения оплаты менеджер свяжется с вами и подключит Молнию."),
         ("Как оплатить?","Банковской картой через Т-Банк или по счёту.")]
    schema=[{"@context":"https://schema.org","@type":"SoftwareApplication","name":"CRM Молния","applicationCategory":"BusinessApplication","operatingSystem":"Web","offers":[{"@type":"Offer","name":f"{p.paid_months} месяцев" + (" + 3 в подарок" if p.bonus_months else ""),"price":p.amount//100,"priceCurrency":"RUB"} for p in PLANS.values()]},
            {"@context":"https://schema.org","@type":"BreadcrumbList","itemListElement":[{"@type":"ListItem","position":1,"name":"Главная","item":"https://molniya-tech.ru/"},{"@type":"ListItem","position":2,"name":"Тарифы","item":"https://molniya-tech.ru/pricing"}]},
            {"@context":"https://schema.org","@type":"FAQPage","mainEntity":[{"@type":"Question","name":q,"acceptedAnswer":{"@type":"Answer","text":a}} for q,a in faq]}]
    checkout=(ROOT/"scripts/payment_checkout.html").read_text()
    for suffix in ("12","24"):
        plan=PLANS["molniya_"+suffix]
        checkout=checkout.replace("@PRICE"+suffix+"@",f"{plan.amount//100:,}".replace(","," ")+" ₽").replace("@MONTHS"+suffix+"@",str(plan.paid_months+plan.bonus_months))
    faq_html="".join(f'<details class="payment-faq"><summary>{q}</summary><p>{a}</p></details>' for q,a in faq)
    return f"""<!doctype html><html lang="ru"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{title}</title><meta name="description" content="{description}"><link rel="canonical" href="https://molniya-tech.ru/pricing">
<meta property="og:title" content="{title}"><meta property="og:description" content="{description}"><meta property="og:type" content="website"><meta property="og:url" content="https://molniya-tech.ru/pricing"><meta property="og:image" content="https://molniya-tech.ru/assets/img/schedule.jpg">
<meta name="twitter:card" content="summary_large_image"><meta name="twitter:title" content="{title}"><meta name="twitter:description" content="{description}">
<link rel="icon" href="/favicon.ico"><link rel="stylesheet" href="/styles.css"><link rel="stylesheet" href="/payments.css?v=3">
<script type="application/ld+json">{json.dumps(schema,ensure_ascii=False)}</script></head><body><div class="mt-page"><div class="mt-content">{nav_html}
{checkout}
<section class="mt-payment" aria-label="Вопросы и ответы"><h2>Частые вопросы</h2>{faq_html}<p style="margin-top:16px"><a href="/start">Получить тестовый доступ</a></p></section>
{footer_html}</div></div><script src="/script.js" defer></script><script src="/payments.js?v=1" defer></script></body></html>"""
