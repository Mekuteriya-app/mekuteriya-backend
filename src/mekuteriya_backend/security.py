import secrets
import uuid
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


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(password: str, hashed: str) -> bool:
    return _hasher.verify(password, hashed)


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


def create_reset_token(user_id: uuid.UUID) -> str:
    return _create_token(user_id, RESET_TOKEN, RESET_TOKEN_LIFETIME)


def read_reset_token(token: str) -> uuid.UUID | None:
    payload = _read_token(token, RESET_TOKEN)
    if payload is None:
        return None
    try:
        return uuid.UUID(payload["sub"])
    except (KeyError, ValueError):
        return None
