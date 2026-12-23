"""Checks on the content files in data/ that the app depends on."""

import json
import re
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


def test_every_candle_day_has_its_purple_dot_on_the_calendar():
    """A saint's story on a day puts a candle on its entry in the day's list; the
    calendar marks that day with the saint's yearly feast (annual, the purple saint dot),
    or the day's holiday is that same saint's feast (መስቀል, ግዝረት, ገና...)."""
    marked = {(f["month"], f["day"], f["saint_id"]) for f in _load("feasts.json")}
    missing = [
        (s["month"], s["day"], s["saint_id"])
        for s in _load("saint_stories.json")
        if (s["month"], s["day"], s["saint_id"]) not in marked
    ]
    assert missing == []


def test_feast_ids_are_unique():
    ids = [f["id"] for f in _load("feasts.json")]
    assert len(ids) == len(set(ids))


# "About" is short: the whole story is shown on the saint's own day.
SHORT_ABOUT = {"am": 1000, "en": 1600}


def _sentences(text: str, lang: str) -> list[str]:
    pattern = r"(?<=።)\s*" if lang == "am" else r"(?<=[.!?”])\s+(?=[A-Z“‘(\[])"
    return [part for paragraph in text.split("\n\n") for part in re.split(pattern, paragraph) if part]


def test_each_saints_about_is_short_and_copied_from_its_book_stories():
    """Every sentence of a saint's About is in one of its stories in that
    language's book (data/saint_stories.json): chosen, never written by us or
    translated. A long book sentence may end early (its last mark is ours). A saint with no story text there in that language (its About
    comes from a feast entry in the database) is checked by the API tests."""
    texts: dict[tuple[str, str], list[str]] = {}
    for story in _load("saint_stories.json"):
        for lang in ("am", "en"):
            if story[f"about_{lang}"]:
                texts.setdefault((story["saint_id"], lang), []).append(story[f"about_{lang}"])
    monthly = [s for s in _load("monthly_saints.json") if s.get("monthly_day")]
    assert len(monthly) == 30
    assert all(s.get("about_am") or s.get("about_en") for s in monthly)
    for saint in _load("monthly_saints.json"):
        for lang in ("am", "en"):
            about = saint.get(f"about_{lang}")
            if not about:
                continue
            assert len(about) <= SHORT_ABOUT[lang], (saint["id"], lang)
            if (saint["id"], lang) not in texts:
                continue
            for sentence in _sentences(about, lang):
                words = sentence.rstrip("።.”")
                assert any(words in t for t in texts[saint["id"], lang]), (saint["id"], lang, sentence)


# Amharic-only entries are numbered 1000, 1001 … in the order of their
# "--- new" lines, so a story's position there is a link into the month file:
# a new line above the entry would move the story onto another one.
AMHARIC_ONLY_STORIES = {
    ("habte-mariam", 3, 26): "ሀብተ ማርያም",
    ("tekle-haymanot", 4, 24): "ተክለ ሃይማኖት",
    ("medhane-alem", 6, 27): "ስቅለቱ",
    ("gebre-menfes-kidus", 7, 5): "ገብረ መንፈስ ቅዱስ",
    ("selassie", 11, 7): "ሦስቱ አካላት",
}


def test_each_amharic_only_story_points_at_its_own_entry():
    from mekuteriya_backend.synaxarium_am import read_review_file

    days = {
        (day.month, day.day): day
        for path in sorted((DATA / "synaxarium_am").glob("*.txt"))
        for day in read_review_file(path)
    }
    stories = [s for s in _load("saint_stories.json") if s["position"] >= 1000]
    assert {(s["saint_id"], s["month"], s["day"]) for s in stories} == set(AMHARIC_ONLY_STORIES)
    for story in stories:
        key = (story["saint_id"], story["month"], story["day"])
        names = [
            e.name for e in days[(story["month"], story["day"])].entries
            if e.position == story["position"]
        ]
        assert len(names) == 1 and AMHARIC_ONLY_STORIES[key] in names[0], (key, names)


def test_every_church_fix_names_a_church_in_the_list():
    """A fix for an id that is gone (renamed or merged by a new map download)
    does nothing: a hidden copy would show again. Fail here, not on Render."""
    churches = {c["id"] for c in _load("churches.json")["churches"]}
    overrides = json.loads((DATA / "church_overrides.json").read_text(encoding="utf-8"))
    assert set(overrides) - churches == set()
