import pytest
from conftest import bearer
from sqlalchemy import select
from test_saints_api import FEASTS, MICHAEL

from mekuteriya_backend import reminders
from mekuteriya_backend.load_content import load_feasts, load_saints
from mekuteriya_backend.models import Reminder

# Every 12th of the month, at 7:00 on the day
MICHAEL_MONTHLY = {"day": 12}


@pytest.fixture
def token(db, sign_up):
    load_saints(db, [MICHAEL])
    load_feasts(db, FEASTS)
    return bearer(sign_up())


def test_a_new_account_has_no_reminders(client, token):
    assert client.get("/reminders", headers=token).json() == []


def test_reminders_need_an_account(client):
    assert client.get("/reminders").status_code == 401
    assert client.put("/reminders/saint/st-michael", json=MICHAEL_MONTHLY).status_code == 401


def test_add_a_saint_reminder_and_get_it_back(client, token):
    response = client.put("/reminders/saint/st-michael", json=MICHAEL_MONTHLY, headers=token)
    assert response.status_code == 200
    body = response.json()
    assert body["name"] == {"am": "ቅዱስ ሚካኤል", "en": "St. Michael"}
    assert (body["month"], body["year"], body["day"]) == (None, None, 12)  # every month
    assert (body["lead_days"], body["hour"], body["minute"], body["enabled"]) == (0, 7, 0, True)
    assert client.get("/reminders", headers=token).json() == [body]


def test_saving_again_changes_it_instead_of_adding_a_second(client, token):
    client.put("/reminders/saint/st-michael", json=MICHAEL_MONTHLY, headers=token)
    changed = {"day": 12, "month": 3, "lead_days": 1, "hour": 18, "minute": 30, "enabled": False}
    body = client.put("/reminders/saint/st-michael", json=changed, headers=token).json()
    assert (body["month"], body["lead_days"], body["hour"], body["enabled"]) == (3, 1, 18, False)
    assert len(client.get("/reminders", headers=token).json()) == 1


def test_feast_fast_and_custom_reminders(client, token):
    once = {"title": "  ቅዳሴ  ", "year": 2019, "month": 5, "day": 3, "hour": 6}
    custom = client.put("/reminders/custom/a1b2c3", json=once, headers=token)
    assert custom.json()["name"] == {"am": "ቅዳሴ", "en": "ቅዳሴ"}  # spaces trimmed
    fast = client.put("/reminders/fast/tsome-filseta", json={"month": 12, "day": 1}, headers=token)
    assert fast.json()["name"] == {"am": "ጾመ ፍልሰታ", "en": "Fast of the Assumption"}
    feast = client.put("/reminders/feast/meskel", json={"month": 1, "day": 17}, headers=token)
    assert feast.json()["name"]["en"] == "Meskel"
    # newest first, like the app's list
    listed = client.get("/reminders", headers=token).json()
    assert [r["subject_id"] for r in listed] == ["meskel", "tsome-filseta", "a1b2c3"]


@pytest.mark.parametrize(
    ("path", "body", "why"),
    [
        ("saint/st-michael", {"day": 13}, "remembered on day 12"),
        ("saint/nobody", {"day": 12}, "No monthly saint"),
        ("feast/meskel", {"month": 1, "day": 18}, "is on 1/17"),
        ("feast/meskel", {"day": 17}, "give their month"),  # feasts are yearly
        ("feast/fasika", {"month": 8, "day": 27}, "No feast"),  # moves with ፋሲካ
        ("fast/abiy-tsom", {"month": 6, "day": 30}, "same day every year"),  # moves too
        ("fast/tsome-nebiyat", {"month": 3, "day": 16}, "starts on 3/15"),
        ("custom/abc", {"day": 1}, "needs one"),  # no title
        ("saint/st-michael", {"day": 12, "title": "Mine"}, "Only a custom"),
        ("custom/abc", {"title": "x", "year": 2017, "month": 13, "day": 6}, "only 5 days in 2017"),
    ],
)
def test_reminders_on_a_wrong_day_are_refused(client, token, path, body, why):
    response = client.put(f"/reminders/{path}", json=body, headers=token)
    assert response.status_code == 422
    assert why in response.json()["detail"]


@pytest.mark.parametrize(
    ("path", "body"),
    [
        ("party/st-michael", MICHAEL_MONTHLY),  # unknown kind
        ("custom/Not Valid!", {"title": "x", "day": 1}),  # bad id
        ("saint/st-michael", {"day": 12, "lead_days": 2}),  # the app offers 0, 1, 3, 7
        ("saint/st-michael", {"day": 12, "hour": 24}),
        ("custom/abc", {"title": "x", "year": 2018, "day": 1}),  # once, but no month
        ("custom/abc", {"title": "x", "month": 13, "day": 7}),  # ጳጉሜን has 6 days at most
        ("custom/abc", {"title": "", "day": 1}),
    ],
)
def test_bad_values_are_refused(client, token, path, body):
    assert client.put(f"/reminders/{path}", json=body, headers=token).status_code == 422


def test_delete_and_delete_again(client, token):
    client.put("/reminders/saint/st-michael", json=MICHAEL_MONTHLY, headers=token)
    assert client.delete("/reminders/saint/st-michael", headers=token).status_code == 204
    assert client.get("/reminders", headers=token).json() == []
    # sent twice after a lost connection: still fine
    assert client.delete("/reminders/saint/st-michael", headers=token).status_code == 204


def test_users_only_see_and_change_their_own(client, token, sign_up):
    client.put("/reminders/saint/st-michael", json=MICHAEL_MONTHLY, headers=token)
    other = bearer(sign_up("almaz@example.com"))
    assert client.get("/reminders", headers=other).json() == []
    client.delete("/reminders/saint/st-michael", headers=other)  # removes nothing of Abebe's
    assert len(client.get("/reminders", headers=token).json()) == 1


def test_reminders_go_with_the_account(client, token, db):
    client.put("/reminders/saint/st-michael", json=MICHAEL_MONTHLY, headers=token)
    response = client.post(
        "/auth/delete-account", json={"password": "correct-horse-1"}, headers=token
    )
    assert response.status_code == 204
    assert db.scalars(select(Reminder)).all() == []


def test_there_is_a_limit(client, token, monkeypatch):
    monkeypatch.setattr(reminders, "MAX_REMINDERS", 2)
    for subject in ("one", "two"):
        client.put(f"/reminders/custom/{subject}", json={"title": "x", "day": 1}, headers=token)
    response = client.put("/reminders/custom/three", json={"title": "x", "day": 1}, headers=token)
    assert response.status_code == 409
    # changing one you have is still allowed
    response = client.put("/reminders/custom/one", json={"title": "y", "day": 2}, headers=token)
    assert response.status_code == 200
