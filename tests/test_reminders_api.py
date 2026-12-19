import pytest
from conftest import bearer
from sqlalchemy import event, select
from test_saints_api import FEASTS, MICHAEL

from mekuteriya_backend import reminders
from mekuteriya_backend.load_content import load_feasts, load_saints
from mekuteriya_backend.models import Reminder

MONTHLY = {"repeat": "monthly"}
# 15 December 2026 = ታኅሣሥ 6, 2019
TODAY = {"today": "2026-12-15"}


@pytest.fixture
def token(db, sign_up):
    load_saints(db, [MICHAEL])
    load_feasts(db, FEASTS)
    return bearer(sign_up())


def put(client, token, path, body):
    return client.put(f"/reminders/{path}", json=body, params=TODAY, headers=token)


def gregorian(reminder):
    return [d["gregorian"] for d in reminder["next_dates"]]


def test_a_new_account_has_no_reminders(client, token):
    assert client.get("/reminders", headers=token).json() == []


def test_reminders_need_an_account(client):
    assert client.get("/reminders").status_code == 401
    assert client.put("/reminders/saint/st-michael", json=MONTHLY).status_code == 401


def test_a_monthly_saint_reminder_and_its_next_days(client, token):
    response = put(client, token, "saint/st-michael", MONTHLY)
    assert response.status_code == 200
    body = response.json()
    assert body["name"] == {"am": "ቅዱስ ሚካኤል", "en": "St. Michael"}
    assert (body["lead_days"], body["hour"], body["minute"], body["enabled"]) == (0, 7, 0, True)
    # the 12th of ታኅሣሥ, ጥር and የካቲት
    assert [(d["month"], d["day"]) for d in body["next_dates"]] == [(4, 12), (5, 12), (6, 12)]
    assert gregorian(body)[0] == "2026-12-21"
    assert client.get("/reminders", params=TODAY, headers=token).json() == [body]


def test_saving_again_changes_it_instead_of_adding_a_second(client, token):
    put(client, token, "saint/st-michael", MONTHLY)
    changed = {"repeat": "yearly", "month": 3, "lead_days": 1, "hour": 18, "enabled": False}
    body = put(client, token, "saint/st-michael", changed).json()
    assert (body["repeat"], body["month"], body["lead_days"], body["hour"]) == ("yearly", 3, 1, 18)
    assert body["enabled"] is False
    assert [d["year"] for d in body["next_dates"]] == [2020, 2021, 2022]  # ኅዳር 12 has passed
    assert len(client.get("/reminders", headers=token).json()) == 1


def test_fasts_that_move_get_their_date_of_each_year(client, token):
    lent = put(client, token, "fast/abiy-tsom", {"repeat": "yearly"}).json()
    assert lent["name"]["am"] == "ዐቢይ ጾም"
    # the Monday 55 days before ፋሲካ (2 May 2027, 16 April 2028, 8 April 2029)
    assert gregorian(lent) == ["2027-03-08", "2028-02-21", "2029-02-12"]
    nineveh = put(client, token, "fast/tsome-nenewe", {"repeat": "yearly", "lead_days": 1})
    assert gregorian(nineveh.json())[0] == "2027-02-22"
    gehad = put(client, token, "fast/gehad", {"repeat": "yearly"}).json()
    assert gregorian(gehad)[0] == "2027-01-18"


def test_the_fast_we_are_in_is_reminded_of_next_year(client, token):
    # ጾመ ነቢያት started on ኅዳር 15; the next start is a year later
    body = put(client, token, "fast/tsome-nebiyat", {"repeat": "yearly"}).json()
    assert body["next_dates"][0] == {"year": 2020, "month": 3, "day": 15, "gregorian": "2027-11-25"}


