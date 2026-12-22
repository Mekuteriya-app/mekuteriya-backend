"""Church suggestions from the app: read them, then approve (the church goes on
the map at once) or reject. Before approving, check it really is an Ethiopian
(or Eritrean) Orthodox Tewahedo church, and where it is: never guess.

A decision can be changed: a rejected one approved after all, an approved
church corrected, or rejected (it then leaves the map)."""

import re
import uuid
from datetime import UTC, datetime
from typing import Literal

from fastapi import APIRouter, Depends, Form, HTTPException, Query, Request, status
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator
from sqlalchemy import case, delete, select
from sqlalchemy.dialects.postgresql import insert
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
from mekuteriya_backend.database import get_db
from mekuteriya_backend.load_content import CHURCH_FIELDS
from mekuteriya_backend.models import Church, ChurchSuggestion, Saint, User
from mekuteriya_backend.suggestions import by_script, churches_near

router = APIRouter(prefix="/admin/suggestions", include_in_schema=False)


class ApprovedChurch(BaseModel):
    """The church as the admin checked it, from the approve form."""

    model_config = ConfigDict(str_strip_whitespace=True)

    name_am: str | None = Field(None, max_length=200)
    name_en: str | None = Field(None, max_length=200)
    area_am: str | None = Field(None, max_length=200)
    area_en: str | None = Field(None, max_length=200)
    city: str | None = Field(None, max_length=100)
    country: str = Field(pattern=r"^[A-Z]{2}$")
    latitude: float = Field(ge=-90, le=90)
    longitude: float = Field(ge=-180, le=180)
    dedicated_to: str | None = Field(None, max_length=80)

    @model_validator(mode="before")
    @classmethod
    def _blanks_are_none(cls, data: dict) -> dict:
        return {k: (v.strip() or None) if isinstance(v, str) else v for k, v in data.items()}

    @model_validator(mode="after")
    def _named(self) -> ApprovedChurch:
        if not (self.name_am or self.name_en):
            raise ValueError("Give the church a name, in Amharic or English.")
        return self


def _suggestion(db: Session, suggestion_id: uuid.UUID) -> ChurchSuggestion:
    suggestion = db.get(ChurchSuggestion, suggestion_id)
    if suggestion is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No such suggestion.")
    return suggestion


def _saints(db: Session) -> list[Saint]:
    return list(db.scalars(select(Saint).order_by(Saint.name_en, Saint.id)))


def _form_from(db: Session, suggestion: ChurchSuggestion) -> dict:
    """The approve form: the church as approved, or else what the user wrote."""
    church = db.get(Church, suggestion.church_id) if suggestion.church_id else None
    if church is not None:
        return {
            f: "" if getattr(church, f) is None else str(getattr(church, f))
            for f in ("name_am", "name_en", "area_am", "area_en", "city", "country",
                      "latitude", "longitude", "dedicated_to")
        }
    name_am, name_en = by_script(suggestion.name)
    area_am, area_en = by_script(suggestion.area)
    return {
        "name_am": name_am or "", "name_en": name_en or "",
        "area_am": area_am or "", "area_en": area_en or "",
        "city": suggestion.city or "", "country": "ET",
        "latitude": "" if suggestion.latitude is None else f"{suggestion.latitude:.6f}",
        "longitude": "" if suggestion.longitude is None else f"{suggestion.longitude:.6f}",
        "dedicated_to": "",
    }


def _page(
    request: Request,
    db: Session,
    admin: Admin,
    suggestion: ChurchSuggestion,
    form: dict,
    error: str | None = None,
    code: int = status.HTTP_200_OK,
) -> Response:
    near = []
    if suggestion.latitude is not None:
        near = churches_near(db, suggestion.latitude, suggestion.longitude)
    sender = db.scalar(select(User.email).where(User.id == suggestion.user_id))
    return templates.TemplateResponse(
        request,
        "suggestion.html",
        {
            "admin": admin, "page": "suggestions", "s": suggestion, "sender": sender,
            "near": near, "saints": _saints(db), "form": form, "error": error,
            "needs_password": needs_password(admin),
        },
        code,
    )


@router.get("", response_class=HTMLResponse)
def suggestions(
    request: Request,
    show: Literal["waiting", "all"] = Query("waiting"),
    done: Literal["approved", "saved", "rejected"] | None = Query(None),
    admin: Admin = Depends(current_admin),
    db: Session = Depends(get_db),
) -> Response:
    query = select(ChurchSuggestion, User.email).outerjoin(User, User.id == ChurchSuggestion.user_id)
    if show == "waiting":
        query = query.where(ChurchSuggestion.status == "pending").order_by(ChurchSuggestion.created_at)
    else:
        waiting_first = case((ChurchSuggestion.status == "pending", 0), else_=1)
        query = query.order_by(waiting_first, ChurchSuggestion.created_at.desc())
    rows = db.execute(query.limit(200)).all()
    return templates.TemplateResponse(
        request,
        "suggestions.html",
        {"admin": admin, "page": "suggestions", "rows": rows, "show": show, "done": done},
    )


