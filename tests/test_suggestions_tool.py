"""The admin's tool for churches users suggest (python -m mekuteriya_backend.suggestions)."""

import argparse
import json

import pytest
from sqlalchemy import select

from mekuteriya_backend import suggestions
from mekuteriya_backend.load_content import load_added_churches
from mekuteriya_backend.models import Church, ChurchSuggestion, User


@pytest.fixture
def added_file(tmp_path, monkeypatch):
    path = tmp_path / "churches_added.json"
    monkeypatch.setattr(suggestions, "ADDED_FILE", path)
    return path


def suggest(db, **fields) -> ChurchSuggestion:
    user = User(email="abebe@example.com")
    db.add(user)
    db.flush()
    values = {"name": "ቅዱስ ሚካኤል", "area": "ቦሌ", "city": "Addis Ababa"} | fields
    suggestion = ChurchSuggestion(user_id=user.id, **values)
    db.add(suggestion)
    db.commit()
    return suggestion


def approve_args(short_id, **flags) -> argparse.Namespace:
    fields = ("lat", "lng", "name_am", "name_en", "area_am", "area_en", "city", "saint")
    values = {"id": short_id, "country": "ET"} | dict.fromkeys(fields)
    return argparse.Namespace(**(values | flags))


def test_approving_puts_the_church_on_the_map_and_in_the_file(db, added_file):
    suggestion = suggest(db, latitude=8.9726, longitude=38.8987)
    suggestions.approve(db, approve_args(str(suggestion.id)[:8], name_en="St Michael Church"))

    saved = json.loads(added_file.read_text(encoding="utf-8"))["churches"]
    assert len(saved) == 1 and saved[0]["id"].startswith("added-")
    church = db.get(Church, saved[0]["id"])
    assert church.source == "added"
    assert (church.name_am, church.name_en) == ("ቅዱስ ሚካኤል", "St Michael Church")
    assert (church.area_am, church.area_en) == ("ቦሌ", None)  # the user's text, by its letters
    db.refresh(suggestion)
    assert suggestion.status == "approved"


def test_approving_again_after_a_lost_connection_adds_no_second_copy(db, added_file):
    suggestion = suggest(db, latitude=8.9726, longitude=38.8987)
    short_id = str(suggestion.id)[:8]
    suggestions.approve(db, approve_args(short_id, name_en="St Michael Church"))
    # The connection dropped before "approved" was saved: it still says pending.
    suggestion.status = "pending"
    db.commit()
    suggestions.approve(db, approve_args(short_id, name_en="St. Michael Church"))

    saved = json.loads(added_file.read_text(encoding="utf-8"))["churches"]
    assert len(saved) == 1
    assert saved[0]["name_en"] == "St. Michael Church"  # the second run's fix is kept
    assert len(db.scalars(select(Church).where(Church.source == "added")).all()) == 1


def test_the_file_is_found_from_any_folder():
    assert suggestions.ADDED_FILE.is_absolute()
    assert suggestions.ADDED_FILE.exists()  # data/churches_added.json in the project


def test_no_church_without_a_known_position(db, added_file):
    suggestion = suggest(db)
    with pytest.raises(SystemExit):
        suggestions.approve(db, approve_args(str(suggestion.id)))
    assert not added_file.exists()
    db.refresh(suggestion)
    assert suggestion.status == "pending"


def test_rejecting_keeps_it_off_the_map(db, added_file):
    suggestion = suggest(db, latitude=9.0, longitude=38.7)
    suggestions.reject(db, str(suggestion.id))
    db.refresh(suggestion)
    assert suggestion.status == "rejected"
    with pytest.raises(SystemExit):  # decided once
        suggestions.approve(db, approve_args(str(suggestion.id)))


def test_an_unknown_saint_is_refused(db, added_file):
    suggestion = suggest(db, latitude=9.0, longitude=38.7)
    with pytest.raises(SystemExit):
        suggestions.approve(db, approve_args(str(suggestion.id), saint="no-such-saint"))


def test_the_list_shows_a_church_already_on_the_map_nearby(db, capsys):
    db.add(Church(id="osm-n1", source="osm", name_am="ቅዱስ ሚካኤል", country="ET",
                  latitude=9.0, longitude=38.7))
    suggest(db, latitude=9.0005, longitude=38.7)  # 55 m away
    suggestions.list_suggestions(db, everything=False)
    out = capsys.readouterr().out
    assert "already on the map 56 m away: osm-n1" in out


def test_a_position_typed_the_wrong_way_round_is_refused(db, added_file):
    suggestion = suggest(db, latitude=38.7, longitude=9.0)
    with pytest.raises(SystemExit, match="look swapped"):
        suggestions.approve(db, approve_args(str(suggestion.id)))
    assert not added_file.exists()
    db.refresh(suggestion)
    assert suggestion.status == "pending"


def test_a_church_nearby_is_found_far_from_the_equator(db):
    # At 60° N a degree east is half as long: 290 m east is 0.0052°, outside
    # a plain ±0.005° box.
    db.add(Church(id="osm-n2", source="osm", name_en="St. Mary", country="SE",
                  latitude=60.0, longitude=18.0052))
    db.flush()
    near = suggestions.churches_near(db, 60.0, 18.0)
    assert [church.id for _, church in near] == ["osm-n2"]
    assert near[0][0] == pytest.approx(0.29, abs=0.01)


def test_loading_added_churches_never_removes_one(db):
    church = {"id": "added-1", "name_am": "ቅድስት ማርያም", "country": "ET",
              "latitude": 9.0, "longitude": 38.7}
    load_added_churches(db, [church])
    assert db.get(Church, "added-1") is not None
    load_added_churches(db, [])  # an older copy of the file: nothing is lost
    assert db.get(Church, "added-1") is not None
    with pytest.raises(ValueError):
        load_added_churches(db, [church | {"id": "osm-n9"}])
