"""Saints: correct a saint's names and general text, a day story (a spelling
mistake, a sentence the reading missed), add a picture. Every change is kept
with what was there before, so an earlier text can be brought back.

Book texts are never translated or shortened (the project's rule): fix what
the book says, don't rewrite it."""

from typing import Annotated

from fastapi import APIRouter, Depends, File, Form, HTTPException, Path, Request, UploadFile, status
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from mekuteriya_backend.admin.routes import templates
from mekuteriya_backend.admin.security import (
    Admin,
    check_csrf,
    check_origin,
    confirm_change,
    current_admin,
    log,
    needs_password,
)
from mekuteriya_backend.church_changes import PHOTO_MAX_BYTES, PhotoError
from mekuteriya_backend.database import get_db
from mekuteriya_backend.models import Saint, SaintPhoto, SaintStory, TextEdit, User
from mekuteriya_backend.saint_changes import (
    SAINT_FIELDS,
    STORY_FIELDS,
    change,
    history,
    remove_photo,
    set_photo,
    story_key,
)
from mekuteriya_backend.synaxarium_am import MONTH_NAMES

router = APIRouter(prefix="/admin/saints", include_in_schema=False)

SaintId = Annotated[str, Path(pattern=r"^[a-z0-9-]+$", max_length=80)]
Month = Annotated[int, Path(ge=1, le=13)]
Day = Annotated[int, Path(ge=1, le=30)]
NAME_MAX = 200
TITLE_MAX = 300
TEXT_MAX = 60_000  # the longest story in the book is about 22,000 letters
FIELD_LABELS = {
    "name_am": "Amharic name", "name_en": "English name",
    "title_am": "Amharic title", "title_en": "English title",
    "about_am": "Amharic text", "about_en": "English text",
}
DONE = {
    "saved": "Saved. The app shows the change.",
    "nothing": "Nothing was different, so nothing changed.",
    "undone": "The earlier text is back. The app shows it.",
    "photo": "Picture saved. The app shows it.",
    "photo-removed": "Picture removed. The app shows the cross again.",
}


def _clean(text: str) -> str | None:
    """As typed, with Windows line ends made plain and the ends trimmed."""
    return text.replace("\r\n", "\n").replace("\r", "\n").strip() or None


def _saint(db: Session, saint_id: str) -> Saint:
    saint = db.get(Saint, saint_id)
    if saint is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No such saint.")
    return saint


def _story(db: Session, saint_id: str, month: int, day: int) -> SaintStory:
    story = db.get(SaintStory, (saint_id, month, day))
    if story is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No such story.")
    return story


def _when(month: int, day: int) -> str:
    return f"{MONTH_NAMES[month - 1]} {day}"


def _changes(db: Session, row: Saint | SaintStory) -> list[tuple[TextEdit, str | None]]:
    edits = history(db, row)
    emails = dict(db.execute(select(User.id, User.email).where(User.id.in_({e.user_id for e in edits}))).all())
    return [(edit, emails.get(edit.user_id)) for edit in edits]


@router.get("", response_class=HTMLResponse)
def saints(
    request: Request, admin: Admin = Depends(current_admin), db: Session = Depends(get_db)
) -> Response:
    stories = dict(db.execute(select(SaintStory.saint_id, func.count()).group_by(SaintStory.saint_id)).all())
    changed = set(db.scalars(select(TextEdit.key).where(TextEdit.target == "saint")))
    rows = db.scalars(
        select(Saint).order_by(Saint.monthly_day.nulls_last(), Saint.name_en, Saint.id)
    ).all()
    return templates.TemplateResponse(
        request,
        "saints.html",
        {"admin": admin, "page": "saints", "rows": rows, "stories": stories, "changed": changed},
    )


def _saint_page(request: Request, db: Session, admin: Admin, saint: Saint, form: dict | None = None,
                error: str | None = None, code: int = status.HTTP_200_OK, done: str | None = None) -> Response:
    stories = db.scalars(
        select(SaintStory).where(SaintStory.saint_id == saint.id)
        .order_by(SaintStory.month, SaintStory.day)
    ).all()
    changed = set(db.scalars(select(TextEdit.key).where(TextEdit.target == "story")))
    return templates.TemplateResponse(
        request,
        "saint.html",
        {
            "admin": admin, "page": "saints", "saint": saint,
            "form": form or {f: getattr(saint, f) or "" for f in SAINT_FIELDS},
            "stories": [(s, _when(s.month, s.day), story_key(s.saint_id, s.month, s.day) in changed)
                        for s in stories],
            "photo": db.get(SaintPhoto, saint.id), "changes": _changes(db, saint),
            "labels": FIELD_LABELS, "error": error, "done": DONE.get(done or ""),
            "needs_password": needs_password(admin), "max_mb": PHOTO_MAX_BYTES // (1024 * 1024),
            "undo_to": f"/admin/saints/{saint.id}",
        },
        code,
    )


