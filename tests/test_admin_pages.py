import re
import uuid
from datetime import UTC, datetime, timedelta

import pytest
from conftest import PASSWORD
from fastapi.testclient import TestClient
from sqlalchemy import func, select, update

from mekuteriya_backend.admin.make_admin import (
    admins,
    create_admin,
    remove_admin,
    set_password,
    unlock,
)
from mekuteriya_backend.admin.security import COOKIE
from mekuteriya_backend.database import get_db
from mekuteriya_backend.main import app
from mekuteriya_backend.models import AdminAction, AdminSession, AppInstall, Feedback, User
from mekuteriya_backend.security import hash_password

SITE = "https://testserver"
FORM = {"Origin": SITE}  # what a browser sends with a form from our own pages
EMAIL = "admin@example.com"


@pytest.fixture
def browser(db, client):
    """A browser on the admin pages, over https (the cookie is https-only)."""
    app.dependency_overrides[get_db] = lambda: db
    with TestClient(app, base_url=SITE, follow_redirects=False) as tab:
        yield tab


@pytest.fixture
def admin_account(sign_up, db):
    sign_up(EMAIL)  # an app account too: its app password is PASSWORD as well
    create_admin(db, EMAIL, PASSWORD)
    return EMAIL


def _sign_in(browser, email=EMAIL, password=PASSWORD):
    return browser.post("/admin/sign-in", data={"email": email, "password": password}, headers=FORM)


def _csrf(page_html):
    return re.search(r'name="csrf" value="([0-9a-f]+)"', page_html).group(1)


# ---------- signing in ----------


def test_the_admin_signs_in_and_sees_the_overview(browser, admin_account, db):
    assert browser.get("/admin").headers["location"] == "/admin/sign-in"
    response = _sign_in(browser)
    assert response.status_code == 303
    assert response.headers["location"] == "/admin"
    cookie = response.headers["set-cookie"]
    for part in (f"{COOKIE}=", "HttpOnly", "Secure", "SameSite=strict", "Path=/", "Max-Age=86400"):
        assert part.lower() in cookie.lower(), part
    page = browser.get("/admin")
    assert page.status_code == 200
    assert "People using the app" in page.text
    assert EMAIL in page.text
    # only the token's hash is kept
    token = browser.cookies[COOKIE]
    assert db.scalar(select(func.count()).where(AdminSession.token_hash == token)) == 0
    assert db.scalar(select(AdminAction.action)) == "sign-in"


def test_a_wrong_password_and_a_user_who_is_not_admin_get_the_same_answer(browser, admin_account, sign_up):
    sign_up("member@example.com")
    wrong = _sign_in(browser, password="wrong-password-1")
    not_admin = _sign_in(browser, email="member@example.com")
    nobody = _sign_in(browser, email="nobody@example.com")
    for response in (wrong, not_admin, nobody):
        assert response.status_code == 401
        assert "Wrong email or password." in response.text
        assert COOKIE not in response.headers.get("set-cookie", "")


def test_wrong_passwords_are_limited(browser, admin_account):
    codes = [_sign_in(browser, password=f"wrong-{i}-pass").status_code for i in range(6)]
    assert codes == [401] * 5 + [429]
    locked = _sign_in(browser)
    assert locked.status_code == 429  # even the right one waits now
    # The sign-in page with a message, not the API's JSON
    assert "Too many wrong tries. Wait 15 minutes" in locked.text and "<form" in locked.text


def test_an_email_that_grows_when_lower_cased_is_a_wrong_sign_in_not_a_crash(browser, admin_account):
    # "İ".lower() is 2 characters: 254 of them pass the form, then make 508.
    response = _sign_in(browser, email="İ" * 254)
    assert response.status_code == 401 and "Wrong email or password." in response.text
    response = _sign_in(browser, email="İ" * 120 + "@example.com")  # an email still, a long key
    assert response.status_code == 401


