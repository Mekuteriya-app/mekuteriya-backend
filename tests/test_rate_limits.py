from conftest import PASSWORD, bearer, wait, wrong_code
from fastapi.testclient import TestClient

from mekuteriya_backend.main import app

EMAIL = "abebe@example.com"


def test_code_emails_have_a_60_second_cooldown(client, outbox, db):
    client.post("/auth/sign-up", json={"email": EMAIL, "password": PASSWORD})

    response = client.post("/auth/resend-sign-up-code", json={"email": EMAIL})
    assert response.status_code == 429
    assert 1 <= int(response.headers["Retry-After"]) <= 60

    wait(db, 61)
    assert client.post("/auth/resend-sign-up-code", json={"email": EMAIL}).status_code == 204
    assert len(outbox.emails) == 2


def test_at_most_5_code_emails_per_hour(client, outbox, db):
    client.post("/auth/sign-up", json={"email": EMAIL, "password": PASSWORD})
    for _ in range(4):
        wait(db, 61)
        client.post("/auth/resend-sign-up-code", json={"email": EMAIL})
    wait(db, 61)
    assert client.post("/auth/resend-sign-up-code", json={"email": EMAIL}).status_code == 429
    assert len(outbox.emails) == 5


def test_forgot_password_is_limited_even_for_unknown_emails(client, db):
    email = "nobody@example.com"
    assert client.post("/auth/forgot-password", json={"email": email}).status_code == 204
    assert client.post("/auth/forgot-password", json={"email": email}).status_code == 429


def test_sign_in_is_blocked_after_10_wrong_passwords(client, sign_up, db):
    sign_up()
    for _ in range(10):
        response = client.post(
            "/auth/sign-in", json={"email": EMAIL, "password": "wrong-password"}
        )
        assert response.status_code == 401

    blocked = client.post("/auth/sign-in", json={"email": EMAIL, "password": PASSWORD})
    assert blocked.status_code == 429

    wait(db, 15 * 60)
    ok = client.post("/auth/sign-in", json={"email": EMAIL, "password": PASSWORD})
    assert ok.status_code == 200


def test_new_codes_do_not_give_unlimited_guesses(client, outbox, sign_up, db):
    """The attack: forgot-password -> 5 guesses -> forgot-password -> 5 guesses..."""
    sign_up()
    guesses = 0
    for _ in range(3):
        client.post("/auth/forgot-password", json={"email": EMAIL})
        wait(db, 61)
        code = outbox.last_code(EMAIL)
        for _ in range(5):
            response = client.post(
                "/auth/verify-reset-code",
                json={"email": EMAIL, "code": wrong_code(code)},
            )
            if response.status_code == 429:
                break
            guesses += 1
    assert guesses == 10  # stopped at 10 wrong codes per hour


def test_wrong_current_password_is_limited(client, sign_up):
    token = sign_up()
    for _ in range(5):
        response = client.post(
            "/auth/change-password",
            headers=bearer(token),
            json={"current_password": "wrong-password", "new_password": "new-password-2"},
        )
        assert response.status_code == 400
    response = client.post(
        "/auth/delete-account", headers=bearer(token), json={"password": PASSWORD}
    )
    assert response.status_code == 429


def test_wrong_passwords_from_elsewhere_do_not_lock_the_owner_out(client, sign_up):
    """Someone else's 10 wrong passwords block them, not the owner's own
    sign-in from another address."""
    sign_up()
    attacker = TestClient(app, client=("203.0.113.7", 50000))
    for _ in range(10):
        attacker.post("/auth/sign-in", json={"email": EMAIL, "password": "wrong-password"})
    assert attacker.post(
        "/auth/sign-in", json={"email": EMAIL, "password": "wrong-password"}
    ).status_code == 429

    owner = client.post("/auth/sign-in", json={"email": EMAIL, "password": PASSWORD})
    assert owner.status_code == 200


def test_an_ipv6_home_counts_as_one_address():
    from starlette.requests import Request

    from mekuteriya_backend.rate_limit import client_ip

    def ip(host: str) -> str:
        return client_ip(Request({"type": "http", "client": (host, 1)}))

    assert ip("2001:db8:1:2:aaaa::1") == ip("2001:db8:1:2:bbbb::9") == "2001:db8:1:2::/64"
    assert ip("2001:db8:1:3::1") != ip("2001:db8:1:2::1")
    assert ip("::ffff:10.0.0.7") == "10.0.0.7"
    assert ip("10.0.0.7") == "10.0.0.7"


def test_behind_a_proxy_only_the_address_it_added_counts(monkeypatch):
    from starlette.requests import Request

    from mekuteriya_backend.config import settings
    from mekuteriya_backend.rate_limit import client_ip

    def ip(forwarded: str) -> str:
        headers = [(b"x-forwarded-for", forwarded.encode())]
        return client_ip(Request({"type": "http", "client": ("10.9.9.9", 1), "headers": headers}))

    monkeypatch.setattr(settings, "proxy_hops", 1)
    # A caller writing fake addresses first cannot pass as someone new:
    assert ip("1.2.3.4, 203.0.113.7") == ip("5.6.7.8, 203.0.113.7") == "203.0.113.7"
    assert ip("203.0.113.7") == "203.0.113.7"
    assert ip("") == "10.9.9.9"  # no header: the connection's own address

    monkeypatch.setattr(settings, "proxy_hops", 0)  # not behind a proxy: header ignored
    assert ip("1.2.3.4") == "10.9.9.9"
