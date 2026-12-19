from dataclasses import dataclass
from datetime import UTC, datetime

import jwt

from mekuteriya_backend.config import settings

# Google publishes the public keys that check its ID tokens' signatures here.
GOOGLE_CERTS_URL = "https://www.googleapis.com/oauth2/v3/certs"
GOOGLE_ISSUERS = ["accounts.google.com", "https://accounts.google.com"]

# Downloads Google's keys and keeps them in memory (refreshed every 5 minutes).
_google_keys = jwt.PyJWKClient(GOOGLE_CERTS_URL, cache_keys=True, timeout=10)


class GoogleTokenError(Exception):
    """The Google ID token is missing, fake, expired or not for our app."""


@dataclass(frozen=True)
class GoogleIdentity:
    sub: str  # Google's permanent id for this person
    email: str
    issued_at: datetime


def _signing_key(token: str) -> jwt.PyJWK:
    return _google_keys.get_signing_key_from_jwt(token)


def verify_google_id_token(token: str) -> GoogleIdentity:
    if not settings.google_client_ids:
        raise GoogleTokenError("Google sign-in is not set up")
    try:
        # Only Google's kind of token (RS256) is worth looking up Google's keys
        # for: junk tokens must not make the server call Google each time.
        if jwt.get_unverified_header(token).get("alg") != "RS256":
            raise GoogleTokenError("Not a Google ID token")
        claims = jwt.decode(
            token,
            _signing_key(token),
            algorithms=["RS256"],
            audience=settings.google_client_ids,
            issuer=GOOGLE_ISSUERS,
            options={"require": ["sub", "email", "iat", "exp"]},
        )
    except jwt.PyJWTError as error:
        raise GoogleTokenError(str(error)) from error

    if claims.get("email_verified") is not True:
        raise GoogleTokenError("Google has not verified this email")
    return GoogleIdentity(
        sub=claims["sub"],
        email=claims["email"].lower(),
        issued_at=datetime.fromtimestamp(claims["iat"], UTC),
    )
