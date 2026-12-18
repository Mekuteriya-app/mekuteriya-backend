"""Shared test setup.

Tests never touch the development database: they use their own database, by
default the development one's name + "_test" (e.g. mekuteriya_test), or
TEST_DATABASE_URL if that environment variable is set. Create it once:

    sudo -u postgres createdb -O mekuteriya mekuteriya_test

Its tables are made (alembic upgrade head) at the start of every test run.
"""

import os

from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy.engine import make_url


class _DevDatabase(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")
    database_url: str


def _test_database_url() -> str:
    dev = make_url(_DevDatabase().database_url)
    url = os.environ.get("TEST_DATABASE_URL") or dev.set(database=f"{dev.database}_test")
    url = make_url(url)
    if url.database == dev.database:
        raise RuntimeError("The test database must not be the development database.")
    return url.render_as_string(hide_password=False)


# Before anything imports mekuteriya_backend.config: an environment variable
# wins over .env, so the app's engine and SessionLocal use the test database.
os.environ["DATABASE_URL"] = _test_database_url()

from collections.abc import Generator
from datetime import timedelta

import pytest
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import update
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from alembic import command
from mekuteriya_backend import auth
from mekuteriya_backend.database import engine, get_db
from mekuteriya_backend.main import app
from mekuteriya_backend.models import RateLimitHit

PASSWORD = "correct-horse-1"


@pytest.fixture(scope="session", autouse=True)
def test_database() -> None:
    """Brings the test database's tables up to date once per test run."""
    try:
        engine.connect().close()
    except OperationalError:
        pytest.exit(
            f"No test database {engine.url.database!r}. Create it once with:\n"
            f"    sudo -u postgres createdb -O {engine.url.username} {engine.url.database}",
            returncode=1,
        )
    command.upgrade(Config("alembic.ini"), "head")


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
            json={"email": email, "code": outbox.last_code(email), "password": password},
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
