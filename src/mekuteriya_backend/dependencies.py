from datetime import UTC, datetime, timedelta

from fastapi import Depends, HTTPException, Response, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from mekuteriya_backend.config import settings
from mekuteriya_backend.database import get_db
from mekuteriya_backend.models import User, UserSession
from mekuteriya_backend.security import read_access_token

bearer_scheme = HTTPBearer(auto_error=False)


def _not_signed_in() -> HTTPException:
    return HTTPException(
        status.HTTP_401_UNAUTHORIZED,
        "You are not signed in.",
        headers={"WWW-Authenticate": "Bearer"},
    )


def get_current_session(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    db: Session = Depends(get_db),
) -> UserSession:
    claims = read_access_token(credentials.credentials) if credentials else None
    if claims is None:
        raise _not_signed_in()
    user_id, session_id = claims

    session = db.get(UserSession, session_id)
    now = datetime.now(UTC)
    if session is None or session.user_id != user_id or session.expires_at <= now:
        raise _not_signed_in()

    # Used now: it ends [session_idle_days] from today. Saved at most once a
    # day, so most requests don't write to the database.
    idle = timedelta(days=settings.session_idle_days)
    if session.expires_at < now + idle - timedelta(days=1):
        session.expires_at = now + idle
        db.commit()
    return session


def get_current_user(
    session: UserSession = Depends(get_current_session),
    db: Session = Depends(get_db),
) -> User:
    return db.get_one(User, session.user_id)


def get_optional_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    db: Session = Depends(get_db),
) -> User | None:
    """The signed-in user, or None for a guest (no token). A token that is sent
    but not valid (expired, signed out) is refused as everywhere else, so the
    app signs in again instead of sending as a guest without knowing it."""
    if credentials is None:
        return None
    return get_current_user(get_current_session(credentials, db), db)


def cache_for_one_hour(response: Response) -> None:
    """Content that rarely changes (saints, Synaxarium, churches): phones may reuse
    an answer for 1 hour."""
    response.headers["Cache-Control"] = "public, max-age=3600"


def cache_privately_for_one_hour(response: Response) -> None:
    """Like cache_for_one_hour, but only on the phone: the URL holds the user's
    position, which shared caches (proxies, CDNs) must not keep or log."""
    response.headers["Cache-Control"] = "private, max-age=3600"


def never_cache(response: Response) -> None:
    """One user's own data (e.g. their reminders): never kept by any cache, so
    an old copy is never shown after a change."""
    response.headers["Cache-Control"] = "private, no-store"