def test_a_locked_admin_can_be_unlocked_from_the_terminal(browser, db):
    create_admin(db, "boss@example.com", "a-long-church-key")
    for i in range(5):
        _sign_in(browser, "boss@example.com", f"wrong-{i}-pass")
    assert _sign_in(browser, "boss@example.com", "a-long-church-key").status_code == 429
    assert unlock(db, "boss@example.com") == "boss@example.com may sign in again now."
    assert _sign_in(browser, "boss@example.com", "a-long-church-key").status_code == 303


def test_an_admin_with_a_weak_password_from_before_must_set_a_stronger_one(browser, db, sign_up):
    # An admin of before, whose app password (8+) was copied as the admin one.
    sign_up("member@example.com", "short-pass")
    create_admin(db, "member@example.com", "a-long-church-key")
    member = db.scalar(select(User).where(User.email == "member@example.com"))
    member.admin_password_hash = hash_password("short-pass")
    db.flush()
    weak = _sign_in(browser, "member@example.com", "short-pass")
    assert weak.status_code == 403 and "too weak" in weak.text
    assert COOKIE not in weak.headers.get("set-cookie", "")  # not signed in
    # A wrong password still gets the plain answer: nothing told to a guesser.
    assert "too weak" not in _sign_in(browser, "member@example.com", "short-pasz").text
    set_password(db, "member@example.com", "a-long-church-key")
    assert _sign_in(browser, "member@example.com", "a-long-church-key").status_code == 303


def test_password_boxes_get_a_show_button_from_our_own_script(browser):
    page = browser.get("/admin/sign-in").text
    assert '<script src="/admin/static/admin.js" defer></script>' in page
    assert 'type="password"' in page  # hidden until the admin asks to see it
    script = browser.get("/admin/static/admin.js").text
    assert 'input[type="password"]' in script and "Show password" in script
    assert 'addEventListener("submit", () => hide(true))' in script  # hidden again before sending


def test_a_form_from_our_own_pages_is_accepted_as_browsers_send_it(browser, admin_account):
    # Chrome: Sec-Fetch-Site, and Origin (null under some referrer policies)
    for headers in ({"Sec-Fetch-Site": "same-origin", "Origin": "null"}, {"Origin": SITE}):
        browser.cookies.clear()
        assert _sign_in_with(browser, headers).status_code == 303, headers
    assert browser.get("/admin").headers["referrer-policy"] == "same-origin"


def _sign_in_with(browser, headers):
    return browser.post(
        "/admin/sign-in", data={"email": EMAIL, "password": PASSWORD}, headers=headers
    )


def test_a_form_from_another_site_is_refused(browser, admin_account):
    for headers in (
        {},
        {"Origin": "https://evil.example"},
        {"Origin": "null"},
        {"Sec-Fetch-Site": "cross-site", "Origin": "https://evil.example"},
        {"Sec-Fetch-Site": "same-site", "Origin": "https://other.testserver"},
    ):
        response = browser.post(
            "/admin/sign-in", data={"email": EMAIL, "password": PASSWORD}, headers=headers
        )
        assert response.status_code == 403


def test_signing_out_needs_the_form_token_and_ends_the_session(browser, admin_account, db):
    _sign_in(browser)
    csrf = _csrf(browser.get("/admin").text)
    assert browser.post("/admin/sign-out", data={"csrf": "0" * 64}, headers=FORM).status_code == 403
    assert browser.post("/admin/sign-out", data={"csrf": csrf}, headers={}).status_code == 403
    response = browser.post("/admin/sign-out", data={"csrf": csrf}, headers=FORM)
    assert response.headers["location"] == "/admin/sign-in"
    assert db.scalar(select(func.count()).select_from(AdminSession)) == 0
    assert browser.get("/admin").status_code == 303


def test_a_session_ends_after_a_day(browser, admin_account, db):
    _sign_in(browser)
    db.execute(update(AdminSession).values(expires_at=datetime.now(UTC) - timedelta(seconds=1)))
    assert browser.get("/admin").headers["location"] == "/admin/sign-in"


def test_an_admin_taken_off_is_out_at_once(browser, admin_account, db):
    _sign_in(browser)
    assert browser.get("/admin").status_code == 200
    remove_admin(db, EMAIL)
    assert browser.get("/admin").status_code == 303
    assert admins(db) == []
    assert _sign_in(browser).status_code == 401  # the admin password is gone too


