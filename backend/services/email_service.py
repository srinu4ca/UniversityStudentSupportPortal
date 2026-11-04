
import os
import smtplib
import ssl
from email.message import EmailMessage


def send_otp_email(recipient_email, otp_code):
    smtp_host = os.environ["SMTP_HOST"]
    smtp_port = int(os.environ.get("SMTP_PORT", "587"))
    sender_email = os.environ["SMTP_EMAIL"]
    app_password = os.environ["SMTP_APP_PASSWORD"]

    message = EmailMessage()
    message["Subject"] = "University Student Support Portal - Email Verification"
    message["From"] = sender_email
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
