"""What an admin changes on the calendar: the saints (names, general text,
pictures), their day stories (spelling fixes, a missing sentence), the fixed
feasts (names, date, on the calendar or not) and the fasts (names, the book's
text).

These come from files (data/monthly_saints.json, data/saint_stories.json,
data/feasts.json, src/mekuteriya_backend/fasts.json), so every change is also
kept in text_edits with what was there before: that is the history, an earlier
value can be brought back, and the newest change of each field is put back on
top of every new load. A change is never lost."""

import json
import uuid
from importlib.resources import files

from sqlalchemy import select
from sqlalchemy.orm import Session

from mekuteriya_backend import ethiopian_calendar as ec
from mekuteriya_backend.church_changes import make_jpeg
from mekuteriya_backend.models import Feast, Saint, SaintPhoto, SaintStory, TextEdit

SAINT_FIELDS = ("name_am", "name_en", "title_am", "title_en", "about_am", "about_en")
STORY_FIELDS = ("about_am", "about_en")
FEAST_FIELDS = ("name_am", "name_en", "month", "day", "major", "annual", "saint_id")
FAST_FIELDS = ("name_am", "name_en", "about_am", "about_en")
_NUMBERS = {"month", "day"}
_YES_NO = {"major", "annual"}

# What the Synaxarium says about each fast (inside the package, so it ships
# with the code); the admin's changes go on top (fast_texts).
FAST_BOOK: dict[str, dict] = json.loads(
    files("mekuteriya_backend").joinpath("fasts.json").read_text(encoding="utf-8")
)


def _as_text(value: object) -> str | None:
    """A value as kept in the history (a text column)."""
    if value is None:
        return None
    if isinstance(value, bool):
        return "yes" if value else "no"
    return str(value)


def _from_text(field: str, text: str | None) -> object:
    if text is None:
        return None
    if field in _NUMBERS:
        return int(text)
    if field in _YES_NO:
        return text == "yes"
    return text


def story_key(saint_id: str, month: int, day: int) -> str:
    return f"{saint_id}/{month}/{day}"


def photo_url(saint_id: str, version: int) -> str:
    return f"/saint-photos/{saint_id}.jpg?v={version}"


Row = Saint | SaintStory | Feast


def target_of(row: Row) -> tuple[str, str, tuple[str, ...]]:
    if isinstance(row, Saint):
        return "saint", row.id, SAINT_FIELDS
    if isinstance(row, Feast):
        return "feast", row.id, FEAST_FIELDS
    return "story", story_key(row.saint_id, row.month, row.day), STORY_FIELDS


def change(db: Session, row: Row, values: dict, by: uuid.UUID) -> list[str]:
    """Saves the admin's [values] on a saint, story or feast, each change in the
    history; returns the fields that changed."""
    target, key, fields = target_of(row)
    changed = []
    for field in fields:
        if field in values and getattr(row, field) != values[field]:
            db.add(TextEdit(target=target, key=key, field=field, before=_as_text(getattr(row, field)),
                            after=_as_text(values[field]), user_id=by))
            setattr(row, field, values[field])
            changed.append(field)
    return changed


def history(db: Session, target: str, key: str) -> list[TextEdit]:
    return list(db.scalars(
        select(TextEdit).where(TextEdit.target == target, TextEdit.key == key)
        .order_by(TextEdit.id.desc())
    ))


def value_before(edit: TextEdit) -> object:
    """What the field was before [edit], as the row keeps it."""
    return _from_text(edit.field, edit.before)


def _newest(db: Session, target: str | None = None) -> dict[tuple[str, str, str], str | None]:
    query = select(TextEdit).order_by(TextEdit.id)
    if target is not None:
        query = query.where(TextEdit.target == target)
    return {(e.target, e.key, e.field): e.after for e in db.scalars(query)}


def fast_texts(db: Session) -> dict[str, dict[str, str | None]]:
    """Each fast's names and the book's text about it, with the admin's changes."""
    names = {f.id: f for f in ec.fasts(2017)}  # the names are the same every year
    texts = {
        fast_id: {
            "name_am": fast.name_am, "name_en": fast.name_en,
            "about_am": FAST_BOOK.get(fast_id, {}).get("about_am"),
            "about_en": FAST_BOOK.get(fast_id, {}).get("about_en"),
        }
        for fast_id, fast in names.items()
    }
    for (_, key, field), value in _newest(db, "fast").items():
        if key in texts:
            texts[key][field] = value
    return texts


def change_fast(db: Session, fast_id: str, values: dict, by: uuid.UUID) -> list[str]:
    now = fast_texts(db)[fast_id]
    changed = []
    for field in FAST_FIELDS:
        if field in values and now[field] != values[field]:
            db.add(TextEdit(target="fast", key=fast_id, field=field, before=now[field],
                            after=values[field], user_id=by))
            changed.append(field)
    return changed


def put_back(db: Session) -> int:
    """After a load from the files: the newest admin change of each field again
    (saints, stories, feasts), and the pictures. Returns how many fields were
    put back."""
    newest = _newest(db)
    # Fresh from the database: the load wrote there directly, and a copy kept
    # from before would hide the change (the same value, so nothing to save).
    fresh = {"populate_existing": True}
    saints = {s.id: s for s in db.scalars(select(Saint).execution_options(**fresh))}
    rows: dict[str, dict[str, Row]] = {
        "saint": saints,
        "story": {
            story_key(s.saint_id, s.month, s.day): s
            for s in db.scalars(select(SaintStory).execution_options(**fresh))
        },
        "feast": {f.id: f for f in db.scalars(select(Feast).execution_options(**fresh))},
    }
    count = 0
    for (target, key, field), value in newest.items():
        row = rows.get(target, {}).get(key)  # fasts are not rows: see fast_texts
        if row is not None:  # one no longer in the file stays only in the history
            setattr(row, field, _from_text(field, value))
            count += 1
    for saint_id, version in db.execute(select(SaintPhoto.saint_id, SaintPhoto.version)):
        if saint_id in saints:
            saints[saint_id].image_url = photo_url(saint_id, version)
    return count


def set_photo(db: Session, saint: Saint, data: bytes) -> SaintPhoto:
    jpeg, width, height = make_jpeg(data)
    photo = db.get(SaintPhoto, saint.id)
    if photo is None:
        photo = SaintPhoto(saint_id=saint.id, jpeg=jpeg, width=width, height=height, version=1)
        db.add(photo)
    else:
        photo.jpeg, photo.width, photo.height = jpeg, width, height
        photo.version += 1
    saint.image_url = photo_url(saint.id, photo.version)
    return photo


def remove_photo(db: Session, saint: Saint) -> None:
    photo = db.get(SaintPhoto, saint.id)
    if photo is not None:
        db.delete(photo)
    saint.image_url = None