def test_the_app_sign_in_token_does_not_open_the_admin_pages(browser, admin_account, sign_in):
    token = sign_in(EMAIL)
    assert browser.get("/admin", headers={"Authorization": f"Bearer {token}"}).status_code == 303


def test_every_admin_answer_has_the_strict_headers(browser, admin_account):
    for response in (browser.get("/admin/sign-in"), browser.get("/admin"), _sign_in(browser),
                     browser.get("/admin/static/admin.css")):
        assert "frame-ancestors 'none'" in response.headers["content-security-policy"]
        assert response.headers["x-frame-options"] == "DENY"
        assert response.headers["cache-control"] == "no-store"
        assert response.headers["x-robots-tag"] == "noindex, nofollow"
    assert "x-robots-tag" not in browser.get("/privacy").headers  # public pages untouched


def test_removing_needs_an_admin(db, sign_up):
    sign_up("member@example.com")
    for email in ("nobody@example.com", "member@example.com"):
        with pytest.raises(SystemExit):
            remove_admin(db, email)


# ---------- the pages ----------


def test_the_overview_counts_phones_with_and_without_an_account(browser, admin_account, db):
    me = db.scalar(select(User).where(User.email == EMAIL))
    long_ago = datetime.now(UTC) - timedelta(days=30)
    db.add_all([
        AppInstall(id=uuid.uuid4(), user_id=me.id),  # new today, with an account
        AppInstall(id=uuid.uuid4()),  # new today
        AppInstall(id=uuid.uuid4(), first_seen=long_ago, last_seen=datetime.now(UTC)),  # back today
        AppInstall(id=uuid.uuid4(), first_seen=long_ago, last_seen=long_ago),  # not today
    ])
    db.add(Feedback(kind="idea", message="hi", language="en"))
    db.flush()
    _sign_in(browser)
    text = re.sub(r"\s+", " ", browser.get("/admin").text)
    assert re.search(r"People using the app</p> <p class=\"number\">4<", text)
    assert "With an account</dt><dd>1<" in text
    assert "Without an account</dt><dd>3<" in text
    assert re.search(r"Active today</p> <p class=\"number\">3<", text)
    assert re.search(r"New today</p> <p class=\"number\">2<", text)
    assert re.search(r"Feedback</p> <p class=\"number\">1<", text)


def test_the_admin_reads_feedback_newest_first_with_who_sent_it(browser, admin_account, db):
    me = db.scalar(select(User).where(User.email == EMAIL))
    now = datetime.now(UTC)
    db.add_all([
        Feedback(kind="problem", message="old one", language="am", created_at=now - timedelta(days=1)),
        Feedback(kind="idea", message="<script>alert(1)</script>", language="en",
                 email="guest@example.com", created_at=now),
        Feedback(kind="other", message="from me", language="en", user_id=me.id,
                 created_at=now - timedelta(hours=1)),
    ])
    db.flush()
    _sign_in(browser)
    page = browser.get("/admin/feedback").text
    assert page.index("&lt;script&gt;") < page.index("from me") < page.index("old one")
    assert "<script>alert(1)</script>" not in page  # shown as text, never run
    assert "Guest, wants an answer at: guest@example.com" in page
    assert f"From an account: {EMAIL}" in page


def test_feedback_comes_in_pages_of_50(browser, admin_account, db):
    now = datetime.now(UTC)
    db.add_all([
        Feedback(kind="idea", message=f"note {i}", language="en", created_at=now - timedelta(minutes=i))
        for i in range(51)
    ])
    db.flush()
    _sign_in(browser)
    first = browser.get("/admin/feedback").text
    assert "note 49" in first and "note 50" not in first and "Older" in first
    second = browser.get("/admin/feedback?page=2").text
    assert "note 50" in second and "Newer" in second and "Older" not in second


def test_the_pages_need_an_admin(browser):
    for path in ("/admin", "/admin/feedback"):
        assert browser.get(path).headers["location"] == "/admin/sign-in"


# ---------- admin accounts from the terminal ----------


