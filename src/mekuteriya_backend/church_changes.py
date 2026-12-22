"""What an admin changes on churches (names, position, saint, hidden, photo).
The churches table is rebuilt from the OpenStreetMap file by load_content, so
each change is also kept in church_edits / church_photos and put back on top of
every load: an admin's fix is never lost."""

import io
import uuid

from PIL import Image, ImageOps, UnidentifiedImageError
from sqlalchemy import select
from sqlalchemy.orm import Session

from mekuteriya_backend.models import Church, ChurchEdit, ChurchPhoto
from mekuteriya_backend.search_cache import forget_search_names

# The fields an admin may change, as on the church's admin page.
EDITABLE = (
    "name_am", "name_en", "area_am", "area_en", "city", "country",
    "latitude", "longitude", "dedicated_to",
)

PHOTO_MAX_BYTES = 10 * 1024 * 1024  # what the admin may upload
PHOTO_MAX_SIDE = 1600  # what is kept: sharp on a phone, about 200-400 KB
PHOTO_FORMATS = {"JPEG", "PNG", "WEBP"}
# Refuse pictures so big they'd fill the server's memory (a "decompression bomb").
Image.MAX_IMAGE_PIXELS = 50_000_000


class PhotoError(ValueError):
    """The file can't be a church photo; the message says why, for the admin."""


def photo_url(church_id: str, version: int) -> str:
    """Where the app finds the photo. The version changes with each new photo,
    so a phone never shows an old one it kept."""
    return f"/church-photos/{church_id}.jpg?v={version}"


def with_admin_changes(db: Session, rows: list[dict]) -> list[dict]:
    """[rows] (one dict per church, as load_content builds them) with the admin's
    edits, hiding and photos put back on top."""
    forget_search_names(db)  # churches are being loaded
    edits = {e.church_id: e for e in db.scalars(select(ChurchEdit))}
    photos = {cid: v for cid, v in db.execute(select(ChurchPhoto.church_id, ChurchPhoto.version))}
    for row in rows:
        edit = edits.get(row["id"])
        row.update(edit.fields if edit else {})
        row["hidden"] = bool(edit and edit.hidden)
        if row["id"] in photos:
            row["image_url"] = photo_url(row["id"], photos[row["id"]])
    return rows


def _edit(db: Session, church_id: str, by: uuid.UUID) -> ChurchEdit:
    edit = db.get(ChurchEdit, church_id)
    if edit is None:
        edit = ChurchEdit(church_id=church_id, fields={}, hidden=False)
        db.add(edit)
    edit.updated_by = by
    return edit


def change(db: Session, church: Church, values: dict, by: uuid.UUID) -> dict:
    """Saves the admin's [values] on [church]; returns only what changed."""
    forget_search_names(db)
    changed = {f: v for f, v in values.items() if f in EDITABLE and getattr(church, f) != v}
    if changed:
        for field, value in changed.items():
            setattr(church, field, value)
        edit = _edit(db, church.id, by)
        edit.fields = {**edit.fields, **changed}  # a new dict, so it is saved
    return changed


def set_hidden(db: Session, church: Church, hidden: bool, by: uuid.UUID) -> None:
    forget_search_names(db)
    church.hidden = hidden
    _edit(db, church.id, by).hidden = hidden


def make_jpeg(data: bytes) -> tuple[bytes, int, int]:
    """The uploaded picture as a clean JPEG: turned upright, at most 1600 px,
    and nothing else from the file kept (a phone photo carries where it was
    taken). Re-drawing it also drops anything hidden in the file."""
    if len(data) > PHOTO_MAX_BYTES:
        raise PhotoError("The photo is too big: at most 10 MB.")
    try:
        # Only these formats are even opened: another one (TIFF, PSD ...) is never
        # read, so a fault in its reader can't be reached through an upload.
        with Image.open(io.BytesIO(data), formats=sorted(PHOTO_FORMATS)) as picture:
            picture.load()
            upright = ImageOps.exif_transpose(picture)
    except (UnidentifiedImageError, Image.DecompressionBombError, OSError, SyntaxError) as error:
        raise PhotoError("Send a JPEG, PNG or WebP photo.") from error
    if min(upright.size) < 300:
        raise PhotoError("The photo is too small: at least 300 px on each side.")
    if upright.mode in ("RGBA", "LA", "P"):
        upright = upright.convert("RGBA")
        white = Image.new("RGB", upright.size, "white")
        white.paste(upright, mask=upright.getchannel("A"))
        upright = white
    upright = upright.convert("RGB")
    upright.thumbnail((PHOTO_MAX_SIDE, PHOTO_MAX_SIDE), Image.Resampling.LANCZOS)
    out = io.BytesIO()
    upright.save(out, "JPEG", quality=82, optimize=True, progressive=True)
    return out.getvalue(), upright.width, upright.height


def set_photo(db: Session, church: Church, data: bytes) -> ChurchPhoto:
    jpeg, width, height = make_jpeg(data)
    photo = db.get(ChurchPhoto, church.id)
    if photo is None:
        photo = ChurchPhoto(church_id=church.id, jpeg=jpeg, width=width, height=height, version=1)
        db.add(photo)
    else:
        photo.jpeg, photo.width, photo.height = jpeg, width, height
        photo.version += 1
    church.image_url = photo_url(church.id, photo.version)
    return photo


def remove_photo(db: Session, church: Church) -> None:
    photo = db.get(ChurchPhoto, church.id)
    if photo is not None:
        db.delete(photo)
    church.image_url = None


def forget(db: Session, church_id: str) -> None:
    """A church taken off for good (a wrong approval): its edits and photo too."""
    forget_search_names(db)
    for model in (ChurchEdit, ChurchPhoto):
        if (row := db.get(model, church_id)) is not None:
            db.delete(row)
