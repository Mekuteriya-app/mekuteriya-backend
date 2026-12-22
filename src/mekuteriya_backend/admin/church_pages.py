"""Churches: find one, correct it (names, area, saint, position), hide or show
it, add a photo, or add a church that is missing. Each change is in the app at
once and survives a new OpenStreetMap load (see church_changes)."""

import uuid
from typing import Annotated, Literal

from fastapi import (
    APIRouter,
    Depends,
    File,
    Form,
    HTTPException,
    Path,
    Query,
    Request,
    UploadFile,
    status,
)
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from mekuteriya_backend.admin.church_form import check, form_data, form_from_church, saints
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
from mekuteriya_backend.church_changes import (
    PHOTO_MAX_BYTES,
    PhotoError,
    change,
    remove_photo,
    set_hidden,
    set_photo,
)
from mekuteriya_backend.database import get_db
from mekuteriya_backend.models import Church, ChurchEdit, ChurchPhoto
from mekuteriya_backend.search_cache import forget_search_names
from mekuteriya_backend.suggestions import churches_near
from mekuteriya_backend.transliterate import to_amharic, to_english

router = APIRouter(prefix="/admin/churches", include_in_schema=False)

PER_PAGE = 50
ChurchId = Annotated[str, Path(pattern=r"^[a-z]+-[A-Za-z0-9]+$", max_length=40)]
Done = Literal["added", "saved", "nothing", "hidden", "shown", "photo", "photo-removed"]


def _church(db: Session, church_id: str) -> Church:
    church = db.get(Church, church_id)
    if church is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No such church.")
    return church


def _back(church_id: str, done: str) -> RedirectResponse:
    return RedirectResponse(f"/admin/churches/{church_id}?done={done}", status.HTTP_303_SEE_OTHER)


