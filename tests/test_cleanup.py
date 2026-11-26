from datetime import datetime, timedelta, timezone

from sqlalchemy import select

from conftest import PASSWORD
from mekuteriya_backend.cleanup import delete_expired_rows
from mekuteriya_backend.models import (
    PendingSignUp,
    RateLimitHit,
    User,
    UserSession,
)

NOW = datetime.now(timezone.utc)


def test_cleanup_deletes_only_old_rows(db):
    user = User(email="abebe@example.com", password_hash=PASSWORD)
    db.add(user)
    db.flush()
    db.add_all(
        [
            PendingSignUp(
                email="old@example.com",
                password_hash="x",
                code_hash="x",
                expires_at=NOW - timedelta(days=2),
            ),
            PendingSignUp(
                email="new@example.com",
                password_hash="x",
                code_hash="x",
                expires_at=NOW + timedelta(minutes=5),
            ),
            UserSession(user_id=user.id, expires_at=NOW - timedelta(seconds=1)),
            UserSession(user_id=user.id, expires_at=NOW + timedelta(days=30)),
            RateLimitHit(key="test-old", created_at=NOW - timedelta(days=2)),
            RateLimitHit(key="test-new", created_at=NOW),
        ]
    )
    db.commit()

    delete_expired_rows(db)

    emails = db.scalars(select(PendingSignUp.email)).all()
    assert "old@example.com" not in emails
    assert "new@example.com" in emails
    sessions = db.scalars(select(UserSession).where(UserSession.user_id == user.id)).all()
    assert len(sessions) == 1 and sessions[0].expires_at > NOW
    keys = db.scalars(select(RateLimitHit.key)).all()
    assert "test-old" not in keys and "test-new" in keys
