import os
import smtplib
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText

from agents.email_crew import generate_cold_email_reply
from config import settings
from services.email_store import Company, EmailStore, store


def generate_reply_for_company(
    company: Company,
    subject: str,
    incoming_body: str,
    tone: str = "professional and warm",
    extra_context: str = "",
) -> str:
    return generate_cold_email_reply(
        company_name=company.name,
        contact_email=company.contact_email,
        industry=company.industry,
        notes=company.notes,
        your_name=company.your_name,
        your_role=company.your_role,
        your_company=company.your_company,
        subject=subject,
        incoming_email=incoming_body,
        tone=tone,
        extra_context=extra_context,
    )


def process_incoming_email(
    company_id: str,
    subject: str,
    incoming_body: str,
    tone: str = "professional and warm",
    extra_context: str = "",
    auto_send: bool = False,
    email_store: EmailStore | None = None,
) -> dict:
    db = email_store or store
    company = db.get_company(company_id)
    if not company:
        raise ValueError(f"Company not found: {company_id}")

    thread = db.add_thread(
        company_id=company_id,
        subject=subject,
        incoming_body=incoming_body,
        status="processing",
    )

    try:
        reply = generate_reply_for_company(
            company=company,
            subject=subject,
            incoming_body=incoming_body,
            tone=tone,
            extra_context=extra_context,
        )
        status = "replied"
        sent = False

        if auto_send:
            sent = send_email(
                to_email=company.contact_email,
                subject=f"Re: {subject}" if not subject.lower().startswith("re:") else subject,
                body=reply,
            )
            status = "sent" if sent else "replied"

        db.update_thread_reply(thread.id, reply, status=status)

        return {
            "thread_id": thread.id,
            "company_id": company_id,
            "reply": reply,
            "status": status,
            "sent": sent,
        }
    except Exception as exc:
        db.update_thread_reply(thread.id, f"Error: {exc}", status="failed")
        raise


def send_email(to_email: str, subject: str, body: str) -> bool:
    if not all([settings.smtp_host, settings.smtp_user, settings.smtp_password, settings.smtp_from]):
        return False

    msg = MIMEMultipart()
    msg["From"] = settings.smtp_from
    msg["To"] = to_email
    msg["Subject"] = subject
    msg.attach(MIMEText(body, "plain"))

    with smtplib.SMTP(settings.smtp_host, settings.smtp_port) as server:
        server.starttls()
        server.login(settings.smtp_user, settings.smtp_password)
        server.send_message(msg)
    return True
