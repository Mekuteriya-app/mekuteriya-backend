"""Checks on the content files in data/ that the app depends on."""

import json
from pathlib import Path

DATA = Path(__file__).parent.parent / "data"


def _load(name: str) -> list[dict]:
    return json.loads((DATA / name).read_text(encoding="utf-8"))


def test_every_linked_holiday_has_its_book_story():
    """A holiday (not a saint's yearly feast) with a saint_id: the app shows that
    entry's story on the holiday's day in the book (its month and day here, even
    in a year when ገና is on ታኅሣሥ 28), so it must exist, in both books."""
    stories = {(s["saint_id"], s["month"], s["day"]): s for s in _load("saint_stories.json")}
    holidays = [f for f in _load("feasts.json") if not f["annual"] and f["saint_id"]]
    assert {f["id"] for f in holidays} >= {"meskel", "genna", "debre-tabor", "filseta"}
    for feast in holidays:
        story = stories.get((feast["saint_id"], feast["month"], feast["day"]))
        assert story, feast["id"]
        assert story["about_am"] and story["about_en"], feast["id"]
