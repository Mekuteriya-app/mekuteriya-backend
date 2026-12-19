import hashlib
import hmac
import secrets
import threading
import uuid
from collections.abc import Callable
from datetime import UTC, datetime, timedelta

import jwt
from pwdlib import PasswordHash

from mekuteriya_backend.config import settings

JWT_ALGORITHM = "HS256"
ACCESS_TOKEN = "access"
RESET_TOKEN = "password_reset"
RESET_TOKEN_LIFETIME = timedelta(minutes=15)

_hasher = PasswordHash.recommended()
DUMMY_HASH = _hasher.hash("not-a-real-password")

# Each hash uses 64 MB of memory on purpose (that makes guessing slow). Many
# sign-ins at the same moment could use up the server's memory, so only a few
# (MAX_HASHES_AT_ONCE in .env) run at once; the others wait their turn.
# A request waits at most this long for its turn; past it the server is
# too busy, and the app is asked to try again in a moment (503) instead of
# every other request (the calendar, churches) waiting behind it.
HASH_WAIT_SECONDS = 3
_hashing = threading.BoundedSemaphore(settings.max_hashes_at_once)


class ServerBusy(Exception):
    """Too many password checks at once: answered 503, try again shortly."""


def _with_hash_slot[T](work: Callable[[], T]) -> T:
    if not _hashing.acquire(timeout=HASH_WAIT_SECONDS):
        raise ServerBusy
    try:
        return work()
    finally:
        _hashing.release()


def hash_password(password: str) -> str:
    return _with_hash_slot(lambda: _hasher.hash(password))


def verify_password(password: str, hashed: str) -> bool:
    return _with_hash_slot(lambda: _hasher.verify(password, hashed))


def verify_and_upgrade_password(password: str, hashed: str) -> tuple[bool, str | None]:
    """Like verify_password, plus a new hash when the stored one was made with
    older, weaker settings (None when it is up to date): save it, and old
    accounts get the current strength at their next sign-in."""
    return _with_hash_slot(lambda: _hasher.verify_and_update(password, hashed))


# ---------- email codes ----------
# A 6-digit code lives 10 minutes and allows 5 tries, so it needs no slow,
# memory-hungry hash like a password: a keyed hash (HMAC) with a server secret
# is just as safe here, and costs nothing. Only someone who has the database
# AND the secret could test codes, and by then the code has expired.
_CODE_KEY = hmac.new(settings.jwt_secret.encode(), b"mekuteriya email code", hashlib.sha256).digest()
_CODE_PREFIX = "hmac-sha256$"


def hash_code(code: str) -> str:
    return _CODE_PREFIX + hmac.new(_CODE_KEY, code.encode(), hashlib.sha256).hexdigest()


def code_matches(code: str, stored: str | None) -> bool:
    """Compared in constant time, so the answer's timing tells nothing."""
    return hmac.compare_digest(hash_code(code), stored or "")


def generate_code() -> str:
    return f"{secrets.randbelow(1_000_000):06d}"


def _create_token(
    user_id: uuid.UUID, token_type: str, lifetime: timedelta | None, **extra: str
) -> str:
    now = datetime.now(UTC)
    payload = {"sub": str(user_id), "type": token_type, "iat": now, **extra}
    if lifetime is not None:
        payload["exp"] = now + lifetime
    return jwt.encode(payload, settings.jwt_secret, algorithm=JWT_ALGORITHM)


def _read_token(token: str, token_type: str) -> dict | None:
    try:
        payload = jwt.decode(token, settings.jwt_secret, algorithms=[JWT_ALGORITHM])
    except jwt.InvalidTokenError:
        return None
    if payload.get("type") != token_type:
        return None
    return payload


def create_access_token(user_id: uuid.UUID, session_id: uuid.UUID) -> str:
    # No end date in the token itself: its session row decides (see
    # get_current_session), so a session used every day never ends, and
    # signing out or a password change ends it at once.
    return _create_token(user_id, ACCESS_TOKEN, None, sid=str(session_id))


def read_access_token(token: str) -> tuple[uuid.UUID, uuid.UUID] | None:
    payload = _read_token(token, ACCESS_TOKEN)
    if payload is None:
        return None
    try:
        return uuid.UUID(payload["sub"]), uuid.UUID(payload["sid"])
    except (KeyError, ValueError):
        return None


_EPOCH = datetime(1970, 1, 1, tzinfo=UTC)


def reset_stamp(verified_at: datetime) -> str:
    """Which verified code a reset token belongs to: the moment it was verified,
    in whole microseconds (the same in every time zone)."""
    return str((verified_at - _EPOCH) // timedelta(microseconds=1))


def create_reset_token(user_id: uuid.UUID, verified_at: datetime) -> str:
    # Tied to this one verified code: after a newer code is verified, an older
    # reset token no longer works.
    return _create_token(user_id, RESET_TOKEN, RESET_TOKEN_LIFETIME, v=reset_stamp(verified_at))


def read_reset_token(token: str) -> tuple[uuid.UUID, str] | None:
    """(user id, reset stamp), or None."""
    payload = _read_token(token, RESET_TOKEN)
    if payload is None:
        return None
    try:
        return uuid.UUID(payload["sub"]), str(payload["v"])
    except (KeyError, ValueError):
        return None
