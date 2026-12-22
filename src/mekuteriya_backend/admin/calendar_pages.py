"""Feasts and fasts, beside the saints in the Calendar tab.

Feasts (data/feasts.json): correct a name or date, show it on the calendar or
not, mark a saint's yearly feast, or add one. The book's feasts can't be
deleted (only taken off the calendar); the admin's own can.
Fasts: their dates follow the church's rules (counted from Fasika, see
ethiopian_calendar), so only their names and the book's text can be changed."""

import uuid
from datetime import date
from typing import Annotated

from fastapi import APIRouter, Depends, Form, HTTPException, Path, Request, status
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from mekuteriya_backend import ethiopian_calendar as ec
from mekuteriya_backend.admin.church_form import saints
from mekuteriya_backend.admin.history import FIELD_LABELS, changes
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
from mekuteriya_backend.calendar_changes import change, change_fast, fast_texts
from mekuteriya_backend.database import get_db
from mekuteriya_backend.models import Feast, Saint, TextEdit
from mekuteriya_backend.synaxarium_am import MONTH_NAMES

router = APIRouter(prefix="/admin", include_in_schema=False)

FeastId = Annotated[str, Path(pattern=r"^[a-z0-9-]+$", max_length=80)]
FastId = Annotated[str, Path(pattern=r"^[a-z-]+$", max_length=40)]
GENNA = "genna"  # its day is counted (ታኅሣሥ 28 or 29): the date can't be changed
TEXT_MAX = 60_000
DONE = {
    "added": "Added. The app shows it.",
    "saved": "Saved. The app shows the change.",
    "nothing": "Nothing was different, so nothing changed.",
    "undone": "The earlier value is back. The app shows it.",
    "deleted": "Deleted. The app no longer shows it.",
}


def this_year() -> int:
    return ec.EthiopianDate.from_gregorian(date.today()).year


def _when(month: int, day: int) -> str:
    return f"{MONTH_NAMES[month - 1]} {day}"


def _clean(text: str) -> str | None:
    return text.replace("\r\n", "\n").replace("\r", "\n").strip() or None


def _feast(db: Session, feast_id: str) -> Feast:
    feast = db.get(Feast, feast_id)
    if feast is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No such feast.")
    return feast


# ---------- feasts ----------


@router.get("/feasts", response_class=HTMLResponse)
def feasts(
    request: Request, done: str | None = None,
    admin: Admin = Depends(current_admin), db: Session = Depends(get_db),
) -> Response:
    year = this_year()
    easter = ec.fasika(year)
    rows = db.scalars(select(Feast).order_by(Feast.month, Feast.day, Feast.id)).all()
    changed = set(db.scalars(select(TextEdit.key).where(TextEdit.target == "feast")))
    return templates.TemplateResponse(
        request,
        "feasts.html",
        {
            "admin": admin, "page": "feasts", "year": year, "done": DONE.get(done or ""),
            "rows": [(f, _when(f.month, f.day), f.id in changed) for f in rows],
            "movable": [(m, easter.plus(m.days_from_fasika)) for m in ec.MOVABLE_FEASTS],
            "month_names": MONTH_NAMES,
        },
    )


def _form_of(feast: Feast | None) -> dict:
    if feast is None:
        return {"name_am": "", "name_en": "", "month": "", "day": "", "major": True, "annual": False,
                "saint_id": ""}
    return {"name_am": feast.name_am or "", "name_en": feast.name_en or "", "month": str(feast.month),
            "day": str(feast.day), "major": feast.major, "annual": feast.annual, "saint_id": feast.saint_id or ""}


def _feast_page(request: Request, db: Session, admin: Admin, feast: Feast | None, form: dict | None = None,
                error: str | None = None, code: int = status.HTTP_200_OK, done: str | None = None) -> Response:
    return templates.TemplateResponse(
        request,
        "feast.html",
        {
            "admin": admin, "page": "feasts", "feast": feast, "form": form or _form_of(feast),
            "saints": saints(db), "month_names": MONTH_NAMES, "error": error, "done": DONE.get(done or ""),
            "changes": changes(db, "feast", feast.id) if feast else [], "labels": FIELD_LABELS,
            "needs_password": needs_password(admin), "date_fixed": feast is not None and feast.id == GENNA,
            "when": _when(feast.month, feast.day) if feast else None,
        },
        code,
    )


