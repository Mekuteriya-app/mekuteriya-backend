import pytest
from sqlalchemy import delete, func, select, update

from mekuteriya_backend.load_content import load_english_synaxarium, load_saints
from mekuteriya_backend.models import Commemoration, Feast, Saint, SaintStory, SynaxariumDay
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


def test_the_monthly_saint_stays_the_days_saint_on_a_yearly_feast(client, content):
    """ታኅሣሥ 6 is St. Arsema's yearly feast, but the day's card stays Iyesus,
    the saint of every 6th. Arsema's entry is marked (bold, with a candle)."""
    db = content
    load_saints(db, [
        {"id": "iyesus", "monthly_day": 6, "name_am": "ኢየሱስ", "name_en": "Iyesus", "major": False},
        {"id": "arsema", "monthly_day": 29, "name_am": "ቅድስት አርሴማ", "name_en": "St. Arsema", "major": False},
    ])
    db.add(SynaxariumDay(month=4, day=6))
    db.flush()
    db.add(Commemoration(month=4, day=6, position=2, name_am="የአርሴማ በዓል", saint_id="arsema"))
    db.flush()

    day = client.get("/synaxarium/4/6").json()
    assert day["saint"]["id"] == "iyesus"
    [arsema] = day["commemorations"]
    assert (arsema["saint_id"], arsema["annual"]) == ("arsema", True)
    assert client.get("/calendar/4").json()[5]["saint"]["id"] == "iyesus"
    # ታኅሣሥ 6, 2019 is 15 December 2026.
    [tahsas_6] = client.get("/daily", params={"start": "2026-12-15", "days": 1}).json()
    assert tahsas_6["saint"]["id"] == "iyesus"
    assert tahsas_6["remembered"][0]["annual"] is True


def test_about_is_the_saints_own_text_with_the_book_day_it_was_taken_from(client, content):
    """About is the few sentences in data/monthly_saints.json, never a whole story;
    the app names the day of the book text they were taken from, in each language
    (Holy Trinity: the Amharic book's ሐምሌ 7; St. Arsema: the English book's ታኅሣሥ 6)."""
    db = content
    load_saints(db, [
        {"id": "selassie", "monthly_day": 7, "name_am": "ቅድስት ሥላሴ", "name_en": "Holy Trinity", "major": True,
         "about_am": "ሦስቱ አካላት ወደ አብርሃም ቤት ገቡ።"},
        {"id": "arsema", "monthly_day": None, "name_am": "ቅድስት አርሴማ", "name_en": "St. Arsema", "major": False,
         "about_en": "On this day the church of Arsima was consecrated."},
    ])
    db.add_all([SynaxariumDay(month=11, day=7), SynaxariumDay(month=4, day=6)])
    db.flush()
    db.add_all([
        SaintStory(saint_id="selassie", month=11, day=7, position=1000, source="test",
                   about_am="በዚችም ቀን ሦስቱ አካላት ወደ አብርሃም ቤት ገቡ። ያቀረበላቸውንም ተመገቡ።"),
        Commemoration(month=4, day=6, position=2, name_en="Consecration of the Church of Arsima",
                      text_en="On this day the church of Arsima was consecrated. And more.", saint_id="arsema"),
    ])
    db.flush()

    trinity = client.get("/saints/selassie").json()
    assert trinity["about"] == {"am": "ሦስቱ አካላት ወደ አብርሃም ቤት ገቡ።", "en": None}
    assert trinity["about_from"] == {"am": {"month": 11, "day": 7}, "en": None}
    assert client.get("/saints").json()[0]["about"] == trinity["about"]  # the list of 30 too (day 7 first)
    arsema = client.get("/saints/arsema").json()
    assert arsema["about"] == {"am": None, "en": "On this day the church of Arsima was consecrated."}
    assert arsema["about_from"] == {"am": None, "en": {"month": 4, "day": 6}}
    # No text of its own: no About, even though the book has its feast's story.
    michael = client.get("/saints/st-michael").json()
    assert michael["about"] == {"am": None, "en": None}
    assert michael["about_from"] == {"am": None, "en": None}


