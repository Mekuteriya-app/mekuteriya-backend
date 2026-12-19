from datetime import UTC, datetime, timedelta

from conftest import PASSWORD, bearer, wait, wrong_code
from sqlalchemy import select, update

from mekuteriya_backend.models import PendingSignUp, User

EMAIL = "abebe@example.com"


def start(client, email=EMAIL, password=PASSWORD):
    return client.post("/auth/sign-up", json={"email": email, "password": password})


def confirm(client, code, email=EMAIL, password=PASSWORD):
    return client.post(
        "/auth/confirm-sign-up", json={"email": email, "code": code, "password": password}
    )


def test_sign_up_sends_a_code_and_confirm_signs_in(client, outbox):
    assert start(client).status_code == 204
    assert outbox.kinds(EMAIL) == ["sign-up"]

    response = confirm(client, outbox.last_code(EMAIL))
    assert response.status_code == 200
    body = response.json()
    assert body["user"]["email"] == EMAIL
    assert body["token_type"] == "bearer"
    assert body["user"]["has_password"] is True
    assert client.get("/auth/me", headers=bearer(body["access_token"])).status_code == 200


def test_email_is_saved_in_lowercase(client, outbox):
    start(client, email="Abebe@Example.COM")
    response = confirm(client, outbox.last_code(EMAIL), email="ABEBE@example.com")
    assert response.json()["user"]["email"] == EMAIL


def test_short_password_and_bad_email_are_rejected(client):
    assert start(client, password="short").status_code == 422
    assert start(client, email="not-an-email").status_code == 422


def test_existing_email_looks_the_same_but_gets_a_different_email(
    client, outbox, sign_up, db
):
    sign_up()
    outbox.emails.clear()

    response = start(client, password="another-password")
    assert response.status_code == 204  # same answer as a new email
    assert outbox.kinds(EMAIL) == ["exists"]  # "you already have an account"
    assert db.scalar(select(PendingSignUp).where(PendingSignUp.email == EMAIL)) is None


def test_wrong_code_is_400_and_right_code_still_works(client, outbox):
    start(client)
    code = outbox.last_code(EMAIL)
    wrong = wrong_code(code)
    assert confirm(client, wrong).status_code == 400
    assert confirm(client, code).status_code == 200


def test_confirm_without_sign_up_is_400(client):
    assert confirm(client, "123456").status_code == 400


def test_five_wrong_codes_use_the_code_up(client, outbox):
    start(client)
    code = outbox.last_code(EMAIL)
    wrong = wrong_code(code)
    for _ in range(5):
        assert confirm(client, wrong).status_code == 400
    assert confirm(client, code).status_code == 400


def test_an_expired_code_gets_the_same_answer_as_a_wrong_one(client, outbox, db):
    start(client)
    db.execute(
        update(PendingSignUp).values(
            expires_at=datetime.now(UTC) - timedelta(minutes=1)
        )
    )
    db.commit()
    assert confirm(client, outbox.last_code(EMAIL)).status_code == 400


def test_resend_sends_a_new_code(client, outbox, db):
    start(client)
    wait(db, 61)
    assert client.post("/auth/resend-sign-up-code", json={"email": EMAIL}).status_code == 204
    assert outbox.kinds(EMAIL) == ["sign-up", "sign-up"]
    pending = db.scalar(select(PendingSignUp).where(PendingSignUp.email == EMAIL))
    assert pending is not None and pending.attempts == 0
    assert confirm(client, outbox.last_code(EMAIL)).status_code == 200


def test_resend_for_unknown_email_is_204_and_sends_nothing(client, outbox):
    response = client.post("/auth/resend-sign-up-code", json={"email": "nobody@example.com"})
    assert response.status_code == 204
    assert outbox.emails == []


def test_a_second_sign_up_cannot_choose_the_password(client, outbox, db):
    """Someone who knows the email signs up again with their own password:
    the owner's code must not create the account with that password."""
    start(client)
    wait(db, 61)
    assert start(client, password="attacker-pass-1").status_code == 204
    code = outbox.last_code(EMAIL)  # reaches only the owner's inbox

    # The code alone is not enough: the password chosen with it is needed.
    assert confirm(client, code).status_code == 400
    assert client.post(
        "/auth/sign-in", json={"email": EMAIL, "password": "attacker-pass-1"}
    ).status_code == 401

    # The owner signs up again, and their password wins.
    wait(db, 61)
    start(client)
    assert confirm(client, outbox.last_code(EMAIL)).status_code == 200


def test_wrong_codes_do_not_tell_who_has_an_account(client, outbox, sign_up, db):
    """Six wrong codes answer the same for an email with an account (which
    gets no code) and for a new one (whose code gets used up)."""
    sign_up("owner@example.com")

    def answers(email):
        start(client, email=email)
        return [
            (r.status_code, r.json()["detail"])
            for r in (confirm(client, "000000", email=email) for _ in range(6))
        ]

    assert answers("owner@example.com") == answers("nobody@example.com")


def test_the_same_code_sent_twice_at_once_signs_in_both_times(client, outbox, db):
    # A double tap: the other request made the account a moment before this one.
    start(client)
    pending = db.scalar(select(PendingSignUp).where(PendingSignUp.email == EMAIL))
    db.add(User(email=EMAIL, password_hash=pending.password_hash))
    db.commit()

    response = confirm(client, outbox.last_code(EMAIL))
    assert response.status_code == 200
    assert client.get("/auth/me", headers=bearer(response.json()["access_token"])).status_code == 200


def test_an_account_made_another_way_in_the_meantime_is_not_signed_in(client, outbox, db):
    start(client)
    db.add(User(email=EMAIL, password_hash=None))  # e.g. Google, a moment ago
    db.commit()
    assert confirm(client, outbox.last_code(EMAIL)).status_code == 400
