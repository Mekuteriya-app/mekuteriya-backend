import hashlib
import ipaddress
import math
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from fastapi import HTTPException, Request, status
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from mekuteriya_backend.config import settings
from mekuteriya_backend.models import RateLimitHit

TOO_MANY_ATTEMPTS = "Too many attempts. Please wait and try again."
_KEY_MAX = 300  # rate_limit_hits.key is VARCHAR(300)


def stored_key(key: str) -> str:
    """[key] as kept in the table. A key made from what someone typed can be
    longer than the column (an email of 254 letters that grow when lower-cased,
    "İ" → "i̇"): such a key is kept as its SHA-256, still one key per value."""
    if len(key) <= _KEY_MAX:
        return key
    return "sha256:" + hashlib.sha256(key.encode()).hexdigest()


@dataclass(frozen=True)
class Rule:
    limit: int
    window: timedelta


# Sending codes (sign-up, resend, forgot password)
CODE_COOLDOWN = Rule(1, timedelta(seconds=60))  # per email
CODE_SENDS = Rule(5, timedelta(hours=1))  # per email
CODE_SENDS_PER_IP = Rule(20, timedelta(hours=1))

# Wrong codes (confirm sign-up, verify reset code)
CODE_FAILS = Rule(10, timedelta(hours=1))  # per email from one address
CODE_FAILS_PER_IP = Rule(30, timedelta(hours=1))

# Wrong passwords
SIGN_IN_FAILS = Rule(10, timedelta(minutes=15))  # per email from one address
SIGN_IN_FAILS_PER_EMAIL = Rule(100, timedelta(days=1))  # from all addresses
SIGN_IN_FAILS_PER_IP = Rule(30, timedelta(minutes=15))
PASSWORD_FAILS = Rule(5, timedelta(minutes=15))  # per signed-in user

# Suggesting missing churches (each one is checked by hand)
CHURCH_SUGGESTIONS = Rule(10, timedelta(days=1))  # per signed-in user

# Feedback (read by hand). Guests are counted by address: many phones in
# Ethiopia share one mobile network address, so that limit is wider.
FEEDBACK = Rule(10, timedelta(days=1))  # per signed-in user
FEEDBACK_PER_IP = Rule(30, timedelta(hours=1))  # guests

# New phones counted (app_installs): a phone counts once, so only a new one is
# limited, or one address could make the user count grow without end.
NEW_INSTALLS_PER_IP = Rule(60, timedelta(hours=1))
# Church search reads every church's names: plenty for typing, not for a flood.
SEARCHES_PER_IP = Rule(60, timedelta(minutes=1))

# Admin sign-in (wrong passwords): stricter than the app's.
ADMIN_SIGN_IN_FAILS = Rule(5, timedelta(minutes=15))  # per email from one address
ADMIN_SIGN_IN_FAILS_PER_IP = Rule(10, timedelta(minutes=15))
ADMIN_SIGN_IN_FAILS_PER_EMAIL = Rule(30, timedelta(days=1))  # from all addresses


def _caller_address(request: Request) -> str:
    """The caller's address. Behind proxies (settings.proxy_hops), it is the
    entry our nearest proxy added to the end of X-Forwarded-For: entries
    before it come from the caller, who can write anything there."""
    if settings.proxy_hops:
        forwarded = request.headers.get("x-forwarded-for", "")
        hops = [part.strip() for part in forwarded.split(",") if part.strip()]
        if len(hops) >= settings.proxy_hops:
            return hops[-settings.proxy_hops]
    return request.client.host if request.client else "unknown"


def client_ip(request: Request) -> str:
    """Who is asking, for the per-address limits. An IPv6 address counts as its
    /64 block: one home or phone gets a whole block of addresses, and counting
    each one alone would give an attacker endless fresh "addresses"."""
    host = _caller_address(request)
    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        return host
    if isinstance(address, ipaddress.IPv6Address):
        if address.ipv4_mapped is not None:  # ::ffff:1.2.3.4 is 1.2.3.4
            return str(address.ipv4_mapped)
        return str(ipaddress.ip_network(f"{address}/64", strict=False))
    return str(address)


def check(db: Session, key: str, *rules: Rule) -> None:
    key = stored_key(key)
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
    db.add(RateLimitHit(key=stored_key(key), created_at=datetime.now(UTC)))
    db.commit()


def limit(db: Session, key: str, *rules: Rule) -> None:
    """Counts one more use of [key], or refuses it. A lock on the key (held
    until record commits) makes requests arriving together wait their turn,
    so a burst cannot slip past the limit."""
    db.execute(select(func.pg_advisory_xact_lock(func.hashtext(key))))
    check(db, key, *rules)
    record(db, key)


def reserve(db: Session, *limits: tuple[str, Rule]) -> list[int]:
    """Counts a try (a password or a code to check) as failed before it is
    checked, or refuses it. Requests arriving together wait their turn on each
    key's lock, so a burst cannot slip past the limit while the slow checks
    run. When the try succeeds, call release() with the returned ids: a
    right password or code is not a failure."""
    for key, _ in sorted(limits):  # always the same order: no deadlock
        db.execute(select(func.pg_advisory_xact_lock(func.hashtext(key))))
    for key, rule in limits:
        check(db, key, rule)
    hits = [RateLimitHit(key=stored_key(key), created_at=datetime.now(UTC)) for key, _ in limits]
    db.add_all(hits)
    db.commit()  # also hands the connection back while the slow check runs
    return [hit.id for hit in hits]


def release(db: Session, hit_ids: list[int]) -> None:
    """The try succeeded: it no longer counts as a failure."""
    db.execute(delete(RateLimitHit).where(RateLimitHit.id.in_(hit_ids)))
    db.commit()