def _checked(db: Session, form: dict, feast: Feast | None) -> dict | str:
    """The feast's values, or what is wrong, in words for the admin."""
    values: dict = {
        "name_am": _clean(form["name_am"]), "name_en": _clean(form["name_en"]),
        "major": form["major"], "annual": form["annual"], "saint_id": form["saint_id"] or None,
    }
    if not (values["name_am"] or values["name_en"]):
        return "Give the feast a name, in Amharic or English."
    if any(len(values[f] or "") > 200 for f in ("name_am", "name_en")):
        return "A name can have at most 200 letters."
    if values["saint_id"] and db.get(Saint, values["saint_id"]) is None:
        return "Choose the saint from the list."
    if values["annual"] and not values["saint_id"]:
        return "A saint's yearly feast needs its saint: choose one from the list."
    if feast is not None and feast.id == GENNA:
        return values  # ገና's day is counted, not chosen
    try:
        month, day = int(form["month"]), int(form["day"])
    except ValueError:
        return "Choose the month and give the day as a number."
    if not 1 <= month <= 13 or not 1 <= day <= 30 or (month == 13 and day > 6):
        return "That day is not in the Ethiopian calendar (ጳጉሜን has at most 6 days)."
    return values | {"month": month, "day": day}


def _form(name_am: str, name_en: str, month: str, day: str, major: str | None, annual: str | None,
          saint_id: str) -> dict:
    return {"name_am": name_am, "name_en": name_en, "month": month.strip(), "day": day.strip(),
            "major": major is not None, "annual": annual is not None, "saint_id": saint_id.strip()}


@router.get("/feasts/new", response_class=HTMLResponse)
def new_feast(request: Request, admin: Admin = Depends(current_admin), db: Session = Depends(get_db)) -> Response:
    return _feast_page(request, db, admin, None)


@router.post("/feasts/new", response_class=HTMLResponse)
def add_feast(
    request: Request,
    csrf: str = Form(), password: str | None = Form(None),
    name_am: str = Form(""), name_en: str = Form(""), month: str = Form(""), day: str = Form(""),
    major: str | None = Form(None), annual: str | None = Form(None), saint_id: str = Form(""),
    admin: Admin = Depends(current_admin), db: Session = Depends(get_db),
) -> Response:
    check_origin(request)
    check_csrf(admin, csrf)
    form = _form(name_am, name_en, month, day, major, annual, saint_id)
    values = _checked(db, form, None)
    if isinstance(values, str):
        return _feast_page(request, db, admin, None, form, values, status.HTTP_422_UNPROCESSABLE_CONTENT)
    if problem := confirm_change(db, admin, password):
        return _feast_page(request, db, admin, None, form, problem, status.HTTP_403_FORBIDDEN)
    feast_id = f"added-{uuid.uuid4().hex[:12]}"
    db.add(Feast(id=feast_id, position=None, **values))
    log(db, admin.user, "add-feast", f"{feast_id} {values['name_am'] or values['name_en']}")
    db.commit()
    return RedirectResponse(f"/admin/feasts/{feast_id}?done=added", status.HTTP_303_SEE_OTHER)


@router.get("/feasts/{feast_id}", response_class=HTMLResponse)
def feast_page(
    request: Request, feast_id: FeastId, done: str | None = None,
    admin: Admin = Depends(current_admin), db: Session = Depends(get_db),
) -> Response:
    return _feast_page(request, db, admin, _feast(db, feast_id), done=done)


@router.post("/feasts/{feast_id}", response_class=HTMLResponse)
def save_feast(
    request: Request, feast_id: FeastId,
    csrf: str = Form(), password: str | None = Form(None),
    name_am: str = Form(""), name_en: str = Form(""), month: str = Form(""), day: str = Form(""),
    major: str | None = Form(None), annual: str | None = Form(None), saint_id: str = Form(""),
    admin: Admin = Depends(current_admin), db: Session = Depends(get_db),
) -> Response:
    check_origin(request)
    check_csrf(admin, csrf)
    feast = _feast(db, feast_id)
    form = _form(name_am, name_en, month, day, major, annual, saint_id)
    values = _checked(db, form, feast)
    if isinstance(values, str):
        return _feast_page(request, db, admin, feast, form, values, status.HTTP_422_UNPROCESSABLE_CONTENT)
    if problem := confirm_change(db, admin, password):
        return _feast_page(request, db, admin, feast, form, problem, status.HTTP_403_FORBIDDEN)
    changed = change(db, feast, values, admin.user.id)
    if changed:
        log(db, admin.user, "edit-feast", f"{feast_id}: {', '.join(changed)}")
    db.commit()
    return RedirectResponse(f"/admin/feasts/{feast_id}?done={'saved' if changed else 'nothing'}",
                            status.HTTP_303_SEE_OTHER)