def test_the_feasts_the_book_names_get_the_candle(client, content):
    """Bold with a candle: a saint's yearly feast, and every entry the book itself
    names a feast (በዓል / "Festival of"), even with no saint page to open."""
    db = content
    db.add(SynaxariumDay(month=3, day=8))
    db.flush()
    db.add_all([
        Commemoration(month=3, day=8, position=1, name_am="የአርባዕቱ እንስሳ በዓል",
                      name_en="Festival of the Four Beasts"),
        Commemoration(month=3, day=8, position=2, name_am="የመላእክት አለቃ አፍኒን",
                      name_en="Festival of the Archangel Afnin"),
        Commemoration(month=3, day=8, position=3, name_am="ደቅስዮስ የብሥራትን በዓል ያደረገበት"),
        Commemoration(month=3, day=8, position=4, name_am="አባ ዮሐንስ", name_en="John"),
    ])
    db.flush()
    names = client.get("/synaxarium/3/8").json()["commemorations"]
    assert [(c["feast"], c["annual"]) for c in names] == [
        (True, False), (True, False), (False, False), (False, False),
    ]
    # "Festival of St Michael": a feast by its name, before any saint is linked.
    michael = client.get("/synaxarium/3/12").json()["commemorations"][0]
    assert (michael["feast"], michael["annual"]) == (True, False)


def test_a_feast_in_the_feast_list_gives_its_entry_the_candle(client, content):
    """Timket: the book's entry is "የጌታችን ጥምቀት", with no "በዓል" in its name.
    data/feasts.json names the entry (position), so it is bold with a candle too:
    in the day's list, the morning notifications and the search."""
    db = content
    db.execute(delete(Feast))
    db.add(SynaxariumDay(month=5, day=11))
    db.flush()
    db.add_all([
        Commemoration(month=5, day=11, position=1, name_am="የጌታችን ጥምቀት", name_en="Baptism of Christ"),
        Commemoration(month=5, day=11, position=3, name_am="የፋርስ ሰው እንጣልዮስ", name_en="Anatolius"),
        Feast(id="timket", name_am="ጥምቀት", name_en="Timket (Epiphany)", month=5, day=11,
              major=True, position=1),
    ])
    db.flush()
    names = client.get("/synaxarium/5/11").json()["commemorations"]
    assert [(c["name"]["am"], c["feast"]) for c in names] == [
        ("የጌታችን ጥምቀት", True), ("የፋርስ ሰው እንጣልዮስ", False),
    ]
    [found] = client.get("/commemorations", params={"q": "ጥምቀት"}).json()
    assert found["feast"] is True
    [day] = client.get("/daily", params={"start": "2027-01-19", "days": 1}).json()
    assert [c["feast"] for c in day["remembered"]] == [True, False]


def test_each_name_says_which_languages_have_text(client, content):
    db = content
    db.add(Commemoration(month=3, day=12, position=3, name_am="ቅድስት ሐና"))
    db.flush()
    names = client.get("/synaxarium/3/12").json()["commemorations"]
    # The Amharic book gives only names; one entry has no text at all.
    assert [c["has_text"] for c in names] == [
        {"am": False, "en": True},
        {"am": False, "en": True},
        {"am": False, "en": False},
    ]


def test_detail_page_has_the_full_text(client, content):
    first = client.get("/synaxarium/3/12").json()["commemorations"][0]
    detail = client.get(f"/commemorations/{first['id']}").json()
    assert detail["text"]["en"] == "On this day is the festival of Michael. Long story."
    assert (detail["month"], detail["day"]) == (3, 12)
    assert client.get("/commemorations/999999999").status_code == 404


def test_search_the_synaxarium_by_name(client, content):
    db = content
    db.add(Commemoration(month=3, day=12, position=3, name_am="ቅድስት ሐና"))
    db.flush()
    found = client.get("/commemorations", params={"q": "philo"}).json()
    assert [(c["name"]["en"], c["month"], c["day"]) for c in found] == [
        ("And on this day died Philotheus.", 3, 12)
    ]
    # ሀና finds ሐና: letters that sound the same match.
    assert [c["position"] for c in client.get("/commemorations", params={"q": "ሀና"}).json()] == [3]
    assert client.get("/commemorations", params={"q": "nobody here"}).json() == []
    assert client.get("/commemorations", params={"q": "a"}).status_code == 422  # too short
    assert client.get("/commemorations", params={"q": "!!"}).json() == []


def test_a_monthly_day_can_move_to_another_saint(client, content):
    db = content
    load_saints(db, [{**MICHAEL, "monthly_day": None}, {**MICHAEL, "id": "other", "name_en": "Other"}])
    assert [(s["id"], s["monthly_day"]) for s in client.get("/saints").json()] == [("other", 12)]
    assert db.get(Saint, "st-michael").monthly_day is None