def test_an_admin_made_from_the_terminal_signs_in_without_the_app(browser, db):
    create_admin(db, "  Boss@Example.com ", "a-long-church-key")
    assert admins(db) == ["boss@example.com"]
    response = _sign_in(browser, "boss@example.com", "a-long-church-key")
    assert response.status_code == 303
    assert browser.get("/admin").status_code == 200


def test_creating_an_admin_is_checked(db, sign_up):
    sign_up("member@example.com")
    for email, password in [
        ("not-an-email", "a-long-church-key"),
        ("new@example.com", "short-pass"),  # under 12 characters
        ("new@example.com", "aaaaaaaaaaaaaaaa"),  # too few different letters
        ("new@example.com", "Password2026!"),  # a word guessers try first
        ("abebe.k@example.com", "Abebe.K-church-2026"),  # the email in it
    ]:
        with pytest.raises(SystemExit):
            create_admin(db, email, password)
    assert admins(db) == []


def test_a_new_admin_password_signs_the_admin_out(browser, db):
    create_admin(db, "boss@example.com", "a-long-church-key")
    _sign_in(browser, "boss@example.com", "a-long-church-key")
    set_password(db, "boss@example.com", "another-long-pass")
    assert browser.get("/admin").status_code == 303
    assert _sign_in(browser, "boss@example.com", "a-long-church-key").status_code == 401
    assert _sign_in(browser, "boss@example.com", "another-long-pass").status_code == 303
    with pytest.raises(SystemExit):
        set_password(db, "nobody@example.com", "another-long-pass")


# ---------- the admin password is not the app's ----------


def test_the_app_password_and_the_admin_password_are_separate(browser, client, db, sign_up, sign_in):
    sign_up("member@example.com")  # app password: PASSWORD
    create_admin(db, "member@example.com", "a-long-church-key")
    assert _sign_in(browser, "member@example.com", PASSWORD).status_code == 401  # the app's: no
    assert _sign_in(browser, "member@example.com", "a-long-church-key").status_code == 303
    sign_in("member@example.com")  # the app still takes its own password
    assert client.post(
        "/auth/sign-in", json={"email": "member@example.com", "password": "a-long-church-key"}
    ).status_code == 401  # and not the admin's


def test_nothing_in_the_app_touches_the_admin(browser, client, db, admin_account, sign_in, outbox):
    _sign_in(browser)
    token = sign_in(EMAIL)
    headers = {"Authorization": f"Bearer {token}"}
    # A new app password, then signing out everywhere: the admin stays in.
    assert client.post(
        "/auth/change-password",
        headers=headers,
        json={"current_password": PASSWORD, "new_password": "short-pass"},
    ).status_code == 204
    assert client.post("/auth/sign-out-everywhere", headers=headers).status_code == 204
    assert browser.get("/admin").status_code == 200
    # "Forgot password" with the admin's email changes only the app password.
    client.post("/auth/forgot-password", json={"email": EMAIL})
    reset_token = client.post(
        "/auth/verify-reset-code", json={"email": EMAIL, "code": outbox.last_code(EMAIL)}
    ).json()["reset_token"]
    assert client.post(
        "/auth/reset-password", json={"reset_token": reset_token, "password": "taken-over"}
    ).status_code == 204
    assert browser.get("/admin").status_code == 200
    browser.cookies.clear()
    assert _sign_in(browser, EMAIL, "taken-over").status_code == 401  # opens the app only
    assert _sign_in(browser).status_code == 303  # the admin password is unchanged


def test_deleting_the_app_account_of_an_admin_keeps_the_admin(browser, client, db, admin_account, sign_in):
    token = sign_in(EMAIL)
    assert client.post(
        "/auth/delete-account",
        headers={"Authorization": f"Bearer {token}"},
        json={"password": PASSWORD},
    ).status_code == 204
    assert client.get("/auth/me", headers={"Authorization": f"Bearer {token}"}).status_code == 401
    assert client.post(
        "/auth/sign-in", json={"email": EMAIL, "password": PASSWORD}
    ).status_code == 401  # the app account is gone
    assert _sign_in(browser).status_code == 303  # the admin is not
    assert admins(db) == [EMAIL]
