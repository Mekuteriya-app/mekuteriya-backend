from collections.abc import Generator
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import update
from sqlalchemy.orm import Session

from mekuteriya_backend import auth
from mekuteriya_backend.database import engine, get_db
from mekuteriya_backend.main import app
from mekuteriya_backend.models import RateLimitHit

PASSWORD = "correct-horse-1"


@pytest.fixture
def db() -> Generator[Session]:
    """A database session whose changes are all undone after each test."""
    connection = engine.connect()
    transaction = connection.begin()
    session = Session(
        bind=connection, autoflush=False, join_transaction_mode="create_savepoint"
    )
    yield session
    session.close()
    transaction.rollback()
    connection.close()


class Outbox:
    """Collects the emails the app would send, instead of sending them."""

    def __init__(self) -> None:
        self.emails: list[dict[str, str]] = []

    def last_code(self, to: str) -> str:
        return next(e["code"] for e in reversed(self.emails) if e["to"] == to)

    def kinds(self, to: str) -> list[str]:
        return [e["kind"] for e in self.emails if e["to"] == to]


@pytest.fixture
def outbox(monkeypatch: pytest.MonkeyPatch) -> Outbox:
    box = Outbox()
    monkeypatch.setattr(
        auth,
        "send_sign_up_code",
        lambda to, code: box.emails.append({"to": to, "kind": "sign-up", "code": code}),
    )
    monkeypatch.setattr(
        auth,
        "send_password_reset_code",
        lambda to, code: box.emails.append({"to": to, "kind": "reset", "code": code}),
    )
    monkeypatch.setattr(
        auth,
        "send_account_exists",
        lambda to: box.emails.append({"to": to, "kind": "exists", "code": ""}),
    )
    monkeypatch.setattr(
        auth,
        "send_password_changed",
        lambda to: box.emails.append({"to": to, "kind": "changed", "code": ""}),
    )
    return box


@pytest.fixture
def client(db: Session, outbox: Outbox) -> Generator[TestClient]:
    app.dependency_overrides[get_db] = lambda: db
    yield TestClient(app)
    app.dependency_overrides.clear()


def wait(db: Session, seconds: int) -> None:
    """Pretend time passed, so rate-limit hits look older."""
    db.execute(
        update(RateLimitHit).values(
            created_at=RateLimitHit.created_at - timedelta(seconds=seconds)
        )
    )
    db.commit()


def wrong_code(code: str) -> str:
    """A 6-digit code that is surely not [code]."""
    return "000000" if code != "000000" else "111111"


def bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture
def sign_up(client: TestClient, outbox: Outbox, db: Session):
    """Creates a confirmed account and returns its access token."""

    def _sign_up(email: str = "abebe@example.com", password: str = PASSWORD) -> str:
        assert client.post(
            "/auth/sign-up", json={"email": email, "password": password}
        ).status_code == 204
        response = client.post(
            "/auth/confirm-sign-up",
            json={"email": email, "code": outbox.last_code(email)},
        )
        assert response.status_code == 200
        wait(db, 3600)  # so the next code email is not blocked by the cooldown
        return response.json()["access_token"]

    return _sign_up


@pytest.fixture
def sign_in(client: TestClient):
    def _sign_in(email: str = "abebe@example.com", password: str = PASSWORD) -> str:
        response = client.post(
            "/auth/sign-in", json={"email": email, "password": password}
        )
        assert response.status_code == 200
        return response.json()["access_token"]

    return _sign_in
