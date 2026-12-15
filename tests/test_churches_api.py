import pytest
from conftest import bearer
from sqlalchemy import delete, func, select
from test_saints_api import MICHAEL

from mekuteriya_backend.load_content import load_churches, load_saints
from mekuteriya_backend.models import Church, ChurchSuggestion

CENTRE = {"lat": 9.0108, "lng": 38.7613}  # the app's Addis Ababa point


def _church(id_, lat, lon, saint=None, name_en=None, **more):
    return {
        "id": id_, "source_ref": f"node/{id_}", "name_am": None, "name_en": name_en,
        "area_am": None, "area_en": None, "city": None, "country": "ET",
        "latitude": lat, "longitude": lon, "dedicated_to": saint, "phone": None, "website": None,
    } | more


CHURCHES = [
    _church("osm-n1", 9.0108, 38.7700, "st-michael", "Near Michael"),  # ~1 km east
    _church("osm-n2", 9.0108, 38.8000, "st-michael", "Far Michael"),  # ~4 km east
    _church("osm-n3", 9.0150, 38.7613, None, None),  # ~0.5 km north, no name yet
    _church("osm-n4", 9.0300, 38.7613, None, "Mary", name_am="ማርያም", area_en="Piazza"),
]


@pytest.fixture
def churches(db):
    """Only our test churches (the rest is removed, then rolled back)."""
    db.execute(delete(Church))
    load_saints(db, [MICHAEL])
    load_churches(db, CHURCHES, {})
    return db


def test_nearest_first_with_distances(client, churches):
    body = client.get("/churches/nearby", params=CENTRE).json()
    assert [c["id"] for c in body] == ["osm-n3", "osm-n1", "osm-n4", "osm-n2"]
    assert body[1]["distance_km"] == pytest.approx(0.96, abs=0.01)
    assert body[0]["name"] == {"am": None, "en": None}  # the app shows a general name


def test_only_one_saints_churches(client, churches):
    body = client.get("/churches/nearby", params=CENTRE | {"saint": "st-michael", "limit": 1}).json()
    assert [c["id"] for c in body] == ["osm-n1"]
    assert client.get("/churches/nearby", params={"saint": "nobody"}).json() == []


def test_without_a_position_the_list_starts_in_addis_and_has_no_distances(client, churches):
    body = client.get("/churches/nearby").json()
    assert body[0]["id"] == "osm-n3" and body[0]["distance_km"] is None


def test_churches_farther_than_100_km_are_not_nearby(client, churches):
    washington = {"lat": 38.9072, "lng": -77.0369}
    assert client.get("/churches/nearby", params=washington).json() == []
    # Adama is ~75 km from our test churches: they are still shown
    adama = {"lat": 8.54, "lng": 39.27}
    assert len(client.get("/churches/nearby", params=adama).json()) == 4


def test_nearby_is_cached_only_on_the_phone(client, churches):
    # the URL holds the user's position: shared caches must not keep it
    response = client.get("/churches/nearby", params=CENTRE)
    assert response.headers["cache-control"] == "private, max-age=3600"
    assert client.get("/churches/osm-n1").headers["cache-control"] == "public, max-age=3600"


def test_bad_positions_are_refused(client, churches):
    assert client.get("/churches/nearby", params={"lat": 9.0}).status_code == 422  # no lng
    assert client.get("/churches/nearby", params={"lat": 91, "lng": 0}).status_code == 422
    assert client.get("/churches/nearby", params={"limit": 501}).status_code == 422


def test_one_church(client, churches):
    body = client.get("/churches/osm-n4").json()
    assert body["name"] == {"am": "ማርያም", "en": "Mary"}
    assert body["area"] == {"am": None, "en": "Piazza"}
    assert body["location"] == {"latitude": 9.03, "longitude": 38.7613}
    assert body["source"] == "osm"  # the app shows "© OpenStreetMap contributors"
    assert client.get("/churches/osm-n1").json()["area"] is None
    assert client.get("/churches/nope").status_code == 404


# ---------- loading ----------


def test_hand_fixes_win_and_hide(churches):
    unused = load_churches(
        churches,
        CHURCHES,
        {"osm-n3": {"name_en": "Kidus Michael", "dedicated_to": "st-michael"},
         "osm-n2": {"hidden": True},
         "osm-gone": {"name_en": "x"}},
    )
    assert unused == ["osm-gone"]  # the loader warns about it
    fixed = churches.get(Church, "osm-n3")
    assert (fixed.name_en, fixed.dedicated_to) == ("Kidus Michael", "st-michael")
    assert churches.get(Church, "osm-n2") is None


def test_a_church_gone_from_the_file_is_removed(churches):
    load_churches(churches, CHURCHES[:2], {})
    assert churches.scalar(select(func.count()).select_from(Church)) == 2


def test_a_hand_fix_with_a_typo_is_refused(churches):
    with pytest.raises(ValueError, match="no saint 'st-micheal'"):
        load_churches(churches, CHURCHES, {"osm-n1": {"dedicated_to": "st-micheal"}})
    with pytest.raises(ValueError, match="unknown fields"):
        load_churches(churches, CHURCHES, {"osm-n1": {"nmae_en": "x"}})
    # a saint missing from the database, in the data file itself: a clear message too
    with pytest.raises(ValueError, match="osm-x: no saint 'arsema'"):
        load_churches(churches, [_church("osm-x", 9.0, 38.7, "arsema")], {})


# ---------- suggestions ----------

SUGGESTION = {"name": "ቅዱስ ገብርኤል", "area": "Gofa", "city": "Addis Ababa",
              "dedicated_to": "Gabriel", "latitude": 8.98, "longitude": 38.74,
              "note": "behind the school"}


def test_a_signed_in_user_suggests_a_church(client, sign_up, db):
    response = client.post("/churches/suggestions", json=SUGGESTION, headers=bearer(sign_up()))
    assert response.status_code == 201
    assert response.json()["status"] == "pending"
    saved = db.scalar(select(ChurchSuggestion))
    assert (saved.name, saved.note) == ("ቅዱስ ገብርኤል", "behind the school")


def test_suggesting_needs_sign_in(client):
    assert client.post("/churches/suggestions", json=SUGGESTION).status_code == 401


def test_a_suggestion_is_checked(client, sign_up):
    headers = bearer(sign_up())
    for bad in [
        SUGGESTION | {"latitude": None},  # a position needs both numbers
        SUGGESTION | {"name": "   "},  # spaces are not a name
        SUGGESTION | {"longitude": 200},
    ]:
        assert client.post("/churches/suggestions", json=bad, headers=headers).status_code == 422
    no_position = SUGGESTION | {"latitude": None, "longitude": None}
    assert client.post("/churches/suggestions", json=no_position, headers=headers).status_code == 201


def test_suggestions_are_limited(client, sign_up):
    headers = bearer(sign_up())
    codes = [
        client.post("/churches/suggestions", json=SUGGESTION, headers=headers).status_code
        for _ in range(11)
    ]
    assert codes == [201] * 10 + [429]
