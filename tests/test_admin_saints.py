"""Admin step 4: saints' names, general texts and day stories are corrected
from /admin/saints, every change kept with what was there before; pictures
are added. Each change survives a new load from the files."""

import io

import pytest
from conftest import PASSWORD
from PIL import Image
from sqlalchemy import delete, select, update
from test_admin_pages import FORM, _csrf, _sign_in, admin_account, browser  # noqa: F401
from test_saints_api import MICHAEL

from mekuteriya_backend.load_content import load_saints, load_stories
from mekuteriya_backend.models import AdminSession, Saint, SaintStory, TextEdit

ABOUT = "ቅዱስ ሚካኤል የመላእክት አለቃ ነው።"
STORY = {"saint_id": "st-michael", "month": 3, "day": 12, "position": 1, "source": "ኅዳር 12",
         "about_am": "በዚች ቀን የመላእክት አለቃ የቅዱስ ሚካኤል በዓል ነው። ሚካኤልም አስራኤልን መራ።",
         "about_en": "On this day is the festival of Michael."}


@pytest.fixture
def saints(db):
    db.execute(delete(TextEdit))
    load_saints(db, [MICHAEL | {"about_am": ABOUT}])
    load_stories(db, [STORY])
    return db


@pytest.fixture
def signed_in(browser, admin_account, saints):  # noqa: F811
    assert _sign_in(browser).status_code == 303
    return browser


def _saint_form(page_html, **changes):
    form = {"csrf": _csrf(page_html), "name_am": "ቅዱስ ሚካኤል", "name_en": "St. Michael",
            "title_am": "ሊቀ መላእክት", "title_en": "The Archangel", "about_am": ABOUT, "about_en": ""}
    return form | changes


def _reload(db):
    """A new load from the files, as `load_content saints` and `stories` do."""
    load_saints(db, [MICHAEL | {"about_am": ABOUT}])
    load_stories(db, [STORY])
    db.expire_all()


def test_the_list_shows_the_saints(signed_in):
    page = signed_in.get("/admin/saints")
    assert page.status_code == 200
    assert "ቅዱስ ሚካኤል" in page.text and "1 day story" in page.text


def test_a_fix_to_the_general_text_is_kept_with_its_history(signed_in, saints, client):
    page = signed_in.get("/admin/saints/st-michael")
    fixed = "ቅዱስ ሚካኤል የመላእክት አለቃ ነው።\nሁለተኛ መስመር።"
    response = signed_in.post("/admin/saints/st-michael",
                              data=_saint_form(page.text, about_am=fixed.replace("\n", "\r\n")), headers=FORM)
    assert response.headers["location"] == "/admin/saints/st-michael?done=saved"
    assert client.get("/saints/st-michael").json()["about"]["am"] == fixed  # line ends made plain
    edit = saints.scalar(select(TextEdit))
    assert (edit.target, edit.key, edit.field, edit.before, edit.after) == (
        "saint", "st-michael", "about_am", ABOUT, fixed)
    _reload(saints)  # the file still has the old text: the fix wins
    assert client.get("/saints/st-michael").json()["about"]["am"] == fixed
    page = signed_in.get("/admin/saints/st-michael")
    assert "Amharic text" in page.text and "Bring back" in page.text
    # bring the book's text back
    undo = signed_in.post(f"/admin/saints/changes/{edit.id}/undo", data={"csrf": _csrf(page.text)}, headers=FORM)
    assert undo.headers["location"] == "/admin/saints/st-michael?done=undone"
    assert client.get("/saints/st-michael").json()["about"]["am"] == ABOUT
    _reload(saints)
    assert client.get("/saints/st-michael").json()["about"]["am"] == ABOUT
    assert len(saints.scalars(select(TextEdit)).all()) == 2  # the undo is in the history too


def test_a_day_story_is_fixed_and_survives_a_new_load(signed_in, saints):
    url = "/admin/saints/st-michael/stories/3/12"
    page = signed_in.get(url)
    assert page.status_code == 200 and "ኅዳር 12" in page.text and "አስራኤልን" in page.text
    fixed = STORY["about_am"].replace("አስራኤልን", "እስራኤልን")
    response = signed_in.post(url, data={"csrf": _csrf(page.text), "about_am": fixed,
                                         "about_en": STORY["about_en"]}, headers=FORM)
    assert response.headers["location"] == f"{url}?done=saved"
    _reload(saints)
    assert saints.get(SaintStory, ("st-michael", 3, 12)).about_am == fixed
    edit = saints.scalar(select(TextEdit))
    assert (edit.target, edit.key, edit.field) == ("story", "st-michael/3/12", "about_am")
    assert "Changed" in signed_in.get("/admin/saints/st-michael").text


