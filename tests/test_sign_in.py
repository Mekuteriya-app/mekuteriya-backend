from datetime import UTC, datetime, timedelta

import jwt
from conftest import PASSWORD, bearer
from pwdlib.hashers.argon2 import Argon2Hasher
from sqlalchemy import select

from mekuteriya_backend.config import settings
from mekuteriya_backend.models import User, UserSession

EMAIL = "abebe@example.com"


def sign_in_request(client, email=EMAIL, password=PASSWORD):
    return client.post("/auth/sign-in", json={"email": email, "password": password})


def test_sign_in_returns_a_working_token(client, sign_up):
    sign_up()
    response = sign_in_request(client, email="ABEBE@example.com")
    assert response.status_code == 200
    token = response.json()["access_token"]
    me = client.get("/auth/me", headers=bearer(token))
    assert me.status_code == 200
    assert me.json()["email"] == EMAIL


def test_wrong_password_and_unknown_email_get_the_same_401(client, sign_up):
    sign_up()
    wrong_password = sign_in_request(client, password="wrong-password")
    unknown_email = sign_in_request(client, email="nobody@example.com")
    assert wrong_password.status_code == unknown_email.status_code == 401
    assert wrong_password.json() == unknown_email.json()


def test_me_without_or_with_a_bad_token_is_401(client):
    assert client.get("/auth/me").status_code == 401
    assert client.get("/auth/me", headers=bearer("not-a-token")).status_code == 401


def test_sign_out_ends_only_this_device(client, sign_up, sign_in):
    phone_1 = sign_up()
    phone_2 = sign_in()

    assert client.post("/auth/sign-out", headers=bearer(phone_1)).status_code == 204
    assert client.get("/auth/me", headers=bearer(phone_1)).status_code == 401
    assert client.get("/auth/me", headers=bearer(phone_2)).status_code == 200


def test_sign_out_everywhere_ends_all_devices(client, sign_up, sign_in):
    phone_1 = sign_up()
    phone_2 = sign_in()

    response = client.post("/auth/sign-out-everywhere", headers=bearer(phone_1))
    assert response.status_code == 204
    assert client.get("/auth/me", headers=bearer(phone_1)).status_code == 401
    assert client.get("/auth/me", headers=bearer(phone_2)).status_code == 401


def test_a_used_session_moves_its_end_forward(client, sign_up, db):
    """Like modern apps: a phone that keeps using the app stays signed in."""
    token = sign_up()
    session = db.scalars(select(UserSession)).one()
    # Pretend the user signed in 170 days ago: 10 days were left.
    session.expires_at = datetime.now(UTC) + timedelta(days=10)
    db.commit()

    assert client.get("/auth/me", headers=bearer(token)).status_code == 200
    db.refresh(session)
    idle = timedelta(days=settings.session_idle_days)
    assert session.expires_at > datetime.now(UTC) + idle - timedelta(minutes=1)


def test_a_session_unused_too_long_ends(client, sign_up, db):
    token = sign_up()
    session = db.scalars(select(UserSession)).one()
    session.expires_at = datetime.now(UTC) - timedelta(seconds=1)
    db.commit()

    assert client.get("/auth/me", headers=bearer(token)).status_code == 401


def test_the_token_has_no_end_date_of_its_own(client, sign_up):
    """The session row decides when it ends, not a date inside the token."""
    claims = jwt.decode(sign_up(), options={"verify_signature": False})
    assert "exp" not in claims


def test_an_old_weaker_password_hash_is_upgraded_at_sign_in(client, sign_up, sign_in, db):
    sign_up()
    user = db.scalar(select(User).where(User.email == "abebe@example.com"))
    weak = Argon2Hasher(memory_cost=8192, time_cost=1).hash(PASSWORD)
    user.password_hash = weak
    db.commit()

    sign_in()
    db.refresh(user)
    assert user.password_hash != weak
    assert "m=65536" in user.password_hash  # today's strength
    sign_in()  # and the password still works
