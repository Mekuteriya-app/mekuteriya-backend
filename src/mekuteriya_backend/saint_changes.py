"""What an admin changes on the saints: their names and general text, their
day stories (spelling fixes, a missing sentence) and their pictures.

The saints and stories are loaded from files (data/monthly_saints.json,
data/saint_stories.json) by load_content, so every change is also kept in
text_edits, with what the text was before: that is the history, an earlier
text can be brought back, and the newest change of each field is put back on
top of every new load. A change is never lost."""

import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from mekuteriya_backend.church_changes import make_jpeg
from mekuteriya_backend.models import Saint, SaintPhoto, SaintStory, TextEdit

SAINT_FIELDS = ("name_am", "name_en", "title_am", "title_en", "about_am", "about_en")
STORY_FIELDS = ("about_am", "about_en")


def story_key(saint_id: str, month: int, day: int) -> str:
    return f"{saint_id}/{month}/{day}"


def photo_url(saint_id: str, version: int) -> str:
    return f"/saint-photos/{saint_id}.jpg?v={version}"


def _target(row: Saint | SaintStory) -> tuple[str, str, tuple[str, ...]]:
    if isinstance(row, Saint):
        return "saint", row.id, SAINT_FIELDS
    return "story", story_key(row.saint_id, row.month, row.day), STORY_FIELDS


def change(db: Session, row: Saint | SaintStory, values: dict, by: uuid.UUID) -> list[str]:
    """Saves the admin's [values] on a saint or a story, each change in the
    history; returns the fields that changed."""
    target, key, fields = _target(row)
    changed = []
    for field in fields:
        if field in values and getattr(row, field) != values[field]:
            db.add(TextEdit(target=target, key=key, field=field, before=getattr(row, field),
                            after=values[field], user_id=by))
            setattr(row, field, values[field])
            changed.append(field)
    return changed


def history(db: Session, row: Saint | SaintStory) -> list[TextEdit]:
    target, key, _ = _target(row)
    return list(db.scalars(
        select(TextEdit).where(TextEdit.target == target, TextEdit.key == key)
        .order_by(TextEdit.id.desc())
    ))


def put_back(db: Session) -> int:
    """After a load from the files: the newest admin change of each field again,
    and the pictures. Returns how many fields were put back."""
    newest: dict[tuple[str, str, str], str | None] = {}
    for edit in db.scalars(select(TextEdit).order_by(TextEdit.id)):
        newest[(edit.target, edit.key, edit.field)] = edit.after
    # Fresh from the database: the load wrote there directly, and a copy kept
    # from before would hide the change (the same value, so nothing to save).
    fresh = {"populate_existing": True}
    saints = {s.id: s for s in db.scalars(select(Saint).execution_options(**fresh))}
    stories = {
        story_key(s.saint_id, s.month, s.day): s
        for s in db.scalars(select(SaintStory).execution_options(**fresh))
    }
    count = 0
    for (target, key, field), value in newest.items():
        row = (saints if target == "saint" else stories).get(key)
        if row is not None:  # a story no longer in the file stays only in the history
            setattr(row, field, value)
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