def test_feasts_that_move_and_genna(client, token):
    fasika = put(client, token, "feast/fasika", {"repeat": "yearly"}).json()
    assert fasika["name"]["en"] == "Fasika (Easter)"
    assert gregorian(fasika) == ["2027-05-02", "2028-04-16", "2029-04-08"]
    # ገና is always on 7 January: ታኅሣሥ 29, or 28 after a year with ጳጉሜን 6
    genna = put(client, token, "feast/genna", {"repeat": "yearly"}).json()
    assert gregorian(genna) == ["2027-01-07", "2028-01-07", "2029-01-07"]
    assert [d["day"] for d in genna["next_dates"]] == [29, 28, 29]


def test_one_time_reminders(client, token):
    meskel = put(client, token, "feast/meskel", {"repeat": "once", "year": 2020}).json()
    assert gregorian(meskel) == ["2027-09-28"]
    past = put(client, token, "feast/meskel", {"repeat": "once", "year": 2019}).json()
    assert past["next_dates"] == []  # kept (the phone may sync it late), but no more dates


def test_custom_daily_weekly_and_once(client, token):
    prayer = {"repeat": "daily", "title": "  ጸሎተ ነግህ  ", "hour": 6}
    daily = put(client, token, "custom/morning-prayer", prayer).json()
    assert daily["name"] == {"am": "ጸሎተ ነግህ", "en": "ጸሎተ ነግህ"}  # spaces trimmed
    assert gregorian(daily) == ["2026-12-15", "2026-12-16", "2026-12-17"]
    sunday = {"repeat": "weekly", "weekday": 7, "title": "ቅዳሴ"}
    weekly = put(client, token, "custom/kidase", sunday).json()
    assert gregorian(weekly) == ["2026-12-20", "2026-12-27", "2027-01-03"]
    once = {"repeat": "once", "title": "ክርስትና", "year": 2019, "month": 5, "day": 3}
    assert gregorian(put(client, token, "custom/baptism", once).json()) == ["2027-01-11"]
    # newest first, like the app's list
    listed = client.get("/reminders", headers=token).json()
    assert [r["subject_id"] for r in listed] == ["baptism", "kidase", "morning-prayer"]


def test_a_reminder_the_day_before_counts_from_tomorrow(client, token):
    # ታኅሣሥ 7 is tomorrow: its "day before" notification is today, so it is still next
    body = {"repeat": "monthly", "title": "x", "day": 7, "lead_days": 1}
    assert gregorian(put(client, token, "custom/x", body).json())[0] == "2026-12-16"
    # ታኅሣሥ 6 is today: the day before has passed, so next month's comes first
    body = {"repeat": "monthly", "title": "x", "day": 6, "lead_days": 1}
    assert gregorian(put(client, token, "custom/x", body).json())[0] == "2027-01-14"


def test_pagume_6_comes_once_in_four_years(client, token):
    body = {"repeat": "yearly", "title": "x", "month": 13, "day": 6}
    assert [d["year"] for d in put(client, token, "custom/x", body).json()["next_dates"]] == [
        2019, 2023, 2027
    ]


@pytest.mark.parametrize(
    ("path", "body", "why"),
    [
        ("saint/st-michael", {"repeat": "daily"}, "repeats: monthly, yearly, once"),
        ("feast/meskel", {"repeat": "monthly"}, "repeats: yearly, once"),
        ("saint/st-michael", {"repeat": "monthly", "day": 13}, "needs: no date"),
        ("saint/st-michael", {"repeat": "yearly"}, "needs: month"),
        ("fast/abiy-tsom", {"repeat": "once"}, "needs: year"),
        ("custom/abc", {"repeat": "weekly", "title": "x"}, "needs: weekday"),
        ("saint/nobody", MONTHLY, "No saint 'nobody'"),
        ("feast/nothing", {"repeat": "yearly"}, "No feast"),
        ("fast/nothing", {"repeat": "yearly"}, "No fast"),
        ("custom/abc", {"repeat": "daily"}, "needs one"),  # no title
        ("saint/st-michael", MONTHLY | {"title": "Mine"}, "Only a custom"),
        ("custom/abc", {"repeat": "daily", "title": "x", "lead_days": 1}, "come on the day"),
        # ጳጉሜን 6 is not in 2017; ጳጉሜን 12 never; St Michael (12th) never in ጳጉሜን
        ("custom/abc", {"repeat": "once", "title": "x", "year": 2017, "month": 13, "day": 6}, "not exist"),
        ("custom/abc", {"repeat": "yearly", "title": "x", "month": 13, "day": 12}, "not exist"),
        ("saint/st-michael", {"repeat": "yearly", "month": 13}, "not exist"),
    ],
)
def test_reminders_that_cannot_be_right_are_refused(client, token, path, body, why):
    response = put(client, token, path, body)
    assert response.status_code == 422
    assert why in response.json()["detail"]


