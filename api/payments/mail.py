"""Common transactional SMTP transport for the website."""
import smtplib
import ssl
from email.message import EmailMessage
from . import config

def settings():
    user=config.env("SMTP_USER") or config.env("EMAIL_INFO") or config.env("EMAIL_USER") or config.env("EMAIL")
    password=config.env("SMTP_PASSWORD") or config.env("EMAIL_INFO_PASSWORD") or config.env("EMAIL_PASSWORD") or config.env("EMAIL_APP_PASSWORD")
    domain=user.rsplit("@",1)[-1].lower()
    host=config.env("SMTP_HOST") or {"molniya-tech.ru":"smtp.yandex.ru", "gmail.com":"smtp.gmail.com","yandex.ru":"smtp.yandex.ru",
                                   "ya.ru":"smtp.yandex.ru","mail.ru":"smtp.mail.ru",
                                   "bk.ru":"smtp.mail.ru","inbox.ru":"smtp.mail.ru"}.get(domain,"")
    sender=config.env("MAIL_FROM") or user
    return host,user,password,sender

def configured():
    return all(settings())

def send(to,subject,text,attachment=None):
    host,user,password,sender=settings()
    if not all((host,user,password,sender)):
        raise RuntimeError("SMTP is not configured")
    msg=EmailMessage()
    msg["From"]=sender
    msg["To"]=to
    msg["Subject"]=subject
    msg.set_content(text)
    if attachment:
        filename,pdf=attachment
        msg.add_attachment(pdf,maintype="application",subtype="pdf",filename=filename)
    port=int(config.env("SMTP_PORT","465") or "465")
    context=ssl.create_default_context()
    smtp=(smtplib.SMTP_SSL(host,port,context=context,timeout=15)
          if port==465 else smtplib.SMTP(host,port,timeout=15))
    with smtp:
        if port!=465:
            smtp.starttls(context=context)
        smtp.login(user,password)
        smtp.send_message(msg)

def lead_confirmation(lead):
    send(lead["email"],"Заявка на подключение к Молнии получена",
         f"Здравствуйте, {lead['name']}!\n\nСпасибо за интерес к CRM «Молния». Мы получили вашу заявку на подключение. Менеджер свяжется с вами, ответит на вопросы и поможет начать работу.\n\nЕсли есть вопросы, напишите нам: info@molniya-tech.ru.\n\nКоманда Молнии")
