"""Admin step 3: churches are corrected, hidden, added and given a photo from
/admin/churches. Each change is in the app at once and survives a new
OpenStreetMap load."""

import io

import pytest
from conftest import PASSWORD
from PIL import Image
from sqlalchemy import delete, select, update
from test_admin_pages import FORM, _csrf, _sign_in, admin_account, browser  # noqa: F401
from test_churches_api import CHURCHES
from test_saints_api import MICHAEL

from mekuteriya_backend.church_changes import PhotoError, make_jpeg
from mekuteriya_backend.load_content import load_churches, load_saints
from mekuteriya_backend.models import AdminAction, AdminSession, Church, ChurchEdit, ChurchPhoto


@pytest.fixture
def churches(db):
    db.execute(delete(Church))
    load_saints(db, [MICHAEL])
    load_churches(db, CHURCHES, {})
    return db


@pytest.fixture
def signed_in(browser, admin_account, churches):  # noqa: F811
    assert _sign_in(browser).status_code == 303
    return browser


def _form(page_html, **changes):
    form = {
        "csrf": _csrf(page_html), "name_am": "ቅዱስ ሚካኤል", "name_en": "Near Michael",
        "area_am": "", "area_en": "", "city": "Addis Ababa", "country": "ET",
        "latitude": "9.0108", "longitude": "38.77", "dedicated_to": "st-michael",
    }
    return form | changes


def _photo(width=2400, height=1800, kind="JPEG", gps=True) -> bytes:
    picture = Image.new("RGB", (width, height), (120, 80, 200))
    out = io.BytesIO()
    exif = Image.Exif()
    if gps:
        exif[0x8825] = {1: "N", 2: (9.0, 1.0, 30.0), 3: "E", 4: (38.0, 45.0, 0.0)}  # GPS
        exif[0x010F] = "PhoneMaker"
    picture.save(out, kind, exif=exif.tobytes()) if kind == "JPEG" else picture.save(out, kind)
    return out.getvalue()


def _reload_osm(db):
    """A new OpenStreetMap load, as `load_content churches` does."""
    load_churches(db, CHURCHES, {})
    db.expire_all()


def test_the_list_finds_churches_in_either_language(signed_in):
    page = signed_in.get("/admin/churches")
    assert page.status_code == 200 and "4 churches" in page.text
    assert "ማርያም" in signed_in.get("/admin/churches", params={"q": "ማርያ"}).text
    found = signed_in.get("/admin/churches", params={"q": "piaz"}).text
    assert "/admin/churches/osm-n4" in found and "/admin/churches/osm-n1" not in found
    assert "1 church " in signed_in.get("/admin/churches", params={"q": "osm-n2"}).text
    assert "0 churches" in signed_in.get("/admin/churches", params={"q": "100%_"}).text


def test_a_correction_is_in_the_app_and_survives_a_new_osm_load(signed_in, churches, client):
    page = signed_in.get("/admin/churches/osm-n1")
    assert page.status_code == 200 and 'value="Near Michael"' in page.text
    saved = signed_in.post("/admin/churches/osm-n1", data=_form(page.text), headers=FORM)
    assert saved.headers["location"] == "/admin/churches/osm-n1?done=saved"
    assert client.get("/churches/osm-n1").json()["name"]["am"] == "ቅዱስ ሚካኤል"
    edit = churches.get(ChurchEdit, "osm-n1")
    assert edit.fields == {"name_am": "ቅዱስ ሚካኤል", "city": "Addis Ababa"}  # only what changed
    _reload_osm(churches)
    body = client.get("/churches/osm-n1").json()
    assert (body["name"]["am"], body["city"]) == ("ቅዱስ ሚካኤል", "Addis Ababa")
    assert "changed by you: city, name_am" in signed_in.get("/admin/churches/osm-n1").text
    again = signed_in.post("/admin/churches/osm-n1", data=_form(page.text), headers=FORM)
    assert again.headers["location"].endswith("done=nothing")


