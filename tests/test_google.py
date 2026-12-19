"""Google sign-in, tested with a fake Google: our own RSA key signs the tokens."""

from datetime import UTC, datetime, timedelta

import jwt
import pytest
from conftest import PASSWORD, bearer
from cryptography.hazmat.primitives.asymmetric import rsa
from jwt.algorithms import RSAAlgorithm
from sqlalchemy import select

from mekuteriya_backend import google_auth
from mekuteriya_backend.config import settings
from mekuteriya_backend.models import PendingSignUp

CLIENT_ID = "test-client.apps.googleusercontent.com"
EMAIL = "abebe@example.com"
GOOGLE_KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)
OTHER_KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)


@pytest.fixture(autouse=True)
def fake_google(monkeypatch):
    monkeypatch.setattr(settings, "google_client_ids", [CLIENT_ID])
    public_jwk = RSAAlgorithm.to_jwk(GOOGLE_KEY.public_key(), as_dict=True)
    google_public_key = jwt.PyJWK(public_jwk, algorithm="RS256")
    monkeypatch.setattr(google_auth, "_signing_key", lambda token: google_public_key)


def google_token(
    sub="google-123",
    email=EMAIL,
    email_verified=True,
    audience=CLIENT_ID,
    issuer="https://accounts.google.com",
    issued=timedelta(0),
    key=GOOGLE_KEY,
) -> str:
    now = datetime.now(UTC) - issued
    claims = {
        "iss": issuer,
        "aud": audience,
        "sub": sub,
        "email": email,
        "email_verified": email_verified,
        "iat": now,
        "exp": datetime.now(UTC) + timedelta(hours=1),
    }
    return jwt.encode(claims, key, algorithm="RS256")


def google_sign_in(client, token):
    return client.post("/auth/google", json={"id_token": token})


def test_first_google_sign_in_creates_an_account(client):
    response = google_sign_in(client, google_token(email="Abebe@Example.com"))
    assert response.status_code == 200
    user = response.json()["user"]
    assert user["email"] == EMAIL
    assert user["has_password"] is False
    me = client.get("/auth/me", headers=bearer(response.json()["access_token"]))
    assert me.status_code == 200


def test_next_google_sign_in_finds_the_same_account(client):
    first = google_sign_in(client, google_token()).json()["user"]["id"]
    second = google_sign_in(client, google_token()).json()["user"]["id"]
    assert first == second


def test_google_links_to_an_existing_password_account(client, sign_up, sign_in):
    token = sign_up()
    password_user = client.get("/auth/me", headers=bearer(token)).json()

    response = google_sign_in(client, google_token())
    assert response.json()["user"]["id"] == password_user["id"]
    assert response.json()["user"]["has_password"] is True
    sign_in()  # the password still works too


def test_email_linked_to_another_google_account_is_409(client):
    google_sign_in(client, google_token(sub="google-123"))
    response = google_sign_in(client, google_token(sub="google-999"))
    assert response.status_code == 409


def test_google_sign_in_removes_a_waiting_sign_up(client, db):
    client.post("/auth/sign-up", json={"email": EMAIL, "password": PASSWORD})
    google_sign_in(client, google_token())
    assert db.scalar(select(PendingSignUp).where(PendingSignUp.email == EMAIL)) is None


@pytest.mark.parametrize(
    "bad_token",
    [
        google_token(key=OTHER_KEY),  # fake signature
        google_token(audience="someone-elses-app"),  # made for another app
        google_token(issuer="https://evil.example.com"),  # not from Google
        google_token(email_verified=False),  # Google has not verified the email
        "not-a-token",
    ],
)
def test_bad_google_tokens_are_401(client, bad_token):
    response = google_sign_in(client, bad_token)
    assert response.status_code == 401
    assert response.json()["detail"] == "Google sign-in failed. Try again."


def test_expired_google_token_is_401(client):
    claims = jwt.decode(google_token(), options={"verify_signature": False})
    claims["exp"] = datetime.now(UTC) - timedelta(minutes=1)
    expired = jwt.encode(claims, GOOGLE_KEY, algorithm="RS256")
    assert google_sign_in(client, expired).status_code == 401


def test_google_sign_in_is_off_when_not_set_up(client, monkeypatch):
    monkeypatch.setattr(settings, "google_client_ids", [])
    assert google_sign_in(client, google_token()).status_code == 503


def test_google_only_account_has_no_password_until_reset(client, outbox):
    token = google_sign_in(client, google_token()).json()["access_token"]

    # no password yet: password sign-in fails, change-password explains why
    assert client.post(
        "/auth/sign-in", json={"email": EMAIL, "password": PASSWORD}
    ).status_code == 401
    response = client.post(
        "/auth/change-password",
        headers=bearer(token),
        json={"current_password": "anything", "new_password": PASSWORD},
    )
    assert response.status_code == 400
    assert "Forgot password" in response.json()["detail"]

    # "Forgot password" creates one
    client.post("/auth/forgot-password", json={"email": EMAIL})
    reset_token = client.post(
        "/auth/verify-reset-code",
        json={"email": EMAIL, "code": outbox.last_code(EMAIL)},
    ).json()["reset_token"]
    client.post(
        "/auth/reset-password", json={"reset_token": reset_token, "password": PASSWORD}
    )
    assert client.post(
        "/auth/sign-in", json={"email": EMAIL, "password": PASSWORD}
    ).status_code == 200


def delete_with_google(client, access_token, id_token):
    return client.post(
        "/auth/delete-account",
        headers=bearer(access_token),
        json={"google_id_token": id_token},
    )


def test_delete_google_account_with_a_fresh_google_confirmation(client):
    token = google_sign_in(client, google_token()).json()["access_token"]
    assert delete_with_google(client, token, google_token()).status_code == 204
    assert client.get("/auth/me", headers=bearer(token)).status_code == 401


def test_delete_needs_a_recent_google_confirmation_from_the_same_person(client):
    token = google_sign_in(client, google_token()).json()["access_token"]
    old = google_token(issued=timedelta(minutes=20))
    other_person = google_token(sub="google-999")
    assert delete_with_google(client, token, old).status_code == 400
    assert delete_with_google(client, token, other_person).status_code == 400
    assert client.get("/auth/me", headers=bearer(token)).status_code == 200


def test_delete_without_any_confirmation_is_400(client):
    token = google_sign_in(client, google_token()).json()["access_token"]
    response = client.post("/auth/delete-account", headers=bearer(token), json={})
    assert response.status_code == 400


def test_a_token_not_signed_like_googles_is_refused_without_asking_google(client, monkeypatch):
    asked = []
    monkeypatch.setattr(google_auth, "_signing_key", lambda token: asked.append(token))
    hs256 = jwt.encode({"sub": "x"}, "a-secret-of-at-least-32-characters!!", algorithm="HS256")
    assert google_sign_in(client, hs256).status_code == 401
    assert asked == []
