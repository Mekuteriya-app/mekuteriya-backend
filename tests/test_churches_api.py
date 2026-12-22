import pytest
from conftest import bearer
from sqlalchemy import delete, func, select, update
from test_saints_api import MICHAEL

from mekuteriya_backend import search_cache
from mekuteriya_backend.load_content import load_churches, load_saints
from mekuteriya_backend.models import Church, ChurchSuggestion
from mekuteriya_backend.search_cache import forget_search_names, names_to_search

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


def test_churches_in_one_place_come_as_one_card(client, churches):
    # Two churches in one compound, 40 m apart, and the outline of one of them.
    load_churches(
        churches,
        [
            *CHURCHES,
            _church("osm-n5", 9.0400, 38.7613, None, None),  # the outline, nearest
            _church("osm-n6", 9.04004, 38.7613, "st-michael", None, name_am="ቅዱስ ሚካኤል"),
            _church("osm-n7", 9.04040, 38.7613, None, "Kidist Arsema"),  # 40 m
        ],
        {},
    )
    far = {"lat": 9.0500, "lng": 38.7613}  # north of them all
    body = client.get("/churches/nearby", params=far | {"limit": 2}).json()
    one, two = body
    # A named church stands for the place; the unnamed outline adds nothing.
    assert one["id"] == "osm-n6"
    assert [c["id"] for c in one["also_here"]] == ["osm-n7"]
    assert one["also_here"][0]["name"] == {"am": None, "en": "Kidist Arsema"}
    assert one["saint_name"] == {"am": "ቅዱስ ሚካኤል", "en": "St. Michael"}
    assert two["id"] == "osm-n4"  # the next place gets the second card
    # From the other side it is the same card: same church first, so the same
    # name, and its own distance (n7 is nearer from the north, n6 from here).
    south = client.get("/churches/nearby", params={"lat": 9.0300, "lng": 38.7613}).json()
    card = next(c for c in south if c["id"] in {"osm-n6", "osm-n7"})
    assert card["id"] == "osm-n6"
    assert [c["id"] for c in card["also_here"]] == ["osm-n7"]
    assert card["distance_km"] == pytest.approx(1.112, abs=0.01)
    # A church's own page names the others too.
    page = client.get("/churches/osm-n6").json()
    assert [c["id"] for c in page["also_here"]] == ["osm-n7"]
    assert page["saint_name"]["en"] == "St. Michael"
    assert client.get("/churches/osm-n1").json()["also_here"] == []


def test_the_church_named_in_both_languages_leads_its_card(client, churches):
    # Bole Medhane Alem: its second pin has a lower id but only an English name.
    load_churches(
        churches,
        [
            *CHURCHES,
            _church("osm-n5", 9.0400, 38.7613, "st-michael", "St. Madihanialem Orthodox Church"),
            _church("osm-w9", 9.0401, 38.7613, "st-michael", "Medhane Alem Church",
                    name_am="መድኃኒያለም ቤተ ክርስቲያን"),
        ],
        {},
    )
    card = client.get("/churches/nearby", params={"lat": 9.0400, "lng": 38.7613}).json()[0]
    assert card["id"] == "osm-w9"
    assert [c["id"] for c in card["also_here"]] == ["osm-n5"]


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


def test_many_churches_load_in_groups_with_fixes_and_updates(churches):
    # More than two groups of 500, as the real file (5,000+) is saved.
    many = [_church(f"osm-n{i}", 9.0 + i / 100_000, 38.7, None, f"Church {i}") for i in range(1, 1203)]
    load_churches(churches, many, {"osm-n700": {"hidden": True}, "osm-n1201": {"name_en": "Fixed"}})
    assert churches.scalar(select(func.count()).select_from(Church)) == 1201
    assert churches.get(Church, "osm-n700") is None
    assert churches.get(Church, "osm-n1201").name_en == "Fixed"
    # Loaded again with a change: updated in place, nothing doubled.
    many[0] = many[0] | {"name_en": "Renamed"}
    load_churches(churches, many, {})
    assert churches.scalar(select(func.count()).select_from(Church)) == 1202
    assert churches.get(Church, "osm-n1").name_en == "Renamed"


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


def test_search_finds_churches_at_any_distance(client, churches):
    # Nairobi, 1,165 km away: never in the nearby list (100 km), found by its name
    load_churches(db := churches, [*CHURCHES, _church("osm-n9", -1.29, 36.82, None, "St. Mary Nairobi",
                                                      name_am="ቅድስት ማርያም", country="KE")], {})
    far = client.get("/churches/search", params={"q": "mariam nairobi", **CENTRE}).json()
    assert [c["id"] for c in far] == ["osm-n9"]
    assert far[0]["distance_km"] > 1000
    assert [c["id"] for c in client.get("/churches/search", params={"q": "ማሪያም"}).json()] == ["osm-n4", "osm-n9"]
    # by the saint's name, nearest first
    found = client.get("/churches/search", params={"q": "mikael", **CENTRE}).json()
    assert [c["id"] for c in found] == ["osm-n1", "osm-n2"]
    assert client.get("/churches/search", params={"q": "piaz"}).json()[0]["id"] == "osm-n4"  # its area
    db.execute(update(Church).where(Church.id == "osm-n9").values(hidden=True))
    assert client.get("/churches/search", params={"q": "nairobi"}).json() == []
    assert client.get("/churches/search", params={"q": "x"}).status_code == 422  # 2 letters at least


def test_many_pins_in_one_compound_still_give_full_cards(client, churches):
    # 40 named pins within ~100 m, then the four test churches: every pin is
    # read, so the first card has all of them and the second card is there.
    pins = [_church(f"osm-p{i:02}", 9.0600 + i * 0.00002, 38.7613, None, f"Pin {i}") for i in range(40)]
    load_churches(churches, [*CHURCHES, *pins], {})
    body = client.get("/churches/nearby", params={"lat": 9.0610, "lng": 38.7613, "limit": 2}).json()
    assert len(body) == 2
    assert len(body[0]["also_here"]) == 39
    assert body[1]["id"] == "osm-n4"


def test_search_names_are_forgotten_again_once_a_change_is_saved(churches):
    forget_search_names(churches)  # an admin starts a change...
    names_to_search(churches)  # ...a search reads the churches before it is saved...
    assert search_cache._kept is not None
    churches.commit()  # ...and saving it forgets those old names
    assert search_cache._kept is None


def test_search_is_limited_per_address(client, churches):
    codes = [client.get("/churches/search", params={"q": "mary"}).status_code for _ in range(61)]
    assert codes[:60] == [200] * 60 and codes[60] == 429


def test_every_answer_tells_browsers_https_only(client):
    for url in ("/health", "/churches/nearby", "/privacy"):
        headers = client.get(url).headers
        assert headers["strict-transport-security"] == "max-age=31536000"
        assert headers["x-content-type-options"] == "nosniff"
