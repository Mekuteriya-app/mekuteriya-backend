from conftest import bearer, wait, wrong_code

from mekuteriya_backend import auth

EMAIL = "abebe@example.com"
NEW_PASSWORD = "new-password-2"


def forgot(client, email=EMAIL):
    return client.post("/auth/forgot-password", json={"email": email})


def verify(client, code, email=EMAIL):
    return client.post("/auth/verify-reset-code", json={"email": email, "code": code})


def reset(client, reset_token, password=NEW_PASSWORD):
    return client.post(
        "/auth/reset-password", json={"reset_token": reset_token, "password": password}
    )


def test_full_reset_flow(client, outbox, sign_up, sign_in):
    old_token = sign_up()

    assert forgot(client).status_code == 204
    response = verify(client, outbox.last_code(EMAIL))
    assert response.status_code == 200
    reset_token = response.json()["reset_token"]

    assert reset(client, reset_token).status_code == 204
    assert outbox.kinds(EMAIL)[-1] == "changed"

    # every old session is ended, and only the new password works
    assert client.get("/auth/me", headers=bearer(old_token)).status_code == 401
    assert client.post(
        "/auth/sign-in", json={"email": EMAIL, "password": "correct-horse-1"}
    ).status_code == 401
    sign_in(password=NEW_PASSWORD)


def test_unknown_email_gets_204_and_no_email(client, outbox):
    assert forgot(client, email="nobody@example.com").status_code == 204
    assert outbox.emails == []


def test_wrong_code_is_400(client, outbox, sign_up):
    sign_up()
    forgot(client)
    assert verify(client, wrong_code(outbox.last_code(EMAIL))).status_code == 400


def test_new_forgot_password_cancels_the_verified_code(client, outbox, sign_up, db):
    sign_up()
    forgot(client)
    reset_token = verify(client, outbox.last_code(EMAIL)).json()["reset_token"]
    wait(db, 61)
    forgot(client)  # a new code: the old verification no longer counts
    assert reset(client, reset_token).status_code == 400


def test_reset_token_works_only_once(client, outbox, sign_up):
    sign_up()
    forgot(client)
    reset_token = verify(client, outbox.last_code(EMAIL)).json()["reset_token"]
    assert reset(client, reset_token).status_code == 204
    assert reset(client, reset_token).status_code == 400


def test_reset_token_is_not_an_access_token(client, outbox, sign_up):
    access_token = sign_up()
    forgot(client)
    reset_token = verify(client, outbox.last_code(EMAIL)).json()["reset_token"]
    assert client.get("/auth/me", headers=bearer(reset_token)).status_code == 401
    assert reset(client, access_token).status_code == 400


def test_a_reset_code_gives_only_one_reset_token(client, outbox, sign_up):
    sign_up()
    client.post("/auth/forgot-password", json={"email": "abebe@example.com"})
    body = {"email": "abebe@example.com", "code": outbox.last_code("abebe@example.com")}
    assert client.post("/auth/verify-reset-code", json=body).status_code == 200
    assert client.post("/auth/verify-reset-code", json=body).status_code == 400


def test_an_older_reset_token_stops_working_when_a_newer_code_is_verified(
    client, outbox, sign_up, db
):
    sign_up()
    forgot(client)
    older = verify(client, outbox.last_code(EMAIL)).json()["reset_token"]
    wait(db, 61)
    forgot(client)
    newer = verify(client, outbox.last_code(EMAIL)).json()["reset_token"]
    assert reset(client, older).status_code == 400
    assert reset(client, newer).status_code == 204


def test_verify_takes_the_same_work_for_an_unknown_email(client, outbox, sign_up, monkeypatch):
    # Same answer AND same work, so its speed cannot tell who has an account.
    sign_up()
    forgot(client)
    checks = []
    real = auth.code_matches
    monkeypatch.setattr(auth, "code_matches", lambda *a: checks.append(1) or real(*a))
    assert verify(client, "000000").status_code == 400
    assert verify(client, "000000", email="nobody@example.com").status_code == 400
    assert len(checks) == 2
