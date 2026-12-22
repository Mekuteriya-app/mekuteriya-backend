"""Signing in to the admin pages, and the checks every admin request passes.

- The session is a random token in a cookie that scripts can't read
  (HttpOnly), sent only over https (Secure) and only from our own pages
  (SameSite=Strict). The database keeps only its SHA-256.
- A session ends a day after signing in. Each request checks again that the
  account is still an admin.
- Every form carries a token made from the session (CSRF token), and a POST
  must come from our own site (its Origin): another site can't make the
  admin's browser send a form.
"""

import hashlib
import hmac
import secrets
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from urllib.parse import urlsplit

from fastapi import Depends, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from mekuteriya_backend.config import settings
from mekuteriya_backend.database import get_db
from mekuteriya_backend.models import AdminAction, AdminSession, User

COOKIE = "__Host-mekuteriya-admin"  # __Host-: only over https, only this site
SESSION_LENGTH = timedelta(days=1)
_CSRF_KEY = hmac.new(settings.jwt_secret.encode(), b"mekuteriya admin csrf", hashlib.sha256).digest()


@dataclass(frozen=True)
class Admin:
    user: User
    session: AdminSession
    csrf_token: str  # put in every form


def new_token() -> str:
    return secrets.token_urlsafe(32)


def token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def csrf_token_for(session: AdminSession) -> str:
    return hmac.new(_CSRF_KEY, session.token_hash.encode(), hashlib.sha256).hexdigest()


def start_session(db: Session, user: User) -> str:
    """A new admin session for [user]; returns the token for the cookie."""
    token = new_token()
    db.add(
        AdminSession(
            user_id=user.id,
            token_hash=token_hash(token),
            expires_at=datetime.now(UTC) + SESSION_LENGTH,
        )
    )
    return token


def log(db: Session, user: User | None, action: str, detail: str | None = None) -> None:
    db.add(AdminAction(user_id=user.id if user else None, action=action, detail=detail))


def _go_to_sign_in() -> HTTPException:
    return HTTPException(status.HTTP_303_SEE_OTHER, headers={"Location": "/admin/sign-in"})


def current_admin(request: Request, db: Session = Depends(get_db)) -> Admin:
    """The signed-in admin, or off to the sign-in page."""
    token = request.cookies.get(COOKIE)
    if not token:
        raise _go_to_sign_in()
    row = db.execute(
        select(AdminSession, User)
        .join(User, User.id == AdminSession.user_id)
        .where(AdminSession.token_hash == token_hash(token))
    ).first()
    if row is None:
        raise _go_to_sign_in()
    session, user = row
    if session.expires_at <= datetime.now(UTC) or not user.is_admin:
        db.delete(session)
        db.commit()
        raise _go_to_sign_in()
    return Admin(user=user, session=session, csrf_token=csrf_token_for(session))


def check_origin(request: Request) -> None:
    """A form sent to us must come from our own pages. Browsers say where a
    request comes from, and no website can change it: Sec-Fetch-Site
    ("same-origin" from our own pages) and Origin (the page's site). Either
    one naming our own site is enough; anything else, or neither, is refused."""
    if request.headers.get("sec-fetch-site") == "same-origin":
        return
    origin = request.headers.get("origin")
    if not origin or urlsplit(origin).netloc != request.headers.get("host"):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "This form must be sent from the admin pages.")


def check_csrf(admin: Admin, sent: str) -> None:
    if not hmac.compare_digest(admin.csrf_token, sent):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "This form is out of date. Open the page again.")


# Every admin answer: not shown inside other sites, no scripts or files from
# elsewhere, never kept by caches, never listed by search engines.
SECURITY_HEADERS = {
    "Content-Security-Policy": (
        "default-src 'none'; style-src 'self'; img-src 'self'; form-action 'self'; "
        "frame-ancestors 'none'; base-uri 'none'"
    ),
    "X-Frame-Options": "DENY",
    "X-Content-Type-Options": "nosniff",
    # Our own pages are told where a form comes from (the Origin checked
    # above; "no-referrer" would make the browser send Origin: null), other
    # sites nothing.
    "Referrer-Policy": "same-origin",
    "Cache-Control": "no-store",
    "X-Robots-Tag": "noindex, nofollow",
}
