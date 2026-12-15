from fastapi import Depends, HTTPException, Response, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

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
    if session is None or session.user_id != user_id:
        raise _not_signed_in()
    return session


def get_current_user(
    session: UserSession = Depends(get_current_session),
    db: Session = Depends(get_db),
) -> User:
    return db.get_one(User, session.user_id)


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