def test_hiding_takes_it_off_the_app_even_after_a_new_osm_load(signed_in, churches, client):
    page = signed_in.get("/admin/churches/osm-n1")
    hidden = signed_in.post("/admin/churches/osm-n1/hide", data={"csrf": _csrf(page.text)}, headers=FORM)
    assert hidden.headers["location"].endswith("done=hidden")
    assert client.get("/churches/osm-n1").status_code == 404
    _reload_osm(churches)
    assert client.get("/churches/osm-n1").status_code == 404
    nearby = [c["id"] for c in client.get("/churches/nearby", params={"lat": 9.0108, "lng": 38.77}).json()]
    assert "osm-n1" not in nearby
    assert "/admin/churches/osm-n1" in signed_in.get("/admin/churches?show=hidden").text
    shown = signed_in.post("/admin/churches/osm-n1/show", data={"csrf": _csrf(page.text)}, headers=FORM)
    assert shown.headers["location"].endswith("done=shown")
    assert client.get("/churches/osm-n1").status_code == 200


def test_a_missing_church_is_added(signed_in, churches, client):
    page = signed_in.get("/admin/churches/new")
    response = signed_in.post("/admin/churches/new", data=_form(
        page.text, name_am="ቅድስት አርሴማ", name_en="", latitude="9.05", longitude="38.70", dedicated_to=""),
        headers=FORM)
    church_id = response.headers["location"].split("/")[-1].split("?")[0]
    assert church_id.startswith("added-")
    assert client.get(f"/churches/{church_id}").json()["name"]["am"] == "ቅድስት አርሴማ"
    assert churches.get(Church, church_id).source == "added"
    _reload_osm(churches)
    assert client.get(f"/churches/{church_id}").status_code == 200  # OSM loads keep it
    assert churches.scalar(select(AdminAction.action).order_by(AdminAction.id.desc())) == "add-church"


def test_a_wrong_form_is_refused(signed_in, churches):
    page = signed_in.get("/admin/churches/osm-n1")
    response = signed_in.post("/admin/churches/osm-n1", data=_form(page.text, latitude="north"), headers=FORM)
    assert response.status_code == 422 and "Latitude: give a number" in response.text
    assert churches.get(ChurchEdit, "osm-n1") is None


def test_a_position_outside_the_country_is_refused(signed_in, churches):
    page = signed_in.get("/admin/churches/osm-n1")
    swapped = _form(page.text, latitude="38.77", longitude="9.0108")  # the Mediterranean
    response = signed_in.post("/admin/churches/osm-n1", data=swapped, headers=FORM)
    assert response.status_code == 422 and "Latitude and longitude look swapped" in response.text
    nowhere = _form(page.text, latitude="0", longitude="0")
    response = signed_in.post("/admin/churches/osm-n1", data=nowhere, headers=FORM)
    assert response.status_code == 422 and "That position is not in Ethiopia" in response.text
    assert churches.get(ChurchEdit, "osm-n1") is None


def test_a_photo_is_cleaned_shown_in_the_app_and_kept(signed_in, churches, client):
    page = signed_in.get("/admin/churches/osm-n4")
    response = signed_in.post("/admin/churches/osm-n4/photo", data={"csrf": _csrf(page.text)},
                              files={"photo": ("church.jpg", _photo(), "image/jpeg")}, headers=FORM)
    assert response.status_code == 303, (response.status_code, response.text[-600:])
    assert response.headers["location"].endswith("done=photo")
    url = client.get("/churches/osm-n4").json()["image_url"]
    assert url == "/church-photos/osm-n4.jpg?v=1"
    served = client.get(url)
    assert served.headers["content-type"] == "image/jpeg"
    assert "immutable" in served.headers["cache-control"]
    with Image.open(io.BytesIO(served.content)) as kept:
        assert max(kept.size) == 1600
        assert not kept.getexif()  # no GPS position, no phone details
    _reload_osm(churches)
    assert client.get("/churches/osm-n4").json()["image_url"] == url
    # a new photo gets a new address, so phones don't keep the old one
    page = signed_in.get("/admin/churches/osm-n4")
    signed_in.post("/admin/churches/osm-n4/photo", data={"csrf": _csrf(page.text)},
                   files={"photo": ("new.png", _photo(800, 600, "PNG"), "image/png")}, headers=FORM)
    assert client.get("/churches/osm-n4").json()["image_url"].endswith("?v=2")
    removed = signed_in.post("/admin/churches/osm-n4/photo/remove", data={"csrf": _csrf(page.text)},
                             headers=FORM)
    assert removed.headers["location"].endswith("done=photo-removed")
    assert client.get("/churches/osm-n4").json()["image_url"] is None
    assert client.get("/church-photos/osm-n4.jpg").status_code == 404
    _reload_osm(churches)
    assert client.get("/churches/osm-n4").json()["image_url"] is None


