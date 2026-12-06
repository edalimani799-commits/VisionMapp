"""
Sends PDF reports by email (Gmail).

Settings in .streamlit/secrets.toml (never in the code, never on GitHub):
    SMTP_EMAIL = "visionmapp.demo@gmail.com"
    SMTP_APP_PASSWORD = "abcd efgh ijkl mnop"   # a Gmail *app password*, not the normal password
"""
import re
import smtplib
import ssl
from email.message import EmailMessage

import streamlit as st

SMTP_HOST, SMTP_PORT = "smtp.gmail.com", 465
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[A-Za-z]{2,}$")


class MailUnavailable(Exception):
    """The email could not be sent (not set up, wrong password, no internet ...)."""


def _secret(name):
    try:
        return st.secrets.get(name, "")
    except Exception:
        return ""


def mail_ready():
    return bool(_secret("SMTP_EMAIL") and _secret("SMTP_APP_PASSWORD"))


def valid_email(address):
    return bool(EMAIL_RE.match(str(address or "").strip()))


def send_report(to_address, teacher_name, pdf_bytes, filename):
    """Sends one teacher their own PDF report."""
    sender, password = _secret("SMTP_EMAIL"), _secret("SMTP_APP_PASSWORD")
    if not (sender and password):
        raise MailUnavailable("Email is not set up yet (SMTP_EMAIL / SMTP_APP_PASSWORD in secrets.toml).")
    if not valid_email(to_address):
        raise MailUnavailable("This teacher has no valid email address. Add it in the Teachers tab.")
    if to_address.strip().lower().endswith("@example.com"):
        raise MailUnavailable("This is a demo address (@example.com). Use a real email address to send.")

    msg = EmailMessage()
    msg["Subject"] = "Your VisionMap AI lesson feedback report"
    msg["From"] = f"VisionMap AI <{sender}>"
    msg["To"] = to_address.strip()
    msg.set_content(
        f"Dear {teacher_name},\n\n"
        "Attached is your VisionMap AI report with the anonymous feedback from your students.\n"
        "All numbers are calculated from real survey answers. No student names are included.\n\n"
        "The report is meant to help you plan your next lessons. It is not an evaluation of you.\n\n"
        "Best wishes,\nThe school administration (VisionMap AI)")
    msg.add_attachment(pdf_bytes, maintype="application", subtype="pdf", filename=filename)
    try:
        with smtplib.SMTP_SSL(SMTP_HOST, SMTP_PORT, context=ssl.create_default_context(), timeout=30) as server:
            server.login(sender, password.replace(" ", ""))
            server.send_message(msg)
    except smtplib.SMTPAuthenticationError:
        raise MailUnavailable("Gmail did not accept the login. Check SMTP_EMAIL and the app password.")
    except (smtplib.SMTPException, OSError):
        raise MailUnavailable("The email could not be sent. Check the internet connection and try again.")