@router.get("", response_class=HTMLResponse)
def churches(
    request: Request,
    q: Annotated[str, Query(max_length=100)] = "",
    show: Literal["all", "hidden", "added", "photo"] = "all",
    page: Annotated[int, Query(ge=1, le=10_000)] = 1,
    admin: Admin = Depends(current_admin),
    db: Session = Depends(get_db),
) -> Response:
    query = select(Church)
    words = q.strip()
    if words:
        like = "%" + words.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
        columns = (Church.name_am, Church.name_en, Church.area_am, Church.area_en, Church.city)
        query = query.where(or_(Church.id == words, *(c.ilike(like) for c in columns)))
    if show == "hidden":
        query = query.where(Church.hidden.is_(True))
    elif show == "added":
        query = query.where(Church.source == "added")
    elif show == "photo":
        query = query.where(Church.image_url.is_not(None))
    total = db.scalar(select(func.count()).select_from(query.subquery())) or 0
    rows = db.scalars(
        query.order_by(func.coalesce(Church.name_en, Church.name_am).nulls_last(), Church.id)
        .offset((page - 1) * PER_PAGE)
        .limit(PER_PAGE)
    ).all()
    return templates.TemplateResponse(
        request,
        "churches.html",
        {
            "admin": admin, "page": "churches", "rows": rows, "q": words, "show": show,
            "number": page, "total": total, "last": max(1, -(-total // PER_PAGE)),
            "saint_names": {s.id: s.name_en or s.name_am for s in saints(db)},
        },
    )


def _new_page(request: Request, db: Session, admin: Admin, form: dict, error: str | None = None,
              code: int = status.HTTP_200_OK) -> Response:
    return templates.TemplateResponse(
        request,
        "church_new.html",
        {"admin": admin, "page": "churches", "form": form, "saints": saints(db), "error": error,
         "needs_password": needs_password(admin)},
        code,
    )


@router.get("/new", response_class=HTMLResponse)
def new_church(
    request: Request, admin: Admin = Depends(current_admin), db: Session = Depends(get_db)
) -> Response:
    return _new_page(request, db, admin, form_data(country="ET"))


@router.post("/new", response_class=HTMLResponse)
def add_church(
    request: Request,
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
    form = form_data(
        name_am=name_am, name_en=name_en, area_am=area_am, area_en=area_en, city=city,
        country=country, latitude=latitude, longitude=longitude, dedicated_to=dedicated_to,
    )
    church = check(db, form)
    if isinstance(church, str):
        return _new_page(request, db, admin, form, church, status.HTTP_422_UNPROCESSABLE_CONTENT)
    if problem := confirm_change(db, admin, password):
        return _new_page(request, db, admin, form, problem, status.HTTP_403_FORBIDDEN)
    church_id = f"added-{uuid.uuid4().hex[:12]}"
    db.add(Church(id=church_id, source="added", **church.values()))
    forget_search_names(db)
    log(db, admin.user, "add-church", f"{church_id} {church.name_am or church.name_en}")
    db.commit()
    return _back(church_id, "added")


@router.get("/transliterate")
def transliterate(
    text: Annotated[str, Query(max_length=300)],
    to: Literal["en", "am"],
    admin: Admin = Depends(current_admin),
) -> dict[str, str]:
    """The church form's "Amharic → English" and "English → Amharic" buttons:
    a first draft the admin checks before saving (see transliterate.py)."""
    return {"text": to_english(text) if to == "en" else to_amharic(text)}


def _page(request: Request, db: Session, admin: Admin, church: Church, form: dict | None = None,
          error: str | None = None, code: int = status.HTTP_200_OK, done: str | None = None) -> Response:
    edit = db.get(ChurchEdit, church.id)
    photo = db.get(ChurchPhoto, church.id)
    near = [(km, other) for km, other in churches_near(db, church.latitude, church.longitude)
            if other.id != church.id]
    return templates.TemplateResponse(
        request,
        "church.html",
        {
            "admin": admin, "page": "churches", "church": church,
            "form": form or form_from_church(church), "saints": saints(db), "error": error,
            "done": done, "near": near, "edited": sorted(edit.fields) if edit else [],
            "photo": photo, "needs_password": needs_password(admin),
            "max_mb": PHOTO_MAX_BYTES // (1024 * 1024),
        },
        code,
    )


@router.get("/{church_id}", response_class=HTMLResponse)
def church_page(
    request: Request,
    church_id: ChurchId,
    done: Done | None = None,
    admin: Admin = Depends(current_admin),
    db: Session = Depends(get_db),
) -> Response:
    return _page(request, db, admin, _church(db, church_id), done=done)


@router.post("/{church_id}", response_class=HTMLResponse)
def save_church(
    request: Request,
    church_id: ChurchId,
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
    found = _church(db, church_id)
    form = form_data(
        name_am=name_am, name_en=name_en, area_am=area_am, area_en=area_en, city=city,
        country=country, latitude=latitude, longitude=longitude, dedicated_to=dedicated_to,
    )
    church = check(db, form)
    if isinstance(church, str):
        return _page(request, db, admin, found, form, church, status.HTTP_422_UNPROCESSABLE_CONTENT)
    if problem := confirm_change(db, admin, password):
        return _page(request, db, admin, found, form, problem, status.HTTP_403_FORBIDDEN)
    changed = change(db, found, church.values(), admin.user.id)
    if changed:
        log(db, admin.user, "edit-church", f"{church_id}: {', '.join(sorted(changed))}")
    db.commit()
    return _back(church_id, "saved" if changed else "nothing")


def _hide_or_show(request: Request, db: Session, admin: Admin, church_id: str, csrf: str,
                  password: str | None, hidden: bool) -> Response:
    check_origin(request)
    check_csrf(admin, csrf)
    found = _church(db, church_id)
    if problem := confirm_change(db, admin, password):
        return _page(request, db, admin, found, None, problem, status.HTTP_403_FORBIDDEN)
    set_hidden(db, found, hidden, admin.user.id)
    log(db, admin.user, "hide-church" if hidden else "show-church", church_id)
    db.commit()
    return _back(church_id, "hidden" if hidden else "shown")


@router.post("/{church_id}/hide", response_class=HTMLResponse)
def hide(
    request: Request, church_id: ChurchId, csrf: str = Form(), password: str | None = Form(None),
    admin: Admin = Depends(current_admin), db: Session = Depends(get_db),
) -> Response:
    return _hide_or_show(request, db, admin, church_id, csrf, password, hidden=True)


@router.post("/{church_id}/show", response_class=HTMLResponse)
def show(
    request: Request, church_id: ChurchId, csrf: str = Form(), password: str | None = Form(None),
    admin: Admin = Depends(current_admin), db: Session = Depends(get_db),
) -> Response:
    return _hide_or_show(request, db, admin, church_id, csrf, password, hidden=False)


@router.post("/{church_id}/photo", response_class=HTMLResponse)
def upload_photo(
    request: Request,
    church_id: ChurchId,
    photo: UploadFile = File(),
    csrf: str = Form(),
    password: str | None = Form(None),
    admin: Admin = Depends(current_admin),
    db: Session = Depends(get_db),
) -> Response:
    check_origin(request)
    check_csrf(admin, csrf)
    found = _church(db, church_id)
    if problem := confirm_change(db, admin, password):
        return _page(request, db, admin, found, None, problem, status.HTTP_403_FORBIDDEN)
    data = photo.file.read(PHOTO_MAX_BYTES + 1)
    try:
        saved = set_photo(db, found, data)
    except PhotoError as error:
        return _page(request, db, admin, found, None, str(error), status.HTTP_422_UNPROCESSABLE_CONTENT)
    log(db, admin.user, "church-photo", f"{church_id} {saved.width}x{saved.height}")
    db.commit()
    return _back(church_id, "photo")


@router.post("/{church_id}/photo/remove", response_class=HTMLResponse)
def delete_photo(
    request: Request, church_id: ChurchId, csrf: str = Form(), password: str | None = Form(None),
    admin: Admin = Depends(current_admin), db: Session = Depends(get_db),
) -> Response:
    check_origin(request)
    check_csrf(admin, csrf)
    found = _church(db, church_id)
    if problem := confirm_change(db, admin, password):
        return _page(request, db, admin, found, None, problem, status.HTTP_403_FORBIDDEN)
    remove_photo(db, found)
    log(db, admin.user, "remove-church-photo", church_id)
    db.commit()
    return _back(church_id, "photo-removed")