@router.get("/{saint_id}", response_class=HTMLResponse)
def saint_page(
    request: Request, saint_id: SaintId, done: str | None = None,
    admin: Admin = Depends(current_admin), db: Session = Depends(get_db),
) -> Response:
    return _saint_page(request, db, admin, _saint(db, saint_id), done=done)


@router.post("/{saint_id}", response_class=HTMLResponse)
def save_saint(
    request: Request,
    saint_id: SaintId,
    csrf: str = Form(),
    password: str | None = Form(None),
    name_am: str = Form(""), name_en: str = Form(""),
    title_am: str = Form(""), title_en: str = Form(""),
    about_am: str = Form(""), about_en: str = Form(""),
    admin: Admin = Depends(current_admin),
    db: Session = Depends(get_db),
) -> Response:
    check_origin(request)
    check_csrf(admin, csrf)
    saint = _saint(db, saint_id)
    form = {"name_am": name_am, "name_en": name_en, "title_am": title_am, "title_en": title_en,
            "about_am": about_am, "about_en": about_en}
    values = {f: _clean(v) for f, v in form.items()}
    problem = None
    if not (values["name_am"] or values["name_en"]):
        problem = "Give the saint a name, in Amharic or English."
    elif any(len(values[f] or "") > NAME_MAX for f in ("name_am", "name_en")):
        problem = f"A name can have at most {NAME_MAX} letters."
    elif any(len(values[f] or "") > TITLE_MAX for f in ("title_am", "title_en")):
        problem = f"A title can have at most {TITLE_MAX} letters."
    elif any(len(values[f] or "") > TEXT_MAX for f in ("about_am", "about_en")):
        problem = f"A text can have at most {TEXT_MAX:,} letters."
    if problem:
        return _saint_page(request, db, admin, saint, form, problem, status.HTTP_422_UNPROCESSABLE_CONTENT)
    if problem := confirm_change(db, admin, password):
        return _saint_page(request, db, admin, saint, form, problem, status.HTTP_403_FORBIDDEN)
    changed = change(db, saint, values, admin.user.id)
    if changed:
        log(db, admin.user, "edit-saint", f"{saint_id}: {', '.join(changed)}")
    db.commit()
    return RedirectResponse(f"/admin/saints/{saint_id}?done={'saved' if changed else 'nothing'}",
                            status.HTTP_303_SEE_OTHER)


def _story_page(request: Request, db: Session, admin: Admin, story: SaintStory, form: dict | None = None,
                error: str | None = None, code: int = status.HTTP_200_OK, done: str | None = None) -> Response:
    return templates.TemplateResponse(
        request,
        "saint_story.html",
        {
            "admin": admin, "page": "saints", "story": story, "saint": db.get(Saint, story.saint_id),
            "when": _when(story.month, story.day),
            "form": form or {f: getattr(story, f) or "" for f in STORY_FIELDS},
            "changes": _changes(db, story), "labels": FIELD_LABELS, "error": error,
            "done": DONE.get(done or ""), "needs_password": needs_password(admin),
            "undo_to": f"/admin/saints/{story.saint_id}/stories/{story.month}/{story.day}",
        },
        code,
    )


@router.get("/{saint_id}/stories/{month}/{day}", response_class=HTMLResponse)
def story_page(
    request: Request, saint_id: SaintId, month: Month, day: Day, done: str | None = None,
    admin: Admin = Depends(current_admin), db: Session = Depends(get_db),
) -> Response:
    return _story_page(request, db, admin, _story(db, saint_id, month, day), done=done)


