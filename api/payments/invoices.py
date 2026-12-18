"""Render a private, immutable PDF and payment QR."""
import io
import json
import os
from datetime import datetime, timezone
from xml.sax.saxutils import escape

def render(order, invoice):
    import qrcode
    from reportlab.lib import colors
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.utils import ImageReader
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle, Image
    from reportlab.lib.pagesizes import A4

    s = json.loads(invoice["seller"])
    payer = json.loads(order["payer"])
    contact = json.loads(order["contact"])
    date = datetime.fromtimestamp(order["created_at"], timezone.utc).strftime("%d.%m.%Y")
    due = datetime.fromtimestamp(invoice["due_at"], timezone.utc).strftime("%d.%m.%Y")
    number = f"M-{invoice['number']:06d}"
    purpose = f"Оплата счёта {number} от {date}. {s['vat']}"
    description = f"Доступ к CRM «Молния» на {order['paid_months']} месяцев"
    if order["bonus_months"]:
        description += f" + {order['bonus_months']} месяца в подарок"
    qr_fields = {"Name": s["name"], "PersonalAcc": s["account"], "BankName": s["bank"],
                 "BIC": s["bik"], "CorrespAcc": s["corr"], "PayeeINN": s["inn"], "KPP": s["kpp"],
                 "Sum": str(order["amount"]), "Purpose": purpose}
    qr = qrcode.make("ST00012|" + "|".join(f"{k}={v}" for k,v in qr_fields.items()))
    qr_bytes = io.BytesIO()
    qr.save(qr_bytes, format="PNG")
    qr_bytes.seek(0)
    font = os.getenv("MOLNIYA_PAY_PDF_FONT", "/usr/share/fonts/ttf-dejavu/DejaVuSans.ttf")
    pdfmetrics.registerFont(TTFont("Molniya", font))
    normal = ParagraphStyle("normal", fontName="Molniya", fontSize=10, leading=15)
    title = ParagraphStyle("title", parent=normal, fontSize=20, leading=26, textColor=colors.HexColor("#C6543B"))
    def p(value, style=normal):
        return Paragraph(escape(str(value)), style)
    logo = os.getenv("MOLNIYA_PAY_LOGO", "/policy/molniya-mark.png")
    brand = Image(logo,width=44,height=44) if os.path.isfile(logo) else p("МОЛНИЯ ТЕХ", title)
    pages = [brand, Spacer(1,12), p(f"Счёт на оплату № {number} от {date}", title),
             Spacer(1,12), p(f"Оплатить до {due}"), Spacer(1,12),
             p(f"Поставщик: {s['name']} · ИНН {s['inn']} · КПП {s['kpp']}"),
             p(s["address"]), Spacer(1,8),
             p(f"Банк: {s['bank']} · БИК {s['bik']}"),
             p(f"Расчётный счёт: {s['account']}"), p(f"Корреспондентский счёт: {s['corr']}"),
             Spacer(1,12), p("Покупатель: " + payer.get("name", contact["name"]))]
    if payer.get("inn"):
        pages.append(p("ИНН " + payer["inn"] + (" · КПП " + payer["kpp"] if payer.get("kpp") else "")))
    price = f"{order['amount']/100:,.2f}".replace(",", " ").replace(".", ",") + " ₽"
    table = Table([[p("Наименование"), p("Кол-во"), p("Сумма")], [p(description),p("1"),p(price)]],
                  colWidths=[315,55,100])
    table.setStyle(TableStyle([("BACKGROUND",(0,0),(-1,0),colors.HexColor("#f7f4ef")),
                               ("GRID",(0,0),(-1,-1),0.5,colors.HexColor("#d6ccc1")),
                               ("VALIGN",(0,0),(-1,-1),"TOP"),("BOTTOMPADDING",(0,0),(-1,-1),10),
                               ("TOPPADDING",(0,0),(-1,-1),10)]))
    pages.extend([Spacer(1,16),table,Spacer(1,18),p(f"Итого к оплате: {price}", title),p(s["vat"]),
                  Spacer(1,10),p(f"Назначение платежа: {purpose}"),Spacer(1,10),
                  Image(qr_bytes,width=110,height=110),p("QR для перевода по реквизитам"),
                  Spacer(1,12),p("После поступления оплаты менеджер свяжется с вами и подключит вас к «Молнии».")])
    output = io.BytesIO()
    SimpleDocTemplate(output,pagesize=A4,leftMargin=55,rightMargin=55,topMargin=43,bottomMargin=43).build(pages)
    return output.getvalue()
