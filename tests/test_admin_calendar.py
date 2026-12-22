"""The Calendar tab's feasts and fasts: corrected, added, taken off the
calendar, each change kept and put back after a new load from the files."""

import pytest
from conftest import PASSWORD
from sqlalchemy import delete, select, update
from test_admin_pages import FORM, _csrf, _sign_in, admin_account, browser  # noqa: F401
from test_saints_api import MICHAEL

from mekuteriya_backend.load_content import load_feasts, load_saints
from mekuteriya_backend.models import AdminSession, Feast, TextEdit

FEASTS = [
    {"id": "meskel", "name_am": "መስቀል", "name_en": "Meskel", "month": 1, "day": 17,
     "annual": False, "major": True, "saint_id": None, "position": None},
    {"id": "genna", "name_am": "ገና", "name_en": "Genna", "month": 4, "day": 29,
     "annual": False, "major": True, "saint_id": None, "position": None},
    {"id": "hidar-mikael", "name_am": "ኅዳር ሚካኤል", "name_en": "Hidar Mikael", "month": 3, "day": 12,
     "annual": True, "major": True, "saint_id": "st-michael", "position": 1},
]
YEAR = 2018


@pytest.fixture
def calendar(db):
    db.execute(delete(TextEdit))
    db.execute(delete(Feast))
    load_saints(db, [MICHAEL])
    load_feasts(db, FEASTS)
    return db


@pytest.fixture
def signed_in(browser, admin_account, calendar):  # noqa: F811
    assert _sign_in(browser).status_code == 303
    return browser


def _feast_form(page_html, **changes):
    form = {"csrf": _csrf(page_html), "name_am": "መስቀል", "name_en": "Meskel", "month": "1", "day": "17",
            "major": "on", "saint_id": ""}
    return {k: v for k, v in (form | changes).items() if v is not None}


def _api_feast(client, feast_id):
    return next((f for f in client.get("/feasts").json() if f["id"] == feast_id), None)


def test_the_calendar_tab_has_saints_feasts_and_fasts(signed_in):
    feasts = signed_in.get("/admin/feasts")
    assert feasts.status_code == 200
    assert "መስቀል" in feasts.text and "Counted from Fasika" in feasts.text and "ሆሣዕና" in feasts.text
    fasts = signed_in.get("/admin/fasts")
    assert fasts.status_code == 200 and "ዐቢይ ጾም" in fasts.text
    assert 'href="/admin/feasts"' in signed_in.get("/admin/saints").text


def test_a_feast_is_corrected_and_the_fix_survives_a_new_load(signed_in, calendar, client):
    page = signed_in.get("/admin/feasts/meskel")
    response = signed_in.post("/admin/feasts/meskel",
                              data=_feast_form(page.text, name_en="Meskel (the True Cross)", major=None),
                              headers=FORM)
    assert response.headers["location"] == "/admin/feasts/meskel?done=saved"
    feast = _api_feast(client, "meskel")
    assert (feast["name"]["en"], feast["major"]) == ("Meskel (the True Cross)", False)
    load_feasts(calendar, FEASTS)  # the file still says "Meskel", shown
    calendar.expire_all()
    feast = _api_feast(client, "meskel")
    assert (feast["name"]["en"], feast["major"]) == ("Meskel (the True Cross)", False)
    # bring "shown on the calendar" back
    edit = calendar.scalar(select(TextEdit).where(TextEdit.field == "major"))
    assert (edit.before, edit.after) == ("yes", "no")
    page = signed_in.get("/admin/feasts/meskel")
    assert "Shown on the calendar" in page.text
    undo = signed_in.post(f"/admin/changes/{edit.id}/undo", data={"csrf": _csrf(page.text)}, headers=FORM)
    assert undo.headers["location"] == "/admin/feasts/meskel?done=undone"
    assert _api_feast(client, "meskel")["major"] is True


def test_a_new_feast_is_added_kept_by_loads_and_can_be_deleted(signed_in, calendar, client):
    page = signed_in.get("/admin/feasts/new")
    response = signed_in.post("/admin/feasts/new", data=_feast_form(
        page.text, name_am="ቅድስት አርሴማ", name_en="", month="1", day="6", major=None), headers=FORM)
    feast_id = response.headers["location"].split("/")[-1].split("?")[0]
    assert feast_id.startswith("added-")
    assert _api_feast(client, feast_id)["name"]["am"] == "ቅድስት አርሴማ"
    load_feasts(calendar, FEASTS)
    assert _api_feast(client, feast_id) is not None  # not in the file, still kept
    page = signed_in.get(f"/admin/feasts/{feast_id}")
    gone = signed_in.post(f"/admin/feasts/{feast_id}/delete", data={"csrf": _csrf(page.text)}, headers=FORM)
    assert gone.headers["location"] == "/admin/feasts?done=deleted"
    assert _api_feast(client, feast_id) is None


def test_a_feast_from_the_book_cannot_be_deleted(signed_in, client):
    page = signed_in.get("/admin/feasts/meskel")
    response = signed_in.post("/admin/feasts/meskel/delete", data={"csrf": _csrf(page.text)}, headers=FORM)
    assert response.status_code == 409 and "be deleted" in response.text
    assert _api_feast(client, "meskel") is not None


def test_genna_keeps_its_counted_day(signed_in, calendar):
    page = signed_in.get("/admin/feasts/genna")
    assert 'name="month"' not in page.text
    signed_in.post("/admin/feasts/genna", data=_feast_form(page.text, name_am="ገና", name_en="Genna",
                                                            month="5", day="1"), headers=FORM)
    assert (calendar.get(Feast, "genna").month, calendar.get(Feast, "genna").day) == (4, 29)


