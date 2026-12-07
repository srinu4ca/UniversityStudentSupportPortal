
import os
import smtplib
import ssl
from concurrent.futures import ThreadPoolExecutor
from threading import BoundedSemaphore

from flask import current_app
from email.message import EmailMessage


def send_otp_email(recipient_email, otp_code):
    message = EmailMessage()
    message["Subject"] = "University Student Support Portal - Email Verification"
    message["To"] = recipient_email

    message.set_content(
        f"""Hello,

Your University Student Support Portal verification code is:

{otp_code}

This code expires in 5 minutes.

If you did not request this verification code,
please ignore this email.

University Student Support Portal
"""
    )

    _deliver_email(message)


def _deliver_email(message):
    smtp_host = os.environ["SMTP_HOST"]
    smtp_port = int(os.environ.get("SMTP_PORT", "587"))
    sender_email = os.environ["SMTP_EMAIL"]
    app_password = os.environ["SMTP_APP_PASSWORD"]

    message["From"] = sender_email
    context = ssl.create_default_context()

    with smtplib.SMTP(
        smtp_host,
        smtp_port,
        timeout=15
    ) as server:
        server.ehlo()
        server.starttls(context=context)
        server.ehlo()
        server.login(sender_email, app_password)
        server.send_message(message)

_recovery_workers = ThreadPoolExecutor(max_workers=2, thread_name_prefix="password-recovery")
_recovery_slots = BoundedSemaphore(10)


def queue_recovery_email(email, code=None):
    """Queue bounded, best-effort mail without exposing SMTP timing to callers."""
    logger = current_app.logger
    if not _recovery_slots.acquire(blocking=False):
        logger.warning("Password recovery mail queue is full")
        return

    def deliver():
        try:
            message = EmailMessage()
            message["To"] = email
            if code is None:
                message["Subject"] = "University Student Support Portal - Password changed"
                message.set_content(
                    "Your password was changed. Contact university support if you did not make this change."
                )
            else:
                message["Subject"] = "University Student Support Portal - Password reset"
                message.set_content(
                    f"Your password reset code is {code}. It expires in 5 minutes. "
                    "If you did not request it, you can ignore this email."
                )
            _deliver_email(message)
        except Exception:
            logger.error("Password recovery email delivery failed")
        finally:
            _recovery_slots.release()

    try:
        _recovery_workers.submit(deliver)
    except RuntimeError:
        _recovery_slots.release()
        logger.error("Password recovery mail worker is unavailable")
