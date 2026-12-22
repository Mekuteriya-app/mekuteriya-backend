"""Admin step 2: church suggestions are checked, then approved (on the map at
once) or rejected, and a change needs the password if the last one was over
15 minutes ago."""

import re
import uuid
from datetime import timedelta

import pytest
from conftest import PASSWORD
from sqlalchemy import func, select, update
from test_admin_pages import EMAIL, FORM, _csrf, _sign_in, admin_account, browser  # noqa: F401

from mekuteriya_backend.models import (
    AdminAction,
    AdminSession,
    Church,
    ChurchSuggestion,
    Saint,
    User,
)
from mekuteriya_backend.suggestions import by_script


@pytest.fixture
def suggestion(db, sign_up):
    if db.get(Saint, "st-michael") is None:
        db.add(Saint(id="st-michael", name_am="ቅዱስ ሚካኤል", name_en="St. Michael"))
    sign_up("member@example.com")
    sender = db.scalar(select(User).where(User.email == "member@example.com"))
    found = ChurchSuggestion(
        user_id=sender.id, name="ቅዱስ ሚካኤል", area="Piassa", city="Addis Ababa",
        dedicated_to="Michael", latitude=9.0301234, longitude=38.7501234, note="Near the school",
    )
    db.add(found)
    db.flush()
    return found


@pytest.fixture
def signed_in(browser, admin_account):  # noqa: F811
    assert _sign_in(browser).status_code == 303
    return browser


def _approve_form(page_html, **changes):
    form = {
        "csrf": _csrf(page_html), "name_am": "ቅዱስ ሚካኤል", "name_en": "St. Michael",
        "area_am": "ፒያሳ", "area_en": "Piassa", "city": "Addis Ababa", "country": "ET",
        "latitude": "9.030123", "longitude": "38.750123", "dedicated_to": "st-michael",
    }
    return form | changes


def _go_stale(db):
    """As if the password was last typed 16 minutes ago."""
    db.execute(update(AdminSession).values(confirmed_at=AdminSession.confirmed_at - timedelta(minutes=16)))


def test_the_list_shows_waiting_suggestions_and_who_sent_them(signed_in, suggestion):
    page = signed_in.get("/admin/suggestions")
    assert page.status_code == 200
    assert "ቅዱስ ሚካኤል" in page.text
    assert "member@example.com" in page.text
    assert f"/admin/suggestions/{suggestion.id}" in page.text


def test_the_page_fills_the_form_from_the_suggestion(signed_in, suggestion):
    page = signed_in.get(f"/admin/suggestions/{suggestion.id}")
    assert page.status_code == 200
    for value in ('value="ቅዱስ ሚካኤል"', 'value="Piassa"',
                  'value="9.030123"', 'value="38.750123"', "openstreetmap.org/?mlat=", "Near the school"):
        assert value in page.text, value
    assert 'type="password"' not in page.text  # just signed in: no password asked


def test_approving_puts_the_church_in_the_app(signed_in, suggestion, db, client):
    page = signed_in.get(f"/admin/suggestions/{suggestion.id}")
    response = signed_in.post(f"/admin/suggestions/{suggestion.id}/approve",
                              data=_approve_form(page.text), headers=FORM)
    assert response.status_code == 303, re.search(r'role="alert">([^<]*)', response.text)
    assert response.headers["location"] == "/admin/suggestions?done=approved"
    db.refresh(suggestion)
    church_id = f"added-{suggestion.id.hex[:12]}"
    assert (suggestion.status, suggestion.church_id) == ("approved", church_id)
    assert suggestion.decided_at is not None
    church = db.get(Church, church_id)
    assert (church.source, church.name_en, church.area_am, church.dedicated_to) == (
        "added", "St. Michael", "ፒያሳ", "st-michael")
    assert client.get(f"/churches/{church_id}").status_code == 200
    assert db.scalar(select(AdminAction.action).order_by(AdminAction.id.desc())) == "approve-suggestion"
    assert "ቅዱስ ሚካኤል" not in signed_in.get("/admin/suggestions").text  # no longer waiting