@pytest.mark.parametrize(
    ("path", "body"),
    [
        ("party/st-michael", MONTHLY),  # unknown kind
        ("custom/Not Valid!", {"repeat": "daily", "title": "x"}),  # bad id
        ("saint/st-michael", {"repeat": "every-hour"}),
        ("saint/st-michael", MONTHLY | {"lead_days": 2}),  # the app offers 0, 1, 3, 7
        ("saint/st-michael", MONTHLY | {"hour": 24}),
        ("custom/abc", {"repeat": "weekly", "title": "x", "weekday": 8}),
        ("custom/abc", {"repeat": "daily", "title": ""}),
    ],
)
def test_bad_values_are_refused(client, token, path, body):
    assert put(client, token, path, body).status_code == 422


def test_delete_and_delete_again(client, token):
    put(client, token, "saint/st-michael", MONTHLY)
    assert client.delete("/reminders/saint/st-michael", headers=token).status_code == 204
    assert client.get("/reminders", headers=token).json() == []
    # sent twice after a lost connection: still fine
    assert client.delete("/reminders/saint/st-michael", headers=token).status_code == 204


def test_users_only_see_and_change_their_own(client, token, sign_up):
    put(client, token, "saint/st-michael", MONTHLY)
    other = bearer(sign_up("almaz@example.com"))
    assert client.get("/reminders", headers=other).json() == []
    client.delete("/reminders/saint/st-michael", headers=other)  # removes nothing of Abebe's
    assert len(client.get("/reminders", headers=token).json()) == 1


def test_reminders_go_with_the_account(client, token, db):
    put(client, token, "saint/st-michael", MONTHLY)
    response = client.post(
        "/auth/delete-account", json={"password": "correct-horse-1"}, headers=token
    )
    assert response.status_code == 204
    assert db.scalars(select(Reminder)).all() == []


def test_there_is_a_limit(client, token, monkeypatch):
    monkeypatch.setattr(reminders, "MAX_REMINDERS", 2)
    daily = {"repeat": "daily", "title": "x"}
    for subject in ("one", "two"):
        put(client, token, f"custom/{subject}", daily)
    assert put(client, token, "custom/three", daily).status_code == 409
    # changing one you have is still allowed
    assert put(client, token, "custom/one", daily | {"hour": 9}).status_code == 200


@pytest.mark.parametrize("today", ["0001-01-01", "1899-12-31", "2099-01-01", "9999-12-31"])
def test_a_phone_date_out_of_range_is_refused_not_a_crash(client, token, today):
    put(client, token, "custom/prayer", {"repeat": "daily", "title": "Prayer"})
    response = client.get("/reminders", params={"today": today}, headers=token)
    assert response.status_code == 422
    assert client.get("/daily", params={"start": today}).status_code == 422


@pytest.mark.parametrize("today", ["1900-01-01", "2098-12-31"])
def test_the_first_and_last_phone_dates_work_for_every_kind(client, token, today):
    put(client, token, "custom/prayer", {"repeat": "daily", "title": "Prayer"})
    put(client, token, "saint/st-michael", {**MONTHLY, "lead_days": 7})
    put(client, token, "fast/abiy-tsom", {"repeat": "yearly", "lead_days": 7})
    put(client, token, "feast/fasika", {"repeat": "yearly", "lead_days": 7})
    response = client.get("/reminders", params={"today": today}, headers=token)
    assert response.status_code == 200
    # Near the end of the calendar (2091) a yearly one may have fewer than 3 left.
    assert all(1 <= len(r["next_dates"]) <= 3 for r in response.json())
    assert client.get("/daily", params={"start": today, "days": 31}).status_code == 200


