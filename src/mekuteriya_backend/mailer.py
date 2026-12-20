"""The account emails: a plain-text part and a simple HTML part.

The server doesn't know the reader's app language, so every email says
it in Amharic first, then in English. The HTML uses only tables and
inline styles, which every mail app (Gmail, Outlook, phone apps) shows
the same, and no pictures, so nothing is blocked or tracked.
"""

import json
import logging
import smtplib
import ssl
import urllib.request
from dataclasses import dataclass
from email.message import EmailMessage
from email.utils import formataddr
from html import escape

from mekuteriya_backend.config import settings

logger = logging.getLogger(__name__)

APP_NAME = "Mekuteriya"
APP_NAME_AM = "መቁጠሪያ"
CODE_MINUTES = 10

BRAND = "#6B38D4"
PAGE = "#F3EEFF"
TEXT = "#1C1530"
MUTED = "#5F5A6E"


@dataclass(frozen=True)
class Part:
    """One language's text of an email."""

    title: str
    lines: list[str]
    note: str


def render(subject: str, am: Part, en: Part, code: str | None = None) -> tuple[str, str]:
    """The plain text and the HTML of an email."""
    text = "\n\n".join(
        block
        for part in (am, en)
        for block in (part.title, *part.lines, code or "", part.note)
        if block
    )
    text += f"\n\n— {APP_NAME_AM} · {APP_NAME}"

    def section(part: Part, first: bool) -> str:
        lines = "".join(
            f'<p style="margin:0 0 12px;font-size:15px;line-height:1.6;color:{TEXT};">'
            f"{escape(line)}</p>"
            for line in part.lines
        )
        code_box = ""
        if code and first:
            code_box = (
                f'<div style="margin:20px 0;padding:18px 0;border-radius:12px;'
                f"background:{PAGE};text-align:center;font-family:'Courier New',monospace;"
                f'font-size:32px;font-weight:700;letter-spacing:8px;color:{BRAND};">'
                f"{escape(code)}</div>"
            )
        divider = (
            "" if first else '<hr style="margin:24px 0;border:0;border-top:1px solid #E6E0F5;">'
        )
        return (
            f"{divider}"
            f'<h1 style="margin:0 0 12px;font-size:20px;line-height:1.4;color:{TEXT};">'
            f"{escape(part.title)}</h1>"
            f"{lines}{code_box}"
            f'<p style="margin:0;font-size:13px;line-height:1.6;color:{MUTED};">'
            f"{escape(part.note)}</p>"
        )

    font = "font-family:'Noto Sans Ethiopic','Segoe UI',Roboto,Helvetica,Arial,sans-serif;"
    html = f"""<!DOCTYPE html>
<html lang="am">
<head><meta charset="utf-8"><meta name="viewport" content="width=device-width">
<title>{escape(subject)}</title></head>
<body style="margin:0;padding:0;background:{PAGE};{font}">
<div style="display:none;max-height:0;overflow:hidden;">{escape(en.lines[0])}</div>
<table role="presentation" width="100%" cellpadding="0" cellspacing="0"
 style="background:{PAGE};padding:32px 16px;">
<tr><td align="center">
<table role="presentation" width="100%" cellpadding="0" cellspacing="0"
 style="max-width:480px;background:#FFFFFF;border-radius:16px;border:1px solid #E6E0F5;">
<tr><td style="padding:24px 28px 0;{font}">
<div style="font-size:18px;font-weight:700;color:{BRAND};">{APP_NAME_AM}
<span style="color:{MUTED};font-weight:400;"> · {APP_NAME}</span></div>
</td></tr>
<tr><td style="padding:20px 28px 28px;{font}">
{section(am, True)}{section(en, False)}
</td></tr>
</table>
<p style="margin:16px 0 0;font-size:12px;line-height:1.6;color:{MUTED};{font}">
ይህ ኢሜይል የተላከው ይህ አድራሻ በ{APP_NAME_AM} መተግበሪያ ስለተጠቀሰ ነው።<br>
You got this email because this address was used in the {APP_NAME} app.</p>
</td></tr>
</table>
</body>
</html>"""
    return text, html


SMTP_TIMEOUT_SECONDS = 20


BREVO_URL = "https://api.brevo.com/v3/smtp/email"


def send_email(
    to: str, subject: str, text: str, html: str | None = None, kind: str = "account"
) -> None:
    """Sends one email, by Brevo when BREVO_API_KEY is set, otherwise by Gmail.
    [kind] (e.g. "sign-up code") is all a failure logs: never the subject (it
    holds the code) or the address."""
    try:
        if settings.brevo_api_key:
            _send_with_brevo(to, subject, text, html)
        else:
            _send_with_smtp(to, subject, text, html)
    except (smtplib.SMTPException, OSError) as error:
        # No traceback: it can hold the address (e.g. SMTPRecipientsRefused).
        # Brevo's status (401: wrong key, 400: sender not verified) helps.
        status = getattr(error, "code", None)
        logger.error(
            "Could not send a %s email: %s%s",
            kind,
            type(error).__name__,
            f" {status}" if isinstance(status, int) else "",
        )