def test_a_long_amharic_story_can_be_saved(signed_in, saints):
    url = "/admin/saints/st-michael/stories/3/12"
    page = signed_in.get(url)
    long_story = "በዚች ቀን ቅዱስ ሚካኤል። " * 1500  # about 25,000 letters: ~200 KB once a form sends it
    response = signed_in.post(url, data={"csrf": _csrf(page.text), "about_am": long_story, "about_en": ""},
                              headers=FORM)
    assert response.status_code == 303
    assert saints.get(SaintStory, ("st-michael", 3, 12)).about_am == long_story.strip()
    assert saints.get(SaintStory, ("st-michael", 3, 12)).about_en is None


def test_a_saint_keeps_a_name(signed_in, saints):
    page = signed_in.get("/admin/saints/st-michael")
    response = signed_in.post("/admin/saints/st-michael", data=_saint_form(page.text, name_am=" ", name_en=""),
                              headers=FORM)
    assert response.status_code == 422 and "Give the saint a name" in response.text
    assert saints.get(Saint, "st-michael").name_am == "ቅዱስ ሚካኤል"


def test_a_picture_is_shown_in_the_app_and_kept(signed_in, saints, client):
    page = signed_in.get("/admin/saints/st-michael")
    out = io.BytesIO()
    Image.new("RGB", (900, 1200), (200, 160, 60)).save(out, "PNG")
    response = signed_in.post("/admin/saints/st-michael/photo", data={"csrf": _csrf(page.text)},
                              files={"photo": ("michael.png", out.getvalue(), "image/png")}, headers=FORM)
    assert response.headers["location"].endswith("done=photo")
    url = client.get("/saints/st-michael").json()["image_url"]
    assert url == "/saint-photos/st-michael.jpg?v=1"
    assert client.get(url).headers["content-type"] == "image/jpeg"
    _reload(saints)
    assert client.get("/saints/st-michael").json()["image_url"] == url
    page = signed_in.get("/admin/saints/st-michael")
    signed_in.post("/admin/saints/st-michael/photo/remove", data={"csrf": _csrf(page.text)}, headers=FORM)
    assert client.get("/saints/st-michael").json()["image_url"] is None
    assert client.get("/saint-photos/st-michael.jpg").status_code == 404


def test_changes_need_the_password_after_15_minutes(signed_in, saints):
    saints.execute(update(AdminSession).values(confirmed_at=None))
    page = signed_in.get("/admin/saints/st-michael")
    response = signed_in.post("/admin/saints/st-michael", data=_saint_form(page.text, about_am="x"), headers=FORM)
    assert response.status_code == 403
    assert saints.get(Saint, "st-michael").about_am == ABOUT
    ok = signed_in.post("/admin/saints/st-michael",
                        data=_saint_form(page.text, about_am="x", password=PASSWORD), headers=FORM)
    assert ok.status_code == 303


def test_changes_need_the_form_token(signed_in, saints):
    page = signed_in.get("/admin/saints/st-michael")
    bad = _saint_form(page.text, about_am="x") | {"csrf": "0" * 64}
    assert signed_in.post("/admin/saints/st-michael", data=bad, headers=FORM).status_code == 403
    assert saints.get(Saint, "st-michael").about_am == ABOUT


def test_the_saint_pages_need_an_admin(browser, saints):  # noqa: F811
    for url in ("/admin/saints", "/admin/saints/st-michael", "/admin/saints/st-michael/stories/3/12"):
        assert browser.get(url).headers["location"] == "/admin/sign-in"


def test_unknown_saints_and_stories_are_404(signed_in):
    assert signed_in.get("/admin/saints/nobody").status_code == 404
    assert signed_in.get("/admin/saints/st-michael/stories/1/1").status_code == 404
    assert signed_in.get("/admin/saints/st-michael/stories/14/1").status_code == 422