def test_a_saint_also_remembered_monthly_is_in_the_days_list_not_its_saint(client, content):
    """The 9th: St. Thomas is the day's saint (one of the 30); Abune Estinfase
    Kristos is remembered that day too, in the list."""
    db = content
    load_saints(db, [
        {"id": "thomas", "monthly_day": 9, "name_am": "ቅዱስ ቶማስ", "name_en": "St. Thomas", "major": False},
        {"id": "estinfase-kristos", "monthly_day": None, "also_monthly_day": 9,
         "name_am": "አቡነ እስትንፋሰ ክርስቶስ", "name_en": "Abune Estinfase Kristos", "major": False},
    ])
    day = client.get("/synaxarium/4/9").json()
    assert day["saint"]["id"] == "thomas"
    assert [s["id"] for s in day["also_monthly"]] == ["estinfase-kristos"]
    assert client.get("/synaxarium/4/10").json()["also_monthly"] == []
    # Not one of the 30.
    assert "estinfase-kristos" not in [s["id"] for s in client.get("/saints").json()]
    # Its own page says which day of the month.
    saint = client.get("/saints/estinfase-kristos").json()
    assert (saint["monthly_day"], saint["also_monthly_day"]) == (None, 9)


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



def test_reloading_english_keeps_amharic_only_entries(content):
    """An entry only the Amharic book has (position 1000+) has a name_am but no
    text yet; reloading the English book must not delete it."""
    db = content
    db.add(Commemoration(month=3, day=12, position=1000, name_am="አዲስ ስም"))
    db.commit()

    load_english_synaxarium(db, [HIDAR_12])

    positions = db.scalars(select(Commemoration.position).order_by(Commemoration.position)).all()
    assert positions == [1, 2, 1000]


def test_pagume_6_without_a_year_is_never_404(client, content, monkeypatch):
    """The book always has a ጳጉሜን 6 reading. With no ?year= it is shown with
    the next year that has a ጳጉሜን 6; with a year it follows that year."""
    from mekuteriya_backend import saints

    monkeypatch.setattr(saints, "this_year", lambda: 2016)  # a year with 5 ጳጉሜን days
    body = client.get("/synaxarium/13/6").json()
    assert body["date"]["year"] == 2019  # the next ዘመነ ሉቃስ year
    assert client.get("/synaxarium/13/5").json()["date"]["year"] == 2016  # other days: this year
    assert client.get("/synaxarium/13/6?year=2016").status_code == 404
    assert client.get("/synaxarium/13/7").status_code == 404


FEASTS = [
    {"id": "hidar-mikael", "name_am": "ኅዳር ሚካኤል", "name_en": "Hidar St. Michael",
     "month": 3, "day": 12, "annual": True, "major": True, "saint_id": "st-michael"},
    {"id": "meskel", "name_am": "መስቀል", "name_en": "Meskel", "month": 1, "day": 17},
    {"id": "genna", "name_am": "ገና", "name_en": "Genna", "month": 4, "day": 29, "major": True},
]


@pytest.fixture
def with_feasts(content):
    from mekuteriya_backend.load_content import load_feasts
    from mekuteriya_backend.models import Feast

    content.execute(delete(Feast))
    content.commit()
    load_feasts(content, FEASTS)
    return content


def test_feasts_list_in_calendar_order(client, with_feasts):
    response = client.get("/feasts")
    assert response.headers["Cache-Control"] == "public, max-age=3600"
    meskel, michael, _ = response.json()
    assert meskel["id"] == "meskel" and meskel["annual"] is False and meskel["saint_id"] is None
    assert michael == {
        "id": "hidar-mikael", "name": {"am": "ኅዳር ሚካኤል", "en": "Hidar St. Michael"},
        "month": 3, "day": 12, "annual": True, "major": True, "saint_id": "st-michael",
    }


def test_calendar_and_day_show_the_yearly_feast(client, with_feasts):
    days = client.get("/calendar/3?year=2017").json()
    assert [f["id"] for f in days[11]["feasts"]] == ["hidar-mikael"]  # ኅዳር 12: the star
    assert days[10]["feasts"] == []
    assert days[11]["date"] == {"year": 2017, "month": 3, "day": 12, "gregorian": "2024-11-21"}
    assert client.get("/synaxarium/3/12?year=2017").json()["feasts"][0]["annual"] is True


def test_reloading_feasts_updates_and_removes(with_feasts):
    from mekuteriya_backend.load_content import load_feasts
    from mekuteriya_backend.models import Feast

    load_feasts(with_feasts, [{**FEASTS[0], "name_en": "St. Michael (Hidar)"}])
    rows = with_feasts.scalars(select(Feast)).all()
    assert [(f.id, f.name_en) for f in rows] == [("hidar-mikael", "St. Michael (Hidar)")]