def test_an_approved_church_can_be_corrected_then_taken_off(signed_in, suggestion, db, client):
    page = signed_in.get(f"/admin/suggestions/{suggestion.id}")
    url = f"/admin/suggestions/{suggestion.id}"
    signed_in.post(f"{url}/approve", data=_approve_form(page.text), headers=FORM)
    church_id = f"added-{suggestion.id.hex[:12]}"
    # the page now shows the church as it is in the app, to correct it
    page = signed_in.get(url)
    assert "Save changes" in page.text and 'value="Piassa"' in page.text
    fixed = signed_in.post(f"{url}/approve", data=_approve_form(page.text, name_en="St. Michael Church"),
                           headers=FORM)
    assert fixed.headers["location"] == "/admin/suggestions?done=saved"
    assert client.get(f"/churches/{church_id}").json()["name"]["en"] == "St. Michael Church"
    assert db.scalar(select(func.count()).where(Church.source == "added")) == 1  # never two copies
    # a wrong approval is undone: the church leaves the app
    page = signed_in.get(url)
    gone = signed_in.post(f"{url}/reject", data={"csrf": _csrf(page.text)}, headers=FORM)
    assert gone.status_code == 303
    db.refresh(suggestion)
    assert (suggestion.status, suggestion.church_id) == ("rejected", None)
    assert client.get(f"/churches/{church_id}").status_code == 404


def test_a_rejected_suggestion_can_be_approved_after_all(signed_in, suggestion, db, client):
    url = f"/admin/suggestions/{suggestion.id}"
    page = signed_in.get(url)
    signed_in.post(f"{url}/reject", data={"csrf": _csrf(page.text)}, headers=FORM)
    page = signed_in.get(url)
    assert "Approve after all" in page.text
    assert signed_in.post(f"{url}/approve", data=_approve_form(page.text), headers=FORM).status_code == 303
    db.refresh(suggestion)
    assert suggestion.status == "approved"
    assert client.get(f"/churches/{suggestion.church_id}").status_code == 200


def test_both_languages_in_one_box_are_split(signed_in, suggestion, db):
    suggestion.name, suggestion.area = "ቅዱስ ሚካኤል / St. Michael", "ቦሌ Bole"
    db.flush()
    page = signed_in.get(f"/admin/suggestions/{suggestion.id}").text
    for value in ('name="name_am" value="ቅዱስ ሚካኤል"', 'name="name_en" value="St. Michael"',
                  'name="area_am" value="ቦሌ"', 'name="area_en" value="Bole"'):
        assert value in page, value


def test_rejecting_keeps_it_off_the_map(signed_in, suggestion, db):
    page = signed_in.get(f"/admin/suggestions/{suggestion.id}")
    response = signed_in.post(f"/admin/suggestions/{suggestion.id}/reject",
                              data={"csrf": _csrf(page.text)}, headers=FORM)
    assert response.headers["location"] == "/admin/suggestions?done=rejected"
    db.refresh(suggestion)
    assert suggestion.status == "rejected"
    assert db.scalar(select(Church).where(Church.source == "added")) is None
    assert "rejected" in signed_in.get("/admin/suggestions?show=all").text
    again = signed_in.post(f"/admin/suggestions/{suggestion.id}/reject",
                           data={"csrf": _csrf(page.text)}, headers=FORM)
    assert again.status_code == 409


@pytest.mark.parametrize(("change", "problem"), [
    ({"name_am": "", "name_en": "  "}, "Give the church a name"),
    ({"latitude": "nine"}, "Latitude: give a number"),
    ({"longitude": "200"}, "Longitude: give a number"),
    ({"country": "Ethiopia"}, "Country: two capital letters"),
    ({"dedicated_to": "no-such-saint"}, "Choose the saint from the list."),
])
def test_a_wrong_form_changes_nothing(signed_in, suggestion, db, change, problem):
    page = signed_in.get(f"/admin/suggestions/{suggestion.id}")
    response = signed_in.post(f"/admin/suggestions/{suggestion.id}/approve",
                              data=_approve_form(page.text, **change), headers=FORM)
    assert response.status_code == 422
    assert problem in response.text
    db.refresh(suggestion)
    assert suggestion.status == "pending"


def test_after_15_minutes_a_change_needs_the_password(signed_in, suggestion, db):
    _go_stale(db)
    page = signed_in.get(f"/admin/suggestions/{suggestion.id}")
    assert 'type="password"' in page.text
    url = f"/admin/suggestions/{suggestion.id}/reject"
    missing = signed_in.post(url, data={"csrf": _csrf(page.text)}, headers=FORM)
    assert missing.status_code == 403 and "Type your password" in missing.text
    wrong = signed_in.post(url, data={"csrf": _csrf(page.text), "password": "wrong-password-1"}, headers=FORM)
    assert wrong.status_code == 403 and "Wrong password" in wrong.text
    db.refresh(suggestion)
    assert suggestion.status == "pending"
    right = signed_in.post(url, data={"csrf": _csrf(page.text), "password": PASSWORD}, headers=FORM)
    assert right.status_code == 303
    # remembered: the next 15 minutes need no password
    assert 'type="password"' not in signed_in.get(f"/admin/suggestions/{suggestion.id}").text