@router.get("/{suggestion_id}", response_class=HTMLResponse)
def suggestion(
    request: Request,
    suggestion_id: uuid.UUID,
    admin: Admin = Depends(current_admin),
    db: Session = Depends(get_db),
) -> Response:
    found = _suggestion(db, suggestion_id)
    return _page(request, db, admin, found, _form_from(db, found))


@router.post("/{suggestion_id}/approve", response_class=HTMLResponse)
def approve(
    request: Request,
    suggestion_id: uuid.UUID,
    csrf: str = Form(),
    password: str | None = Form(None),
    name_am: str = Form(""), name_en: str = Form(""),
    area_am: str = Form(""), area_en: str = Form(""),
    city: str = Form(""), country: str = Form("ET"),
    latitude: str = Form(""), longitude: str = Form(""),
    dedicated_to: str = Form(""),
    admin: Admin = Depends(current_admin),
    db: Session = Depends(get_db),
) -> Response:
    check_origin(request)
    check_csrf(admin, csrf)
    found = _suggestion(db, suggestion_id)
    form = {
        "name_am": name_am, "name_en": name_en, "area_am": area_am, "area_en": area_en,
        "city": city, "country": country.strip().upper(), "latitude": latitude,
        "longitude": longitude, "dedicated_to": dedicated_to,
    }
    try:
        church = ApprovedChurch.model_validate(form)
    except ValidationError as error:
        return _page(request, db, admin, found, form, _first_problem(error),
                     status.HTTP_422_UNPROCESSABLE_CONTENT)
    if church.dedicated_to and db.get(Saint, church.dedicated_to) is None:
        return _page(request, db, admin, found, form, "Choose the saint from the list.",
                     status.HTTP_422_UNPROCESSABLE_CONTENT)
    if problem := confirm_change(db, admin, password):
        return _page(request, db, admin, found, form, problem, status.HTTP_403_FORBIDDEN)

    # Made from the suggestion, as the terminal tool does: approving one twice
    # can never put two copies on the map.
    church_id = f"added-{found.id.hex[:12]}"
    values = church.model_dump()
    values["latitude"], values["longitude"] = round(church.latitude, 6), round(church.longitude, 6)
    statement = insert(Church).values(id=church_id, source="added", **values)
    db.execute(statement.on_conflict_do_update(
        index_elements=[Church.id], set_={f: statement.excluded[f] for f in CHURCH_FIELDS}
    ))
    correcting = found.status == "approved"
    found.status, found.decided_at, found.church_id = "approved", datetime.now(UTC), church_id
    action = "edit-added-church" if correcting else "approve-suggestion"
    log(db, admin.user, action, f"{found.id} -> {church_id} {church.name_am or church.name_en}")
    db.commit()
    done = "saved" if correcting else "approved"
    return RedirectResponse(f"/admin/suggestions?done={done}", status.HTTP_303_SEE_OTHER)


@router.post("/{suggestion_id}/reject", response_class=HTMLResponse)
def reject(
    request: Request,
    suggestion_id: uuid.UUID,
    csrf: str = Form(),
    password: str | None = Form(None),
    admin: Admin = Depends(current_admin),
    db: Session = Depends(get_db),
) -> Response:
    check_origin(request)
    check_csrf(admin, csrf)
    found = _suggestion(db, suggestion_id)
    if found.status == "rejected":
        return _page(request, db, admin, found, _form_from(db, found),
                     "This suggestion is already rejected.", status.HTTP_409_CONFLICT)
    if problem := confirm_change(db, admin, password):
        return _page(request, db, admin, found, _form_from(db, found), problem, status.HTTP_403_FORBIDDEN)
    detail = f"{found.id} {found.name}"
    if found.church_id:  # approved before: the church leaves the map
        db.execute(delete(Church).where(Church.id == found.church_id, Church.source == "added"))
        detail += f" (took {found.church_id} off the map)"
    found.status, found.decided_at, found.church_id = "rejected", datetime.now(UTC), None
    log(db, admin.user, "reject-suggestion", detail)
    db.commit()
    return RedirectResponse("/admin/suggestions?done=rejected", status.HTTP_303_SEE_OTHER)


_FIELD_NAMES = {
    "name_am": "Amharic name", "name_en": "English name", "area_am": "Amharic area",
    "area_en": "English area", "city": "City", "country": "Country",
    "latitude": "Latitude", "longitude": "Longitude",
}


def _first_problem(error: ValidationError) -> str:
    first = error.errors()[0]
    field = _FIELD_NAMES.get(str(first["loc"][0]) if first["loc"] else "", "")
    if field in ("Latitude", "Longitude"):
        return f"{field}: give a number like 9.012345 (copy it from a map)."
    if field == "Country":
        return "Country: two capital letters, e.g. ET, ER, US."
    message = re.sub(r"^Value error, ", "", first["msg"])
    return f"{field}: {message}" if field else message
