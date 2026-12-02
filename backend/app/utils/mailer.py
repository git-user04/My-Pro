import logging
import smtplib
from email.message import EmailMessage

from flask import current_app

log = logging.getLogger("textswap.mail")


def send_email(to, subject, body):
    """console: print; memory: store on app.outbox (tests); smtp: send via SMTP."""
    mode = current_app.config["MAIL_MODE"]
    if mode == "memory":
        current_app.extensions.setdefault("outbox", []).append(
            {"to": to, "subject": subject, "body": body}
        )
        return
    if mode == "console":
        print(f"\n--- EMAIL to {to} ---\nSubject: {subject}\n\n{body}\n--- END EMAIL ---\n", flush=True)
        return
    msg = EmailMessage()
    msg["From"], msg["To"], msg["Subject"] = current_app.config["MAIL_FROM"], to, subject
    msg.set_content(body)
    try:
        with smtplib.SMTP(current_app.config["MAIL_HOST"], current_app.config["MAIL_PORT"], timeout=10) as s:
            s.starttls()
            s.login(current_app.config["MAIL_USERNAME"], current_app.config["MAIL_PASSWORD"])
            s.send_message(msg)
    except Exception:  # never let a mail failure break the request
        log.exception("Failed to send email to %s", to)