def test_observances_of_a_year(client, with_feasts):
    body = client.get("/observances/2016").json()
    assert body["evangelist"] == "ዮሐንስ"
    assert body["fasika"] == {"year": 2016, "month": 8, "day": 27, "gregorian": "2024-05-05"}
    feasts = {f["id"]: f for f in body["feasts"]}
    assert feasts["genna"]["date"]["day"] == 28  # ገና on ታኅሣሥ 28 in ዘመነ ዮሐንስ
    assert feasts["siklet"]["movable"] is True and feasts["siklet"]["date"]["gregorian"] == "2024-05-03"
    fasts = {f["id"]: f for f in body["fasts"]}
    assert fasts["abiy-tsom"]["days"] == 55
    assert client.get("/observances/1800").status_code == 422  # outside 1892-2091


def test_calendar_marks_fasts_and_genna_moves(client, with_feasts):
    tahsas = client.get("/calendar/4?year=2016").json()
    assert [f["id"] for f in tahsas[27]["feasts"]] == ["genna"]  # ታኅሣሥ 28
    assert tahsas[26]["fast_id"] == "tsome-nebiyat" and tahsas[27]["fast_id"] is None
    day = client.get("/synaxarium/4/27?year=2016").json()
    assert day["fast"]["id"] == "tsome-nebiyat" and day["fast_id"] == "tsome-nebiyat"
    assert tahsas[27]["wednesday_friday_fast"] is False  # no fast on ገና
    pagume = client.get("/calendar/13?year=2015").json()
    assert len(pagume) == 6  # ጳጉሜን 6 in ዘመነ ሉቃስ
    assert len(client.get("/calendar/13?year=2016").json()) == 5
    assert client.get("/synaxarium/13/6?year=2016").status_code == 404


def test_fasts_carry_the_books_text(client, with_feasts):
    fasts = {f["id"]: f for f in client.get("/observances/2017").json()["fasts"]}
    assert fasts["gehad"]["start"]["day"] == 9  # ጥር 10, 2017 is a Saturday: the Friday before
    assert fasts["gehad"]["about"]["am"].startswith("በዚች ዕለት ምንም ምን መብልን")
    assert fasts["abiy-tsom"]["about"]["en"].startswith("And on this day also a General Council")
    assert fasts["tsome-nenewe"]["about"]["am"].startswith("የእግዚአብሔርም ቃል ዳግመኛ ወደ ዮናስ")
    assert fasts["tsome-filseta"]["about"]["am"].startswith("ሐዋርያትም ዓመት ሙሉ ቆዩ")
    assert fasts["tsome-nebiyat"]["about"] == {"am": None, "en": None}  # the book has no text for it


STORIES = [
    {"saint_id": "st-michael", "month": 3, "day": 12, "position": 1, "source": "ኅዳር 12",
     "about_am": "በዚች ቀን የቅዱስ ሚካኤል በዓል ነው።", "about_en": "On this day is the festival."},
]


@pytest.fixture
def with_stories(content):
    from mekuteriya_backend.load_content import load_stories

    load_saints(content, [{**MICHAEL, "about_am": "ሊቀ መላእክት ነው።", "about_en": "The archangel."}])
    load_stories(content, STORIES)
    return content


def test_yearly_feast_day_shows_the_days_story(client, with_stories):
    day = client.get("/synaxarium/3/12").json()
    assert day["saint_story_today"] == {"am": True, "en": True}
    # the day's whole story; the short About stays on the saint
    assert day["saint_about"] == {"am": "በዚች ቀን የቅዱስ ሚካኤል በዓል ነው።", "en": "On this day is the festival."}
    assert day["saint"]["about"]["en"] == "The archangel."  # the general text stays on the saint
    assert [c["annual"] for c in day["commemorations"]] == [True, False]  # the candle
    assert day["commemorations"][0]["saint_id"] == "st-michael"


def test_other_months_show_the_general_text(client, with_stories):
    day = client.get("/synaxarium/4/12").json()
    assert day["saint_story_today"] == {"am": False, "en": False}
    assert day["saint_about"] == {"am": "ሊቀ መላእክት ነው።", "en": "The archangel."}
    calendar = client.get("/calendar/3").json()
    assert calendar[11]["saint_story_today"] == {"am": True, "en": True}
    assert calendar[0]["saint"] is None  # no saint on that day in this test


def test_the_month_calendar_has_no_long_texts(client, with_stories):
    calendar = client.get("/calendar/3?year=2017").json()
    michael = calendar[11]["saint"]
    assert michael["id"] == "st-michael" and michael["name"]["en"]
    assert "about" not in michael and "title" not in michael  # those are on /saints/{id}
    assert "saint_about" not in calendar[11] and "fast" not in calendar[11]
    assert "summary" not in calendar[11]


