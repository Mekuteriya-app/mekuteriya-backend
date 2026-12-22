"""Signing in to the admin pages, and the checks every admin request passes.

- The session is a random token in a cookie that scripts can't read
  (HttpOnly), sent only over https (Secure) and only from our own pages
  (SameSite=Strict). The database keeps only its SHA-256.
- A session ends a day after signing in. Each request checks again that the
  account is still an admin.
- Every form carries a token made from the session (CSRF token), and a POST
  must come from our own site (its Origin): another site can't make the
  admin's browser send a form.
- A change (approving, editing...) asks for the password again once it was
  last typed more than CONFIRM_FOR ago: an open laptop can look, not change.
"""

import hashlib
import hmac
import math
import secrets
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from urllib.parse import urlsplit

from fastapi import Depends, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from mekuteriya_backend import rate_limit
from mekuteriya_backend.config import settings
from mekuteriya_backend.database import get_db
from mekuteriya_backend.models import AdminAction, AdminSession, User
from mekuteriya_backend.security import DUMMY_HASH, verify_password

COOKIE = "__Host-mekuteriya-admin"  # __Host-: only over https, only this site
SESSION_LENGTH = timedelta(days=1)
CONFIRM_FOR = timedelta(minutes=15)
# Longer than the app's 8: this password opens every user's data.
ADMIN_PASSWORD_MIN = 12
# Parts of the first passwords every guessing list tries.
_GUESSED_FIRST = ("password", "passw0rd", "admin", "mekuteriya", "qwerty", "123456", "abcdef")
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
            confirmed_at=datetime.now(UTC),  # the password was just typed
        )
    )
    return token


def admin_password_problem(password: str, email: str) -> str | None:
    """Why [password] is too weak for an admin (None when it is fine)."""
    lowered = password.lower()
    name = email.split("@")[0].lower()
    if len(password) < ADMIN_PASSWORD_MIN:
        return f"The password needs at least {ADMIN_PASSWORD_MIN} characters."
    if len(password) > 200:
        return "The password is too long (200 characters at most)."
    if len(set(lowered)) < 6:
        return "The password repeats too few letters: use more different ones."
    if any(part in lowered for part in _GUESSED_FIRST) or (len(name) >= 4 and name in lowered):
        return "The password has a common word or the email in it: guessers try those first."
    return None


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


def needs_password(admin: Admin) -> bool:
    """Whether a change must ask for the password (typed over CONFIRM_FOR ago)."""
    confirmed = admin.session.confirmed_at
    return confirmed is None or confirmed <= datetime.now(UTC) - CONFIRM_FOR


def confirm_change(db: Session, admin: Admin, password: str | None) -> str | None:
    """None when the change may go ahead: the password was typed lately, or is
    typed now and right (then it counts for CONFIRM_FOR more). Otherwise what
    to tell the admin. Wrong passwords are limited like signing in."""
    if not needs_password(admin):
        return None
    if not password:
        return "Type your password to save this change."
    try:
        tries = rate_limit.reserve(
            db, (f"admin-confirm-fail:{admin.user.id}", rate_limit.ADMIN_SIGN_IN_FAILS)
        )
    except HTTPException as refused:  # shown on the page, like a wrong password
        minutes = math.ceil(int(refused.headers["Retry-After"]) / 60)
        return f"Too many wrong passwords. Wait {minutes} minute{'s' if minutes != 1 else ''}. Nothing was changed."
    if not verify_password(password[:200], admin.user.admin_password_hash or DUMMY_HASH):
        return "Wrong password. Nothing was changed."
    rate_limit.release(db, tries)
    admin.session.confirmed_at = datetime.now(UTC)
    return None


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
        "default-src 'none'; script-src 'self'; connect-src 'self'; style-src 'self'; "
        "img-src 'self'; "
        "form-action 'self'; "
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
    # "Use where I am now" on the church form; nothing else may ask
    "Permissions-Policy": "geolocation=(self), camera=(), microphone=()",
}
