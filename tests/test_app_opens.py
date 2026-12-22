import uuid
from datetime import timedelta

from conftest import PASSWORD, bearer
from sqlalchemy import func, select, update

from mekuteriya_backend.models import AppInstall

PHONE = str(uuid.uuid4())


def _open(client, install_id=PHONE, headers=None, **more):
    body = {"install_id": install_id, "app_version": "1.0.0", "platform": "android"} | more
    return client.post("/app-opens", json=body, headers=headers or {})


def _count(db):
    return db.scalar(select(func.count()).select_from(AppInstall))


def test_a_phone_counts_once_however_often_it_opens_the_app(client, db):
    assert _open(client).status_code == 204
    first = db.get(AppInstall, uuid.UUID(PHONE))
    first_seen = first.first_seen
    db.execute(update(AppInstall).values(last_seen=AppInstall.last_seen - timedelta(days=1)))
    for _ in range(5):
        assert _open(client, app_version="1.0.1").status_code == 204
    db.expire_all()
    assert _count(db) == 1
    phone = db.get(AppInstall, uuid.UUID(PHONE))
    assert phone.first_seen == first_seen  # still counted from its first day
    assert phone.last_seen > first_seen  # but seen again (active today)
    assert phone.app_version == "1.0.1"
    assert phone.user_id is None  # no account


def test_signed_in_it_is_a_phone_with_an_account_and_stays_one(client, sign_up, db):
    token = sign_up()
    assert _open(client).status_code == 204  # first as a guest
    assert _open(client, headers=bearer(token)).status_code == 204
    me = client.get("/auth/me", headers=bearer(token)).json()
    db.expire_all()
    assert str(db.get(AppInstall, uuid.UUID(PHONE)).user_id) == me["id"]
    assert _open(client).status_code == 204  # signed out later: still the account's phone
    db.expire_all()
    assert str(db.get(AppInstall, uuid.UUID(PHONE)).user_id) == me["id"]
    assert _count(db) == 1


def test_a_deleted_account_leaves_a_phone_without_one(client, sign_up, db):
    token = sign_up()
    assert _open(client, headers=bearer(token)).status_code == 204
    response = client.post(
        "/auth/delete-account", headers=bearer(token), json={"password": PASSWORD}
    )
    assert response.status_code == 204
    db.expire_all()
    assert db.get(AppInstall, uuid.UUID(PHONE)).user_id is None
    assert _count(db) == 1  # the phone still uses the app


def test_an_open_is_checked(client):
    for bad in [
        {"install_id": "not-a-uuid"},
        {"install_id": PHONE, "platform": "Android 14"},
        {"install_id": PHONE, "app_version": "<b>1</b>"},
        {},
    ]:
        assert client.post("/app-opens", json=bad).status_code == 422, bad
    assert client.post("/app-opens", json={"install_id": PHONE}).status_code == 204
    assert _open(client, headers=bearer("not-a-token")).status_code == 401


def test_new_phones_from_one_address_are_limited_but_known_ones_are_not(client, db):
    codes = [_open(client, str(uuid.uuid4())).status_code for _ in range(61)]
    assert codes == [204] * 60 + [429]
    assert _count(db) == 60
    known = db.scalar(select(AppInstall.id))
    assert _open(client, str(known)).status_code == 204  # a known phone still counts as seen


def test_an_iphone_is_counted_too(client, db):
    assert _open(client, platform="iOS").status_code == 204
    assert db.get(AppInstall, uuid.UUID(PHONE)).platform == "ios"