def test_big_answers_are_compressed(client, with_stories):
    response = client.get("/calendar/3?year=2017", headers={"Accept-Encoding": "gzip"})
    assert response.headers["content-encoding"] == "gzip"


def test_a_yearly_feast_entry_carries_its_checked_story(client, with_stories):
    first, second = client.get("/synaxarium/3/12").json()["commemorations"]
    assert client.get(f"/commemorations/{first['id']}").json()["story"]["am"].startswith("በዚች ቀን")
    assert client.get(f"/commemorations/{second['id']}").json()["story"] is None


def test_a_story_with_no_text_only_marks_the_entry(client, with_stories):
    from mekuteriya_backend.load_content import load_stories

    load_stories(with_stories, [{**STORIES[0], "about_am": None, "about_en": None}])
    day = client.get("/synaxarium/3/12").json()
    assert day["saint_story_today"] == {"am": False, "en": False}
    assert day["saint_about"]["en"] == "The archangel."
    assert day["commemorations"][0]["annual"] is True


def test_a_story_in_one_book_only_keeps_the_general_text_in_the_other(client, with_stories):
    from mekuteriya_backend.load_content import load_stories

    load_stories(with_stories, [{**STORIES[0], "about_am": None}])
    day = client.get("/synaxarium/3/12").json()
    assert day["saint_story_today"] == {"am": False, "en": True}
    assert day["saint_about"] == {"am": "ሊቀ መላእክት ነው።", "en": "On this day is the festival."}


def test_a_long_day_story_is_shown_alone(client, with_stories):
    from mekuteriya_backend.load_content import load_stories

    long_story = "በዚች ቀን " + "ታሪክ " * 200
    load_stories(with_stories, [{**STORIES[0], "about_am": long_story}])
    assert client.get("/synaxarium/3/12").json()["saint_about"]["am"] == long_story


def test_daily_gives_each_days_saint_and_everyone_remembered(client, with_feasts):
    # 20 November 2026 = ኅዳር 11, 2019
    response = client.get("/daily", params={"start": "2026-11-20", "days": 3})
    assert response.headers["Cache-Control"] == "public, max-age=3600"
    days = response.json()
    assert [(d["date"]["month"], d["date"]["day"]) for d in days] == [(3, 11), (3, 12), (3, 13)]
    assert days[0]["saint"] is None and days[0]["remembered"] == []
    michael = days[1]
    assert michael["saint"]["name"]["en"] == "St. Michael"
    assert [r["position"] for r in michael["remembered"]] == [1, 2]
    assert [f["id"] for f in michael["feasts"]] == ["hidar-mikael"]
    assert michael["fast"] is None
    assert days[2]["wednesday_friday_fast"] is False  # a Sunday


def test_daily_crosses_pagume_into_the_new_year_and_knows_the_fasts(client, content):
    # ጳጉሜን 5, 2018 (it has 5 days that year), then መስከረም 1, 2019
    days = client.get("/daily", params={"start": "2026-09-10", "days": 2}).json()
    assert [d["date"]["year"] for d in days] == [2018, 2019]
    assert (days[1]["date"]["month"], days[1]["date"]["day"]) == (1, 1)
    # 15 December 2026 is in ጾመ ነቢያት
    fast = client.get("/daily", params={"start": "2026-12-15", "days": 1}).json()[0]["fast"]
    assert fast == {"am": "ጾመ ነቢያት", "en": "Fast of the Prophets"}


def test_daily_needs_a_start_and_at_most_31_days(client, content):
    assert client.get("/daily").status_code == 422
    assert client.get("/daily", params={"start": "2026-12-15", "days": 32}).status_code == 422


def test_daily_marks_wednesday_and_friday_fasts(client, content):
    # Wednesday 16 and Friday 18 December 2026; not Thursday 17
    days = client.get("/daily", params={"start": "2026-12-16", "days": 3}).json()
    assert [d["wednesday_friday_fast"] for d in days] == [True, False, True]


def test_daily_shows_movable_feasts(client, with_feasts):
    # ፋሲካ 2019 is Sunday 2 May 2027
    [day] = client.get("/daily", params={"start": "2027-05-02", "days": 1}).json()
    assert "fasika" in [f["id"] for f in day["feasts"]]


def test_daily_has_pagume_6_in_a_leap_year(client, content):
    # ጳጉሜን 6, 2019 is 11 September 2027; then መስከረም 1, 2020
    days = client.get("/daily", params={"start": "2027-09-11", "days": 2}).json()
    assert [(d["date"]["month"], d["date"]["day"]) for d in days] == [(13, 6), (1, 1)]
