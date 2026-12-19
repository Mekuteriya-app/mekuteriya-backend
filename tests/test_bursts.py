"""Requests sent all at the same moment (an attacker's burst) must not get more
tries than one at a time would. These use real, separate database sessions in
threads, like a busy server, and clean up after themselves."""

import threading
import uuid
from datetime import UTC, datetime, timedelta

import pytest
from fastapi import HTTPException
from sqlalchemy import delete, select

from mekuteriya_backend import auth, rate_limit
from mekuteriya_backend.database import SessionLocal
from mekuteriya_backend.models import PasswordReset, RateLimitHit, User
from mekuteriya_backend.security import hash_code

BURST = 20


def all_at_once(work) -> list:
    """Runs work(i) in BURST threads that all start together."""
    start = threading.Barrier(BURST)
    results: list = [None] * BURST

    def run(i: int) -> None:
        start.wait()
        try:
            results[i] = work(i)
        except HTTPException as error:  # the 429 refusal
            results[i] = error

    threads = [threading.Thread(target=run, args=(i,)) for i in range(BURST)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    return results


@pytest.fixture
def reset_row():
    email = f"burst-{uuid.uuid4().hex[:8]}@example.com"
    with SessionLocal() as db:
        user = User(email=email)
        db.add(user)
        db.flush()
        reset = PasswordReset(
            user_id=user.id,
            code_hash=hash_code("123456"),
            expires_at=datetime.now(UTC) + timedelta(minutes=10),
        )
        db.add(reset)
        db.commit()
        reset_id, user_id = reset.id, user.id
    yield reset_id
    with SessionLocal() as db:
        db.execute(delete(User).where(User.id == user_id))  # the reset goes with it
        db.commit()


def test_a_burst_of_wrong_codes_gets_only_5_tries(reset_row):
    def guess(i: int) -> bool:
        with SessionLocal() as db:
            row = db.get(PasswordReset, reset_row)
            return auth._code_matches(row, f"{i:06d}", db)  # all wrong

    assert not any(all_at_once(guess))
    with SessionLocal() as db:
        row = db.get(PasswordReset, reset_row)
        assert row.attempts == auth.MAX_CODE_ATTEMPTS
        # the tries are used up: even the right code no longer works
        assert auth._code_matches(row, "123456", db) is False


def test_a_burst_of_tries_cannot_slip_past_a_limit():
    key = f"burst-test:{uuid.uuid4().hex}"
    rule = rate_limit.Rule(10, timedelta(minutes=15))

    def attempt(i: int):
        with SessionLocal() as db:
            return rate_limit.reserve(db, (key, rule))

    results = all_at_once(attempt)
    allowed = [r for r in results if isinstance(r, list)]
    assert len(allowed) == rule.limit  # 10 tries, the other 10 refused (429)
    with SessionLocal() as db:
        db.execute(delete(RateLimitHit).where(RateLimitHit.key == key))
        db.commit()


def test_a_right_try_is_not_counted_as_a_failure():
    key = f"burst-test:{uuid.uuid4().hex}"
    with SessionLocal() as db:
        tries = rate_limit.reserve(db, (key, rate_limit.SIGN_IN_FAILS))
        rate_limit.release(db, tries)
        left = db.scalars(select(RateLimitHit).where(RateLimitHit.key == key)).all()
    assert left == []