@router.post("/{saint_id}/stories/{month}/{day}", response_class=HTMLResponse)
def save_story(
    request: Request,
    saint_id: SaintId,
    month: Month,
    day: Day,
    csrf: str = Form(),
    password: str | None = Form(None),
    about_am: str = Form(""),
    about_en: str = Form(""),
    admin: Admin = Depends(current_admin),
    db: Session = Depends(get_db),
) -> Response:
    check_origin(request)
    check_csrf(admin, csrf)
    story = _story(db, saint_id, month, day)
    form = {"about_am": about_am, "about_en": about_en}
    values = {f: _clean(v) for f, v in form.items()}
    if any(len(v or "") > TEXT_MAX for v in values.values()):
        return _story_page(request, db, admin, story, form, f"A text can have at most {TEXT_MAX:,} letters.",
                           status.HTTP_422_UNPROCESSABLE_CONTENT)
    if problem := confirm_change(db, admin, password):
        return _story_page(request, db, admin, story, form, problem, status.HTTP_403_FORBIDDEN)
    changed = change(db, story, values, admin.user.id)
    if changed:
        log(db, admin.user, "edit-story", f"{story_key(saint_id, month, day)}: {', '.join(changed)}")
    db.commit()
    url = f"/admin/saints/{saint_id}/stories/{month}/{day}"
    return RedirectResponse(f"{url}?done={'saved' if changed else 'nothing'}", status.HTTP_303_SEE_OTHER)


@router.post("/changes/{edit_id}/undo", response_class=HTMLResponse)
def bring_back(
    request: Request,
    edit_id: Annotated[int, Path(ge=1)],
    csrf: str = Form(),
    password: str | None = Form(None),
    admin: Admin = Depends(current_admin),
    db: Session = Depends(get_db),
) -> Response:
    """The text as it was before this change (itself kept as a new change)."""
    check_origin(request)
    check_csrf(admin, csrf)
    edit = db.get(TextEdit, edit_id)
    if edit is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No such change.")
    if edit.target == "saint":
        row: Saint | SaintStory = _saint(db, edit.key)
        url = f"/admin/saints/{edit.key}"
    else:
        saint_id, month, day = edit.key.rsplit("/", 2)
        row = _story(db, saint_id, int(month), int(day))
        url = f"/admin/saints/{saint_id}/stories/{month}/{day}"
    if problem := confirm_change(db, admin, password):
        if isinstance(row, Saint):
            return _saint_page(request, db, admin, row, None, problem, status.HTTP_403_FORBIDDEN)
        return _story_page(request, db, admin, row, None, problem, status.HTTP_403_FORBIDDEN)
    if isinstance(row, Saint) and edit.field in ("name_am", "name_en"):
        other = "name_en" if edit.field == "name_am" else "name_am"
        if not edit.before and not getattr(row, other):
            return _saint_page(request, db, admin, row, None, "The saint would have no name left.",
                               status.HTTP_409_CONFLICT)
    changed = change(db, row, {edit.field: edit.before}, admin.user.id)
    if changed:
        log(db, admin.user, "undo-text-edit", f"{edit.key}: {edit.field} as before change {edit.id}")
    db.commit()
    return RedirectResponse(f"{url}?done={'undone' if changed else 'nothing'}", status.HTTP_303_SEE_OTHER)


@router.post("/{saint_id}/photo", response_class=HTMLResponse)
def upload_photo(
    request: Request,
    saint_id: SaintId,
    photo: UploadFile = File(),
    csrf: str = Form(),
    password: str | None = Form(None),
    admin: Admin = Depends(current_admin),
    db: Session = Depends(get_db),
) -> Response:
    check_origin(request)
    check_csrf(admin, csrf)
    saint = _saint(db, saint_id)
    if problem := confirm_change(db, admin, password):
        return _saint_page(request, db, admin, saint, None, problem, status.HTTP_403_FORBIDDEN)
    try:
        saved = set_photo(db, saint, photo.file.read(PHOTO_MAX_BYTES + 1))
    except PhotoError as error:
        return _saint_page(request, db, admin, saint, None, str(error), status.HTTP_422_UNPROCESSABLE_CONTENT)
    log(db, admin.user, "saint-photo", f"{saint_id} {saved.width}x{saved.height}")
    db.commit()
    return RedirectResponse(f"/admin/saints/{saint_id}?done=photo", status.HTTP_303_SEE_OTHER)


@router.post("/{saint_id}/photo/remove", response_class=HTMLResponse)
def delete_photo(
    request: Request, saint_id: SaintId, csrf: str = Form(), password: str | None = Form(None),
    admin: Admin = Depends(current_admin), db: Session = Depends(get_db),
) -> Response:
    check_origin(request)
    check_csrf(admin, csrf)
    saint = _saint(db, saint_id)
    if problem := confirm_change(db, admin, password):
        return _saint_page(request, db, admin, saint, None, problem, status.HTTP_403_FORBIDDEN)
    remove_photo(db, saint)
    log(db, admin.user, "remove-saint-photo", saint_id)
    db.commit()
    return RedirectResponse(f"/admin/saints/{saint_id}?done=photo-removed", status.HTTP_303_SEE_OTHER)
