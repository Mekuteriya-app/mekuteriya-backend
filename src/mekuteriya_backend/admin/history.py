"""The history of the calendar's texts (saints, day stories, feasts, fasts):
each page lists its changes, and any of them can be undone ("bring back")."""

from typing import Annotated

from fastapi import APIRouter, Depends, Form, HTTPException, Path, Request, status
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from mekuteriya_backend.admin.routes import templates
from mekuteriya_backend.admin.security import (
    Admin,
    check_csrf,
    check_origin,
    confirm_change,
    current_admin,
    log,
)
from mekuteriya_backend.calendar_changes import Row, change, change_fast, history, value_before
from mekuteriya_backend.database import get_db
from mekuteriya_backend.models import Feast, Saint, SaintStory, TextEdit, User

router = APIRouter(prefix="/admin/changes", include_in_schema=False)

FIELD_LABELS = {
    "name_am": "Amharic name", "name_en": "English name",
    "title_am": "Amharic title", "title_en": "English title",
    "about_am": "Amharic text", "about_en": "English text",
    "month": "Month", "day": "Day", "major": "Shown on the calendar",
    "annual": "A saint's yearly feast (star)", "saint_id": "Saint",
}


def changes(db: Session, target: str, key: str) -> list[tuple[TextEdit, str | None]]:
    """Newest first, each with the email of the admin who made it."""
    edits = history(db, target, key)
    ids = {e.user_id for e in edits if e.user_id}
    emails = dict(db.execute(select(User.id, User.email).where(User.id.in_(ids))).all()) if ids else {}
    return [(edit, emails.get(edit.user_id)) for edit in edits]


def page_of(target: str, key: str) -> str:
    """The admin page where this text is edited."""
    if target == "story":
        saint_id, month, day = key.rsplit("/", 2)
        return f"/admin/saints/{saint_id}/stories/{month}/{day}"
    return {"saint": "/admin/saints/", "feast": "/admin/feasts/", "fast": "/admin/fasts/"}[target] + key


def _row(db: Session, edit: TextEdit) -> Row | None:
    if edit.target == "saint":
        return db.get(Saint, edit.key)
    if edit.target == "feast":
        return db.get(Feast, edit.key)
    if edit.target == "story":
        saint_id, month, day = edit.key.rsplit("/", 2)
        return db.get(SaintStory, (saint_id, int(month), int(day)))
    return None


def _message(request: Request, admin: Admin, text: str, back: str, code: int) -> Response:
    return templates.TemplateResponse(
        request, "message.html", {"admin": admin, "page": "saints", "text": text, "back": back}, code
    )


def _feast_problem(db: Session, feast: Feast, edit: TextEdit) -> str | None:
    """What would be wrong with [feast] if only [edit] were undone, by the same
    rules as the feast form: a month brought back without its day can make a
    day that is not in the calendar (ጳጉሜን 30), and a feast would then vanish."""
    from mekuteriya_backend.admin.calendar_pages import _checked  # it imports this module

    form = {
        "name_am": feast.name_am or "", "name_en": feast.name_en or "",
        "month": str(feast.month), "day": str(feast.day),
        "major": feast.major, "annual": feast.annual, "saint_id": feast.saint_id or "",
    }
    before = value_before(edit)
    form[edit.field] = before if isinstance(before, bool) else ("" if before is None else str(before))
    checked = _checked(db, form, feast)
    return checked if isinstance(checked, str) else None


@router.post("/{edit_id}/undo", response_class=HTMLResponse)
def bring_back(
    request: Request,
    edit_id: Annotated[int, Path(ge=1)],
    csrf: str = Form(),
    password: str | None = Form(None),
    admin: Admin = Depends(current_admin),
    db: Session = Depends(get_db),
) -> Response:
    """The field as it was before this change (itself kept as a new change)."""
    check_origin(request)
    check_csrf(admin, csrf)
    edit = db.get(TextEdit, edit_id)
    if edit is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No such change.")
    back = page_of(edit.target, edit.key)
    if problem := confirm_change(db, admin, password):
        return _message(request, admin, problem, back, status.HTTP_403_FORBIDDEN)
    if edit.target == "fast":
        changed = change_fast(db, edit.key, {edit.field: edit.before}, admin.user.id)
    else:
        row = _row(db, edit)
        if row is None:
            return _message(request, admin, "This is no longer in the app.", "/admin/saints",
                            status.HTTP_404_NOT_FOUND)
        if edit.field in ("name_am", "name_en") and edit.before is None:
            other = "name_en" if edit.field == "name_am" else "name_am"
            if not getattr(row, other):
                return _message(request, admin, "It would have no name left.", back, status.HTTP_409_CONFLICT)
        if isinstance(row, Feast) and (problem := _feast_problem(db, row, edit)):
            return _message(request, admin, f"It can't be brought back alone: {problem}", back,
                            status.HTTP_409_CONFLICT)
        changed = change(db, row, {edit.field: value_before(edit)}, admin.user.id)
    if changed:
        log(db, admin.user, "undo-change", f"{edit.target} {edit.key}: {edit.field} as before change {edit.id}")
    db.commit()
    return RedirectResponse(f"{back}?done={'undone' if changed else 'nothing'}", status.HTTP_303_SEE_OTHER)
