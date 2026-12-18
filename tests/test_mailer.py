from email.message import EmailMessage
from typing import ClassVar, Self

import pytest

from mekuteriya_backend import mailer


class FakeSMTP:
    sent: ClassVar[list[EmailMessage]] = []

    def __init__(self, host: str, port: int) -> None:
        pass

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *args: object) -> None:
        pass

    def login(self, username: str, password: str) -> None:
        pass

    def send_message(self, message: EmailMessage) -> None:
        self.sent.append(message)


@pytest.fixture
def smtp(monkeypatch: pytest.MonkeyPatch) -> list[EmailMessage]:
    FakeSMTP.sent = []
    monkeypatch.setattr(mailer.smtplib, "SMTP_SSL", FakeSMTP)
    return FakeSMTP.sent


def test_a_code_email_has_text_and_html_in_both_languages(smtp: list[EmailMessage]) -> None:
    mailer.send_sign_up_code("reader@example.com", "482913")

    [message] = smtp
    assert message["Subject"] == "482913 is your Mekuteriya code"
    assert message["From"].startswith("Mekuteriya <")
    text = message.get_body(("plain",)).get_content()
    html = message.get_body(("html",)).get_content()
    for body in (text, html):
        assert "482913" in body
        assert "መለያዎን ያረጋግጡ" in body
        assert "Confirm your account" in body
        assert f"{mailer.CODE_MINUTES} minutes" in body


def test_every_account_email_sends_both_parts(smtp: list[EmailMessage]) -> None:
    mailer.send_password_reset_code("reader@example.com", "111222")
    mailer.send_password_changed("reader@example.com")
    mailer.send_account_exists("reader@example.com")

    assert len(smtp) == 3
    for message in smtp:
        assert message.get_body(("plain",)) is not None
        assert message.get_body(("html",)) is not None


def test_the_html_escapes_its_text() -> None:
    part = mailer.Part("<b>", ["a & b"], "<script>")
    _, html = mailer.render("subject", part, part, code="<1>")
    assert "<b>" not in html
    assert "<script>" not in html
    assert "&lt;1&gt;" in html
    assert "a &amp; b" in html