def _send_with_smtp(to: str, subject: str, text: str, html: str | None) -> None:
    message = EmailMessage()
    # The inbox shows "Mekuteriya", not a bare address.
    message["From"] = formataddr((APP_NAME, settings.smtp_username))
    message["To"] = to
    message["Subject"] = subject
    message.set_content(text)
    if html is not None:
        message.add_alternative(html, subtype="html")
    # A verified connection: without this context Python accepts any
    # certificate, and a man in the middle could take the mail password.
    # The timeout keeps a stuck mail server from holding a worker.
    with smtplib.SMTP_SSL(
        settings.smtp_host,
        settings.smtp_port,
        context=ssl.create_default_context(),
        timeout=SMTP_TIMEOUT_SECONDS,
    ) as smtp:
        smtp.login(settings.smtp_username, settings.smtp_password)
        smtp.send_message(message)


def _send_with_brevo(to: str, subject: str, text: str, html: str | None) -> None:
    body = {
        "sender": {"name": APP_NAME, "email": settings.smtp_username},
        "to": [{"email": to}],
        "subject": subject,
        "textContent": text,
    }
    if html is not None:
        body["htmlContent"] = html
    request = urllib.request.Request(
        BREVO_URL,
        data=json.dumps(body).encode(),
        headers={
            "api-key": settings.brevo_api_key or "",
            "content-type": "application/json",
            "accept": "application/json",
        },
        method="POST",
    )
    # An answer other than 2xx raises HTTPError (an OSError): logged above.
    with urllib.request.urlopen(
        request, timeout=SMTP_TIMEOUT_SECONDS, context=ssl.create_default_context()
    ) as answer:
        answer.read()


def _send(
    to: str, kind: str, subject: str, am: Part, en: Part, code: str | None = None
) -> None:
    text, html = render(subject, am, en, code)
    send_email(to, subject, text, html, kind=kind)


def send_sign_up_code(to: str, code: str) -> None:
    # The code leads the subject, so it shows in the phone's notification.
    _send(
        to,
        "sign-up code",
        f"{code} is your {APP_NAME} code",
        Part(
            "መለያዎን ያረጋግጡ",
            [f"መለያዎን ለማረጋገጥ ይህንን ኮድ በ{APP_NAME_AM} መተግበሪያ ውስጥ ያስገቡ።"],
            f"ኮዱ ለ{CODE_MINUTES} ደቂቃ ያገለግላል። መለያ ያልከፈቱት እርስዎ ካልሆኑ ይህን ኢሜይል ይተዉት።",
        ),
        Part(
            "Confirm your account",
            [f"Enter this code in the {APP_NAME} app to confirm your account."],
            f"The code works for {CODE_MINUTES} minutes. If you didn't sign up, "
            "you can ignore this email.",
        ),
        code,
    )


def send_password_reset_code(to: str, code: str) -> None:
    _send(
        to,
        "reset code",
        f"{code} is your {APP_NAME} password reset code",
        Part(
            "የይለፍ ቃልዎን ይቀይሩ",
            [f"አዲስ የይለፍ ቃል ለመምረጥ ይህንን ኮድ በ{APP_NAME_AM} መተግበሪያ ውስጥ ያስገቡ።"],
            f"ኮዱ ለ{CODE_MINUTES} ደቂቃ ያገለግላል። ያልጠየቁት እርስዎ ካልሆኑ ይህን ኢሜይል ይተዉት፤ "
            "የይለፍ ቃልዎ አይቀየርም።",
        ),
        Part(
            "Reset your password",
            [f"Enter this code in the {APP_NAME} app to choose a new password."],
            f"The code works for {CODE_MINUTES} minutes. If you didn't ask for it, "
            "ignore this email. Your password stays the same.",
        ),
        code,
    )


def send_password_changed(to: str) -> None:
    _send(
        to,
        "password changed",
        f"Your {APP_NAME} password was changed",
        Part(
            "የይለፍ ቃልዎ ተቀይሯል",
            [f"የ{APP_NAME_AM} መለያዎ የይለፍ ቃል አሁን ተቀይሯል።"],
            "እርስዎ ከሆኑ ምንም ማድረግ አያስፈልግዎትም። እርስዎ ካልሆኑ በመተግበሪያው "
            "«የይለፍ ቃል ረስተዋል?» በመጠቀም ወዲያውኑ ይቀይሩት።",
        ),
        Part(
            "Your password was changed",
            [f"The password of your {APP_NAME} account was just changed."],
            "If this was you, you don't need to do anything. If it wasn't you, "
            'reset your password right away with "Forgot password?" in the app.',
        ),
    )


def send_account_exists(to: str) -> None:
    _send(
        to,
        "account exists",
        f"You already have a {APP_NAME} account",
        Part(
            "መለያ አስቀድመው አለዎት",
            [
                (
                    "አንድ ሰው፣ ምናልባትም እርስዎ፣ በዚህ ኢሜይል አዲስ መለያ ለመክፈት ሞክሯል። "
                    "መለያ ስላለዎት አዲስ መለያ አልተከፈተም።"
                ),
                (
                    "በይለፍ ቃልዎ ወይም በGoogle ይግቡ። የይለፍ ቃልዎን ከረሱ በመተግበሪያው "
                    "«የይለፍ ቃል ረስተዋል?» ይጠቀሙ።"
                ),
            ],
            "ይህን ያደረጉት እርስዎ ካልሆኑ ይህን ኢሜይል ይተዉት።",
        ),
        Part(
            "You already have an account",
            [
                (
                    f"Someone, maybe you, tried to create a {APP_NAME} account with this "
                    "email. You already have an account, so no new one was made."
                ),
                (
                    "Sign in with your password or with Google. If you forgot your "
                    'password, use "Forgot password?" in the app.'
                ),
            ],
            "If this wasn't you, you can ignore this email.",
        ),
    )
