"""Generate pricing with the site's common navigation and the authoritative catalog."""
import json
import sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from api.payments.catalog import PLANS

def render(nav_html, footer_html):
    title="Тарифы CRM «Молния» — стоимость доступа от 14 000 ₽ в год"
    description="CRM «Молния» для онлайн-записи, работы с клиентами и учёта зарплат. Год за 14 000 ₽ или два года за 28 000 ₽ и ещё 3 месяца в подарок. Оплата картой или по счёту."
    faq=[
        ("Когда начнётся срок подписки?", "С даты подключения. После подтверждения оплаты менеджер свяжется с вами и согласует подключение."),
        ("Можно ли платить помесячно?", "Подписка оплачивается одним платежом за весь срок. Стоимость месяца указана для сравнения двух вариантов."),
        ("Как получить три месяца в подарок?", "За 28 000 ₽ вы получите 24 оплаченных месяца и ещё 3 в подарок. До 31 декабря 2026 года включительно такой же бонус действует при покупке года за 14 000 ₽. Доступный срок отображается при оформлении."),
        ("Как получить счёт для ИП или организации?", "Выберите «Как юридическое лицо» и срок подписки. Перейдите к оформлению, укажите ИНН и контакты, выберите оплату по счёту и скачайте PDF."),
        ("Будут ли автоматические списания?", "Нет. Подключение оплачивается один раз. Продлить доступ можно отдельно."),
        ("Можно ли сначала попробовать CRM?", "Да, тестовый доступ предоставляется на 14 дней бесплатно."),
        ("Поможете ли перенести данные из другой CRM?", "Менеджер поможет разобраться с переносом данных и настройкой сервиса."),
        ("Отличается ли набор функций при выборе срока?", "Нет. На обоих сроках доступен одинаковый набор функций CRM, перечисленный на этой странице."),
    ]
    # Keep the shared legal/contact footer, without the lead form.
    footer_html = '<footer class="mt-footer mt-footer--home" id="contact"><div class="mt-footer-inner">' + footer_html.split('<div class="mt-footer-inner">', 1)[1]
    footer_html = footer_html.replace('href="#beta"', 'href="/start"')
    nav_html = nav_html.replace('href="#beta"', 'href="#pricing"').replace('Получить тестовый доступ', 'Получить доступ')
    schema=[{"@context":"https://schema.org","@type":"SoftwareApplication","name":"CRM Молния","applicationCategory":"BusinessApplication","operatingSystem":"Web","offers":[{"@type":"Offer","name":f"{p.paid_months} месяцев" + (" + 3 в подарок" if p.bonus_months else ""),"price":p.amount//100,"priceCurrency":"RUB"} for p in PLANS.values()]},
            {"@context":"https://schema.org","@type":"BreadcrumbList","itemListElement":[{"@type":"ListItem","position":1,"name":"Главная","item":"https://molniya-tech.ru/"},{"@type":"ListItem","position":2,"name":"Тарифы","item":"https://molniya-tech.ru/pricing"}]},
            {"@context":"https://schema.org","@type":"FAQPage","mainEntity":[{"@type":"Question","name":q,"acceptedAnswer":{"@type":"Answer","text":a}} for q,a in faq]}]
    checkout=(ROOT/"scripts/payment_checkout.html").read_text()
    for suffix in ("12","24"):
        plan=PLANS["molniya_"+suffix]
        checkout=checkout.replace("@PRICE"+suffix+"@",f"{plan.amount//100:,}".replace(","," ")+" ₽").replace("@MONTHS"+suffix+"@",str(plan.paid_months+plan.bonus_months))
        monthly = round(plan.amount / 100 / (plan.paid_months + plan.bonus_months))
        checkout = checkout.replace("@MONTHLY"+suffix+"@", f"{monthly:,}".replace(",", " ")+" ₽")
    short, long = PLANS["molniya_12"], PLANS["molniya_24"]
    short_month = short.amount / (short.paid_months + short.bonus_months)
    long_month = long.amount / (long.paid_months + long.bonus_months)
    checkout = checkout.replace("@SAVINGS@", str(round((1 - long_month / short_month) * 100)))
    faq_html="".join(f'<details class="payment-faq"><summary>{q}</summary><p>{a}</p></details>' for q,a in faq)
    return f"""<!doctype html><html lang="ru"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{title}</title><meta name="description" content="{description}"><link rel="canonical" href="https://molniya-tech.ru/pricing">
<meta property="og:title" content="{title}"><meta property="og:description" content="{description}"><meta property="og:type" content="website"><meta property="og:url" content="https://molniya-tech.ru/pricing"><meta property="og:image" content="https://molniya-tech.ru/assets/img/schedule.jpg">
<meta name="twitter:card" content="summary_large_image"><meta name="twitter:title" content="{title}"><meta name="twitter:description" content="{description}">
<link rel="icon" href="/favicon.ico"><link rel="stylesheet" href="/styles.css?v=seo-27"><link rel="stylesheet" href="/payments.css?v=manual-1">
<script type="application/ld+json">{json.dumps(schema,ensure_ascii=False)}</script></head><body><div class="mt-page"><div class="mt-content">{nav_html}
{checkout}
<section class="mt-payment pricing-faq" id="pricing-faq" aria-label="Вопросы и ответы"><h2>Вопросы об оплате и подключении</h2><div>{faq_html}</div></section>
<section class="mt-payment pricing-end" id="pricing-end"><h2 id="pricing-recap">27 месяцев за 28 000 ₽</h2><button id="end-go" class="mt-btn mt-btn-cta" type="button" disabled>Перейти к оформлению →</button><p><a href="/start">Попробовать бесплатно 14 дней</a></p></section>
{footer_html}</div>
<div class="mt-cookie-banner" id="mt-cookie-banner" role="dialog" aria-live="polite"><p class="mt-cookie-text">Мы используем файлы cookie и Яндекс.Метрику для аналитики сайта. Подробнее в <a href="/privacy#cookies" class="mt-link-accent">политике конфиденциальности</a>.</p><button class="mt-btn mt-cookie-accept" type="button" id="mt-cookie-accept">Понятно</button></div></div><script src="/script.js?v=lead-2" defer></script><script src="/metrika.js?v=2" defer data-payment-analytics></script><script src="/payments.js?v=manual-1" defer></script></body></html>"""
