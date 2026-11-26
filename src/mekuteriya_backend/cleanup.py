import logging
from datetime import datetime, timedelta, timezone

from sqlalchemy import delete
from sqlalchemy.orm import Session

from mekuteriya_backend.database import SessionLocal
from mekuteriya_backend.models import (
    PasswordReset,
    PendingSignUp,
    RateLimitHit,
    UserSession,
)

CLEANUP_EVERY = timedelta(hours=1)
KEEP_EXPIRED_FOR = timedelta(days=1)

logger = logging.getLogger(__name__)


def delete_expired_rows(db: Session) -> None:
    now = datetime.now(timezone.utc)
    old = now - KEEP_EXPIRED_FOR
    db.execute(delete(PendingSignUp).where(PendingSignUp.expires_at < old))
    db.execute(delete(PasswordReset).where(PasswordReset.expires_at < old))
    db.execute(delete(UserSession).where(UserSession.expires_at < now))
    db.execute(delete(RateLimitHit).where(RateLimitHit.created_at < old))
    db.commit()


def run_cleanup() -> None:
    try:
        with SessionLocal() as db:
            delete_expired_rows(db)
    except Exception:
        logger.exception("Cleanup of expired rows failed")