@pytest.mark.parametrize(("change", "problem"), [
    ({"name_am": "", "name_en": " "}, "Give the feast a name"),
    ({"month": "13", "day": "7"}, "not in the Ethiopian calendar"),
    ({"day": "x"}, "give the day as a number"),
    ({"annual": "on"}, "needs its saint"),
    ({"saint_id": "nobody"}, "Choose the saint"),
])
def test_a_wrong_feast_form_changes_nothing(signed_in, calendar, change, problem):
    page = signed_in.get("/admin/feasts/meskel")
    response = signed_in.post("/admin/feasts/meskel", data=_feast_form(page.text, **change), headers=FORM)
    assert response.status_code == 422 and problem in response.text
    assert calendar.scalar(select(TextEdit)) is None


def test_a_fast_text_is_corrected_with_its_history(signed_in, calendar, client):
    page = signed_in.get("/admin/fasts/abiy-tsom")
    assert page.status_code == 200 and "the days follow the church's rules" in page.text
    response = signed_in.post("/admin/fasts/abiy-tsom", data={
        "csrf": _csrf(page.text), "name_am": "ዐቢይ ጾም", "name_en": "Great Lent (Hudade)",
        "about_am": "አዲስ ጽሑፍ።", "about_en": ""}, headers=FORM)
    assert response.headers["location"] == "/admin/fasts/abiy-tsom?done=saved"
    lent = next(f for f in client.get(f"/observances/{YEAR}").json()["fasts"] if f["id"] == "abiy-tsom")
    assert (lent["name"]["en"], lent["about"]["am"], lent["about"]["en"]) == (
        "Great Lent (Hudade)", "አዲስ ጽሑፍ።", None)
    edit = calendar.scalar(select(TextEdit).where(TextEdit.field == "about_am"))
    page = signed_in.get("/admin/fasts/abiy-tsom")
    signed_in.post(f"/admin/changes/{edit.id}/undo", data={"csrf": _csrf(page.text)}, headers=FORM)
    lent = next(f for f in client.get(f"/observances/{YEAR}").json()["fasts"] if f["id"] == "abiy-tsom")
    assert lent["about"]["am"] == edit.before  # the book's text again


def test_a_fast_keeps_both_names(signed_in):
    page = signed_in.get("/admin/fasts/gehad")
    response = signed_in.post("/admin/fasts/gehad", data={"csrf": _csrf(page.text), "name_am": "",
                                                          "name_en": "Gehad", "about_am": "", "about_en": ""},
                              headers=FORM)
    assert response.status_code == 422


def test_undo_needs_the_password_after_15_minutes(signed_in, calendar):
    page = signed_in.get("/admin/feasts/meskel")
    signed_in.post("/admin/feasts/meskel", data=_feast_form(page.text, name_en="Meskel!"), headers=FORM)
    edit = calendar.scalar(select(TextEdit))
    calendar.execute(update(AdminSession).values(confirmed_at=None))
    refused = signed_in.post(f"/admin/changes/{edit.id}/undo", data={"csrf": _csrf(page.text)}, headers=FORM)
    assert refused.status_code == 403 and "Nothing was changed" in refused.text
    assert calendar.get(Feast, "meskel").name_en == "Meskel!"
    ok = signed_in.post(f"/admin/changes/{edit.id}/undo", data={"csrf": _csrf(page.text), "password": PASSWORD},
                        headers=FORM)
    assert ok.status_code == 303 and calendar.get(Feast, "meskel").name_en == "Meskel"


def test_the_calendar_pages_need_an_admin(browser, calendar):  # noqa: F811
    for url in ("/admin/feasts", "/admin/feasts/meskel", "/admin/feasts/new", "/admin/fasts", "/admin/fasts/gehad"):
        assert browser.get(url).headers["location"] == "/admin/sign-in"


def test_unknown_feasts_and_fasts_are_404(signed_in):
    assert signed_in.get("/admin/feasts/nothing").status_code == 404
    assert signed_in.get("/admin/fasts/nothing").status_code == 404


def test_bringing_back_only_the_month_cannot_make_a_day_that_is_not_there(signed_in, calendar, client):
    page = signed_in.get("/admin/feasts/new")
    added = signed_in.post("/admin/feasts/new", data=_feast_form(
        page.text, name_am="ቅድስት አርሴማ", name_en="", month="13", day="3", major=None), headers=FORM)
    feast_id = added.headers["location"].split("/")[-1].split("?")[0]
    page = signed_in.get(f"/admin/feasts/{feast_id}")
    signed_in.post(f"/admin/feasts/{feast_id}", data=_feast_form(
        page.text, name_am="ቅድስት አርሴማ", name_en="", month="1", day="30", major=None), headers=FORM)
    month_edit = calendar.scalar(select(TextEdit).where(TextEdit.key == feast_id, TextEdit.field == "month"))
    page = signed_in.get(f"/admin/feasts/{feast_id}")
    undo = signed_in.post(f"/admin/changes/{month_edit.id}/undo", data={"csrf": _csrf(page.text)}, headers=FORM)
    assert undo.status_code == 409 and "ጳጉሜን" in undo.text  # ጳጉሜን 30 refused
    feast = calendar.get(Feast, feast_id)
    assert (feast.month, feast.day) == (1, 30)  # unchanged, still on the calendar