@pytest.mark.parametrize(("data", "problem"), [
    (b"not a picture at all", "JPEG, PNG or WebP"),
    (_photo(400, 400, "TIFF", gps=False), "JPEG, PNG or WebP"),  # never even opened
    (_photo(200, 200, gps=False), "too small"),
    (b"x" * (10 * 1024 * 1024 + 1), "too big"),
])
def test_a_file_that_is_not_a_good_photo_is_refused(data, problem):
    with pytest.raises(PhotoError, match=problem):
        make_jpeg(data)


def test_a_refused_photo_changes_nothing(signed_in, churches):
    page = signed_in.get("/admin/churches/osm-n4")
    response = signed_in.post("/admin/churches/osm-n4/photo", data={"csrf": _csrf(page.text)},
                              files={"photo": ("x.jpg", b"GIF89a....", "image/jpeg")}, headers=FORM)
    assert response.status_code == 422
    assert churches.get(ChurchPhoto, "osm-n4") is None


def test_changes_need_the_password_after_15_minutes(signed_in, churches):
    churches.execute(update(AdminSession).values(confirmed_at=None))
    page = signed_in.get("/admin/churches/osm-n1")
    assert 'type="password"' in page.text
    url = "/admin/churches/osm-n1/hide"
    assert signed_in.post(url, data={"csrf": _csrf(page.text)}, headers=FORM).status_code == 403
    wrong = {"csrf": _csrf(page.text), "password": "wrong-password-1"}
    assert signed_in.post(url, data=wrong, headers=FORM).status_code == 403
    assert churches.get(Church, "osm-n1").hidden is False
    right = {"csrf": _csrf(page.text), "password": PASSWORD}
    assert signed_in.post(url, data=right, headers=FORM).status_code == 303


def test_changes_need_the_form_token_and_our_own_site(signed_in, churches):
    page = signed_in.get("/admin/churches/osm-n1")
    assert signed_in.post("/admin/churches/osm-n1/hide", data={"csrf": "0" * 64}, headers=FORM).status_code == 403
    other_site = {"Origin": "https://evil.example", "Sec-Fetch-Site": "cross-site"}
    assert signed_in.post("/admin/churches/osm-n1/hide", data={"csrf": _csrf(page.text)},
                          headers=other_site).status_code == 403
    assert churches.get(Church, "osm-n1").hidden is False


def test_the_church_pages_need_an_admin(browser, churches):  # noqa: F811
    for url in ("/admin/churches", "/admin/churches/osm-n1", "/admin/churches/new"):
        assert browser.get(url).headers["location"] == "/admin/sign-in"


def test_an_unknown_church_is_404(signed_in):
    assert signed_in.get("/admin/churches/osm-n999").status_code == 404
    assert signed_in.get("/admin/churches/bad id").status_code == 422


def test_only_admin_pages_take_bigger_bodies(signed_in, churches):
    big = b"x" * (200 * 1024)  # a long Amharic story, as a form sends it
    assert signed_in.post("/admin/churches/osm-n1", content=big, headers=FORM).status_code != 413
    assert signed_in.post("/admin/churches/osm-n1", content=b"x" * (2 * 1024 * 1024),
                          headers=FORM).status_code == 413
    assert signed_in.post("/auth/sign-in", content=big).status_code == 413  # the app's API stays small
    huge = b"x" * (12 * 1024 * 1024)
    assert signed_in.post("/admin/churches/osm-n1/photo", content=huge, headers=FORM).status_code == 413


def test_without_the_admin_cookie_a_photo_upload_is_small_only(browser, churches):  # noqa: F811
    big = b"x" * (200 * 1024)
    assert browser.post("/admin/churches/osm-n1/photo", content=big, headers=FORM).status_code == 413


def test_the_church_form_can_fill_in_where_the_admin_is(signed_in):
    page = signed_in.get("/admin/churches/new")
    assert "data-locate" in page.text and '<script src="/admin/static/admin.js"' in page.text
    csp = page.headers["content-security-policy"]
    assert "script-src 'self'" in csp and "unsafe-inline" not in csp
    assert page.headers["permissions-policy"].startswith("geolocation=(self)")
    assert signed_in.get("/admin/static/admin.js").status_code == 200


def test_the_form_pages_can_be_closed_without_saving(signed_in, churches):
    for path in ("/admin/churches/new", "/admin/churches/osm-n1"):
        page = signed_in.get(path).text
        assert 'class="close" href="/admin/churches"' in page  # the × at the top
        assert 'class="cancel" href="/admin/churches">Cancel</a>' in page  # next to Save