@router.post("/feasts/{feast_id}/delete", response_class=HTMLResponse)
def delete_feast(
    request: Request, feast_id: FeastId, csrf: str = Form(), password: str | None = Form(None),
    admin: Admin = Depends(current_admin), db: Session = Depends(get_db),
) -> Response:
    check_origin(request)
    check_csrf(admin, csrf)
    feast = _feast(db, feast_id)
    if not feast.id.startswith("added-"):
        return _feast_page(request, db, admin, feast, None,
                           "A feast from the book can't be deleted: untick “Shown on the calendar” instead.",
                           status.HTTP_409_CONFLICT)
    if problem := confirm_change(db, admin, password):
        return _feast_page(request, db, admin, feast, None, problem, status.HTTP_403_FORBIDDEN)
    db.delete(feast)
    log(db, admin.user, "delete-feast", f"{feast_id} {feast.name_am or feast.name_en}")
    db.commit()
    return RedirectResponse("/admin/feasts?done=deleted", status.HTTP_303_SEE_OTHER)


# ---------- fasts ----------


def _fast_or_404(fast_id: str) -> ec.Fast:
    fast = next((f for f in ec.fasts(this_year()) if f.id == fast_id), None)
    if fast is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No such fast.")
    return fast


@router.get("/fasts", response_class=HTMLResponse)
def fasts(request: Request, admin: Admin = Depends(current_admin), db: Session = Depends(get_db)) -> Response:
    year = this_year()
    texts = fast_texts(db)
    changed = set(db.scalars(select(TextEdit.key).where(TextEdit.target == "fast")))
    return templates.TemplateResponse(
        request,
        "fasts.html",
        {
            "admin": admin, "page": "fasts", "year": year,
            "rows": [(f, texts[f.id], _when(f.start.month, f.start.day), _when(f.end.month, f.end.day),
                      f.id in changed) for f in ec.fasts(year)],
        },
    )


def _fast_page(request: Request, db: Session, admin: Admin, fast: ec.Fast, form: dict | None = None,
               error: str | None = None, code: int = status.HTTP_200_OK, done: str | None = None) -> Response:
    texts = fast_texts(db)[fast.id]
    return templates.TemplateResponse(
        request,
        "fast.html",
        {
            "admin": admin, "page": "fasts", "fast": fast, "year": this_year(),
            "start": _when(fast.start.month, fast.start.day), "end": _when(fast.end.month, fast.end.day),
            "form": form or {f: v or "" for f, v in texts.items()}, "error": error,
            "done": DONE.get(done or ""), "changes": changes(db, "fast", fast.id), "labels": FIELD_LABELS,
            "needs_password": needs_password(admin),
        },
        code,
    )


@router.get("/fasts/{fast_id}", response_class=HTMLResponse)
def fast_page(
    request: Request, fast_id: FastId, done: str | None = None,
    admin: Admin = Depends(current_admin), db: Session = Depends(get_db),
) -> Response:
    return _fast_page(request, db, admin, _fast_or_404(fast_id), done=done)


@router.post("/fasts/{fast_id}", response_class=HTMLResponse)
def save_fast(
    request: Request, fast_id: FastId,
    csrf: str = Form(), password: str | None = Form(None),
    name_am: str = Form(""), name_en: str = Form(""), about_am: str = Form(""), about_en: str = Form(""),
    admin: Admin = Depends(current_admin), db: Session = Depends(get_db),
) -> Response:
    check_origin(request)
    check_csrf(admin, csrf)
    fast = _fast_or_404(fast_id)
    form = {"name_am": name_am, "name_en": name_en, "about_am": about_am, "about_en": about_en}
    values = {f: _clean(v) for f, v in form.items()}
    problem = None
    if not values["name_am"] or not values["name_en"]:
        problem = "A fast needs its name in both Amharic and English."
    elif any(len(values[f] or "") > 200 for f in ("name_am", "name_en")):
        problem = "A name can have at most 200 letters."
    elif any(len(values[f] or "") > TEXT_MAX for f in ("about_am", "about_en")):
        problem = f"A text can have at most {TEXT_MAX:,} letters."
    if problem:
        return _fast_page(request, db, admin, fast, form, problem, status.HTTP_422_UNPROCESSABLE_CONTENT)
    if problem := confirm_change(db, admin, password):
        return _fast_page(request, db, admin, fast, form, problem, status.HTTP_403_FORBIDDEN)
    changed = change_fast(db, fast_id, values, admin.user.id)
    if changed:
        log(db, admin.user, "edit-fast", f"{fast_id}: {', '.join(changed)}")
    db.commit()
    return RedirectResponse(f"/admin/fasts/{fast_id}?done={'saved' if changed else 'nothing'}",
                            status.HTTP_303_SEE_OTHER)