def test_wrong_confirm_passwords_are_limited(signed_in, suggestion, db):
    _go_stale(db)
    page = signed_in.get(f"/admin/suggestions/{suggestion.id}")
    url = f"/admin/suggestions/{suggestion.id}/reject"
    answers = [signed_in.post(url, data={"csrf": _csrf(page.text), "password": f"wrong-{i}-pass"},
                              headers=FORM) for i in range(6)]
    assert [a.status_code for a in answers] == [403] * 6
    # The 6th is refused before the password is even checked, shown on the page.
    assert "Too many wrong passwords. Wait 15 minutes." in answers[-1].text
    assert db.get(ChurchSuggestion, suggestion.id).status == "pending"


def test_changes_need_the_form_token_and_our_own_site(signed_in, suggestion, db):
    page = signed_in.get(f"/admin/suggestions/{suggestion.id}")
    url = f"/admin/suggestions/{suggestion.id}/reject"
    assert signed_in.post(url, data={"csrf": "0" * 64}, headers=FORM).status_code == 403
    other_site = {"Origin": "https://evil.example", "Sec-Fetch-Site": "cross-site"}
    assert signed_in.post(url, data={"csrf": _csrf(page.text)}, headers=other_site).status_code == 403
    db.refresh(suggestion)
    assert suggestion.status == "pending"


def test_the_suggestion_pages_need_an_admin(browser, suggestion):  # noqa: F811
    for url in ("/admin/suggestions", f"/admin/suggestions/{suggestion.id}"):
        assert browser.get(url).headers["location"] == "/admin/sign-in"
    assert browser.post(f"/admin/suggestions/{suggestion.id}/reject", data={"csrf": "x"},
                        headers=FORM).headers["location"] == "/admin/sign-in"
    assert browser.get(f"/admin/suggestions/{uuid.uuid4()}").status_code == 303


def test_an_unknown_suggestion_is_404(signed_in):
    assert signed_in.get(f"/admin/suggestions/{uuid.uuid4()}").status_code == 404


@pytest.mark.parametrize(("text", "split"), [
    ("ቅዱስ ሚካኤል St. Michael", ("ቅዱስ ሚካኤል", "St. Michael")),
    ("St. Mary (ማርያም)", ("ማርያም", "St. Mary")),
    ("ቀበና - Kebena", ("ቀበና", "Kebena")),
    ("22 ማዞሪያ", ("22 ማዞሪያ", None)),
    ("Bole", (None, "Bole")),
    ("", (None, None)),
])
def test_text_is_split_into_amharic_and_english_by_its_letters(text, split):
    assert by_script(text) == split


def test_what_a_user_wrote_is_shown_as_text_never_run(signed_in, suggestion, db):
    suggestion.name = '<script>alert(1)</script><img src=x onerror=alert(2)>'
    suggestion.note = '"><script>alert(3)</script>'
    db.flush()
    for url in ("/admin/suggestions", f"/admin/suggestions/{suggestion.id}"):
        page = signed_in.get(url).text
        assert "<script>alert" not in page and "<img src=x" not in page
        assert "&lt;script&gt;alert(1)&lt;/script&gt;" in page


def test_a_church_approved_in_the_terminal_is_taken_off_by_the_page(signed_in, suggestion, db, client,
                                                                     tmp_path, monkeypatch):
    import argparse
    import json

    from mekuteriya_backend import suggestions

    added_file = tmp_path / "churches_added.json"
    monkeypatch.setattr(suggestions, "ADDED_FILE", added_file)
    flags = dict.fromkeys(("lat", "lng", "name_am", "area_am", "area_en", "city", "saint"))
    suggestions.approve(db, argparse.Namespace(id=str(suggestion.id), country="ET",
                                               name_en="St. Michael", **flags))
    church_id = f"added-{suggestion.id.hex[:12]}"
    assert suggestion.church_id == church_id and suggestion.decided_at is not None
    # One approved before church_id was kept: the page finds it all the same.
    suggestion.church_id = None
    db.flush()

    page = signed_in.get(f"/admin/suggestions/{suggestion.id}")
    response = signed_in.post(f"/admin/suggestions/{suggestion.id}/reject",
                              data={"csrf": _csrf(page.text)}, headers=FORM)
    assert response.status_code == 303
    assert db.get(Church, church_id) is None  # off the map
    assert json.loads(added_file.read_text(encoding="utf-8"))["churches"] == []  # and the file
