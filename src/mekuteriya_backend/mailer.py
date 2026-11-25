import smtplib
from email.message import EmailMessage

from mekuteriya_backend.config import settings


def send_email(to: str, subject: str, body: str) -> None:
    message = EmailMessage()
    message["From"] = settings.smtp_username
    message["To"] = to
    message["Subject"] = subject
    message.set_content(body)

    with smtplib.SMTP_SSL(settings.smtp_host, settings.smtp_port) as smtp:
        smtp.login(settings.smtp_username, settings.smtp_password)
        smtp.send_message(message)


def send_sign_up_code(to: str, code: str) -> None:
    send_email(
        to,
        "Your Mekuteriya code",
        f"Your Mekuteriya sign-up code is {code}.\n\n"
        "It expires in 10 minutes. If you didn't sign up, ignore this email.",
    )


def send_password_reset_code(to: str, code: str) -> None:
    send_email(
        to,
        "Reset your Mekuteriya password",
        f"Your Mekuteriya password reset code is {code}.\n\n"
        "It expires in 10 minutes. If you didn't ask to reset your password, "
        "ignore this email. Your password stays the same.",
    )