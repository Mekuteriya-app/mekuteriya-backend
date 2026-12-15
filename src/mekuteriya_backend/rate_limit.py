import math
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from fastapi import HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from mekuteriya_backend.models import RateLimitHit

TOO_MANY_ATTEMPTS = "Too many attempts. Please wait and try again."


@dataclass(frozen=True)
class Rule:
    limit: int
    window: timedelta


# Sending codes (sign-up, resend, forgot password)
CODE_COOLDOWN = Rule(1, timedelta(seconds=60))  # per email
CODE_SENDS = Rule(5, timedelta(hours=1))  # per email
CODE_SENDS_PER_IP = Rule(20, timedelta(hours=1))

# Wrong codes (confirm sign-up, verify reset code)
CODE_FAILS = Rule(10, timedelta(hours=1))  # per email
CODE_FAILS_PER_IP = Rule(30, timedelta(hours=1))

# Wrong passwords
SIGN_IN_FAILS = Rule(10, timedelta(minutes=15))  # per email
SIGN_IN_FAILS_PER_IP = Rule(30, timedelta(minutes=15))
PASSWORD_FAILS = Rule(5, timedelta(minutes=15))  # per signed-in user

# Suggesting missing churches (each one is checked by hand)
CHURCH_SUGGESTIONS = Rule(10, timedelta(days=1))  # per signed-in user


def client_ip(request: Request) -> str:
    return request.client.host if request.client else "unknown"


def check(db: Session, key: str, *rules: Rule) -> None:
    now = datetime.now(UTC)
    for rule in rules:
        hits = db.scalars(
            select(RateLimitHit.created_at)
            .where(RateLimitHit.key == key, RateLimitHit.created_at > now - rule.window)
            .order_by(RateLimitHit.created_at)
        ).all()
        if len(hits) >= rule.limit:
            wait = hits[0] + rule.window - now
            raise HTTPException(
                status.HTTP_429_TOO_MANY_REQUESTS,
                TOO_MANY_ATTEMPTS,
                headers={"Retry-After": str(max(1, math.ceil(wait.total_seconds())))},
            )


def record(db: Session, key: str) -> None:
    db.add(RateLimitHit(key=key, created_at=datetime.now(UTC)))
    db.commit()


def limit(db: Session, key: str, *rules: Rule) -> None:
    check(db, key, *rules)
    record(db, key)
