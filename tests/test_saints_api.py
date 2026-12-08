import pytest
from sqlalchemy import delete, func, select, update

from mekuteriya_backend.load_content import load_english_synaxarium, load_saints
from mekuteriya_backend.models import Commemoration, Saint, SynaxariumDay
from mekuteriya_backend.synaxarium_en import Day, Entry

MICHAEL = {
    "id": "st-michael",
    "monthly_day": 12,
    "name_am": "ቅዱስ ሚካኤል",
    "name_en": "St. Michael",
    "title_am": "ሊቀ መላእክት",
    "title_en": "The Archangel",
    "major": True,
}
HIDAR_12 = Day(
    month=3,
    day=12,
    entries=[
        Entry(1, "On this day is the festival of Michael.", "On this day is the festival of Michael. Long story.", ["Festival of St Michael"]),
        Entry(2, "And on this day died Philotheus.", "And on this day died Philotheus."),
    ],
)


@pytest.fixture
def content(db):
    """Only our test saints and days (the rest is removed, then rolled back)."""
    db.execute(delete(Commemoration))
    db.execute(delete(SynaxariumDay))
    db.execute(delete(Saint))
    db.commit()
    load_saints(db, [MICHAEL])
    load_english_synaxarium(db, [HIDAR_12])
    return db


def test_monthly_saints(client, content):
    response = client.get("/saints")
    assert response.status_code == 200
    assert response.headers["Cache-Control"] == "public, max-age=3600"
    [saint] = response.json()
    assert saint["id"] == "st-michael"
    assert saint["name"] == {"am": "ቅዱስ ሚካኤል", "en": "St. Michael"}
    assert saint["monthly_day"] == 12


def test_one_saint_and_unknown_saint(client, content):
    assert client.get("/saints/st-michael").json()["major"] is True
    assert client.get("/saints/nobody").status_code == 404


def test_calendar_has_30_days_with_the_monthly_saint(client, content):
    days = client.get("/calendar/3").json()
    assert len(days) == 30
    assert days[11]["day"] == 12 and days[11]["saint"]["id"] == "st-michael"
    assert days[0]["saint"] is None


def test_pagume_has_6_days_and_bad_months_are_rejected(client, content):
    assert len(client.get("/calendar/13").json()) == 6
    assert client.get("/calendar/0").status_code == 422
    assert client.get("/calendar/14").status_code == 422
    assert client.get("/synaxarium/13/7").status_code == 404


def test_day_page_lists_every_commemoration(client, content):
    day = client.get("/synaxarium/3/12").json()
    assert day["saint"]["id"] == "st-michael"
    names = [(c["position"], c["name"]["en"], c["major"]) for c in day["commemorations"]]
    assert names == [
        (1, "Festival of St Michael", True),  # a festival gets the star
        (2, "And on this day died Philotheus.", False),
    ]
    assert day["commemorations"][0]["name"]["am"] is None  # no Amharic yet


def test_detail_page_has_the_full_text(client, content):
    first = client.get("/synaxarium/3/12").json()["commemorations"][0]
    detail = client.get(f"/commemorations/{first['id']}").json()
    assert detail["text"]["en"] == "On this day is the festival of Michael. Long story."
    assert (detail["month"], detail["day"]) == (3, 12)
    assert client.get("/commemorations/999999999").status_code == 404


def test_loading_again_updates_instead_of_copying(content):
    db = content
    changed = Day(3, 12, [Entry(1, "Changed.", "Changed text.")])
    db.execute(
        update(Commemoration)
        .where(Commemoration.position == 1)
        .values(text_am="የአማርኛ ጽሑፍ")
    )
    db.commit()

    load_saints(db, [MICHAEL])
    load_english_synaxarium(db, [changed])

    assert db.scalar(select(func.count()).select_from(Saint)) == 1
    rows = db.scalars(select(Commemoration).order_by(Commemoration.position)).all()
    assert [r.position for r in rows] == [1]  # entry 2 is gone from the book
    assert rows[0].text_en == "Changed text."
    assert rows[0].text_am == "የአማርኛ ጽሑፍ"  # Amharic is never touched