def test_reminders_are_never_cached(client, token):
    assert client.get("/reminders", headers=token).headers["Cache-Control"] == "private, no-store"


def test_the_same_new_reminder_sent_twice_is_saved_once(client, token):
    first = put(client, token, "saint/st-michael", MONTHLY)
    again = put(client, token, "saint/st-michael", {**MONTHLY, "hour": 6})
    assert (first.status_code, again.status_code) == (200, 200)
    assert again.json()["hour"] == 6
    assert again.json()["updated_at"] > first.json()["updated_at"]
    assert len(client.get("/reminders", headers=token).json()) == 1


def test_listing_asks_the_database_the_same_number_of_times_for_more_reminders(
    client, token, db
):
    def queries() -> int:
        statements = []

        def count(*_args):
            statements.append(1)

        db.expunge_all()  # forget what earlier requests loaded, as a new request would
        connection = db.connection()
        event.listen(connection, "before_cursor_execute", count)
        try:
            assert client.get("/reminders", params=TODAY, headers=token).status_code == 200
        finally:
            event.remove(connection, "before_cursor_execute", count)
        return len(statements)

    put(client, token, "feast/meskel", {"repeat": "yearly"})
    one = queries()
    put(client, token, "feast/hidar-mikael", {"repeat": "yearly"})
    put(client, token, "saint/st-michael", MONTHLY)
    assert queries() == one + 1  # + 1: the saints, now that there is one


def test_a_reminder_whose_subject_was_removed_keeps_no_name_and_no_dates(client, token, db):
    user_id = client.get("/auth/me", headers=token).json()["id"]
    db.add(Reminder(user_id=user_id, kind="feast", subject_id="gone", repeat="yearly"))
    db.flush()
    [gone] = client.get("/reminders", params=TODAY, headers=token).json()
    assert gone["name"] == {"am": None, "en": None}
    assert gone["next_dates"] == []


def test_a_one_time_reminder_for_a_movable_feast(client, token):
    body = put(client, token, "feast/fasika", {"repeat": "once", "year": 2020}).json()
    assert gregorian(body) == ["2028-04-16"]
    past = put(client, token, "feast/fasika", {"repeat": "once", "year": 2018}).json()
    assert past["next_dates"] == []  # ፋሲካ 2018 (April 2026) has passed


def test_a_saint_also_remembered_monthly_can_have_a_reminder(client, db, token):
    """Abune Estinfase Kristos is not one of the 30, but is remembered on the 9th."""
    load_saints(db, [MICHAEL, {
        "id": "estinfase-kristos", "monthly_day": None, "also_monthly_day": 9,
        "name_am": "አቡነ እስትንፋሰ ክርስቶስ", "name_en": "Abune Estinfase Kristos", "major": False,
    }])
    response = put(client, token, "saint/estinfase-kristos", MONTHLY)
    assert response.status_code == 200
    assert [(d["month"], d["day"]) for d in response.json()["next_dates"]] == [
        (4, 9), (5, 9), (6, 9)
    ]


def test_a_note_is_kept_with_the_account_and_can_be_cleared(client, token):
    body = put(client, token, "saint/st-michael", {**MONTHLY, "note": "  ሻማ ይዘው ይሂዱ  "}).json()
    assert body["note"] == "ሻማ ይዘው ይሂዱ"  # trimmed
    assert client.get("/reminders", params=TODAY, headers=token).json()[0]["note"] == body["note"]

    # Empty, or left out: no note.
    assert put(client, token, "saint/st-michael", {**MONTHLY, "note": ""}).json()["note"] is None
    assert put(client, token, "saint/st-michael", MONTHLY).json()["note"] is None


def test_a_note_has_at_most_200_characters(client, token):
    assert put(client, token, "saint/st-michael", {**MONTHLY, "note": "x" * 200}).status_code == 200
    assert put(client, token, "saint/st-michael", {**MONTHLY, "note": "x" * 201}).status_code == 422
