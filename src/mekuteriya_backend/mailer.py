import logging
import smtplib
from email.message import EmailMessage

from mekuteriya_backend.config import settings

logger = logging.getLogger(__name__)


def send_email(to: str, subject: str, body: str) -> None:
    message = EmailMessage()
    message["From"] = settings.smtp_username
    message["To"] = to
    message["Subject"] = subject
    message.set_content(body)

    try:
        with smtplib.SMTP_SSL(settings.smtp_host, settings.smtp_port) as smtp:
            smtp.login(settings.smtp_username, settings.smtp_password)
            smtp.send_message(message)
    except (smtplib.SMTPException, OSError):
        logger.exception("Could not send the email %r", subject)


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


def send_password_changed(to: str) -> None:
    send_email(
        to,
        "Your Mekuteriya password was changed",
        "The password of your Mekuteriya account was just changed.\n\n"
        "If this was you, you don't need to do anything. If it wasn't you, "
        "reset your password right away with \"Forgot password\" in the app.",
    )


def send_account_exists(to: str) -> None:
    send_email(
        to,
        "You already have a Mekuteriya account",
        "Someone, maybe you, tried to create a Mekuteriya account with this "
        "email. You already have an account, so no new one was made.\n\n"
        "To get in, sign in with your password or with Google. If you forgot "
        "your password, use \"Forgot password\" in the app.\n\n"
        "If this wasn't you, you can ignore this email.",
    )
