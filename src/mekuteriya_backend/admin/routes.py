"""The admin pages: sign in and out, the Overview, and the feedback users sent."""

import math
from datetime import datetime, timedelta, timezone
from pathlib import Path

from fastapi import APIRouter, Depends, Form, HTTPException, Query, Request, status
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from fastapi.templating import Jinja2Templates
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from mekuteriya_backend import rate_limit
from mekuteriya_backend.admin.security import (
    COOKIE,
    SESSION_LENGTH,
    Admin,
    admin_password_problem,
    check_csrf,
    check_origin,
    current_admin,
    log,
    start_session,
)
from mekuteriya_backend.database import get_db
from mekuteriya_backend.models import AppInstall, Church, ChurchSuggestion, Feedback, User
from mekuteriya_backend.security import DUMMY_HASH, verify_and_upgrade_password

router = APIRouter(prefix="/admin", include_in_schema=False)
templates = Jinja2Templates(directory=Path(__file__).parent / "templates")

# Ethiopia's time (no summer time): "today" starts at midnight in Addis Ababa.
ETHIOPIA = timezone(timedelta(hours=3))
FEEDBACK_PER_PAGE = 50
WRONG_SIGN_IN = "Wrong email or password."


def _start_of_today() -> datetime:
    now = datetime.now(ETHIOPIA)
    return now.replace(hour=0, minute=0, second=0, microsecond=0)


def _local(moment: datetime) -> str:
    return moment.astimezone(ETHIOPIA).strftime("%d %b %Y, %H:%M")


templates.env.filters["local"] = _local


def _to(path: str) -> RedirectResponse:
    return RedirectResponse(path, status.HTTP_303_SEE_OTHER)


# ---------- signing in and out ----------


@router.get("/sign-in", response_class=HTMLResponse)
def sign_in_page(request: Request) -> Response:
    return templates.TemplateResponse(request, "sign_in.html", {"error": None})


@router.post("/sign-in", response_class=HTMLResponse)
def sign_in(
    request: Request,
    email: str = Form(max_length=254),
    password: str = Form(max_length=200),
    db: Session = Depends(get_db),
) -> Response:
    check_origin(request)
    email = email.strip().lower()
    if len(email) > 254 or "@" not in email:  # checked after lower(): some letters grow
        return templates.TemplateResponse(
            request, "sign_in.html", {"error": WRONG_SIGN_IN}, status.HTTP_401_UNAUTHORIZED
        )
    ip = rate_limit.client_ip(request)
    try:
        tries = rate_limit.reserve(
            db,
            (f"admin-sign-in-fail:{email}:{ip}", rate_limit.ADMIN_SIGN_IN_FAILS),
            (f"admin-sign-in-fail-ip:{ip}", rate_limit.ADMIN_SIGN_IN_FAILS_PER_IP),
            # from every address together: many addresses can't guess on and on
            (f"admin-sign-in-fail-email:{email}", rate_limit.ADMIN_SIGN_IN_FAILS_PER_EMAIL),
        )
    except HTTPException as refused:  # the page, not the API's JSON
        minutes = math.ceil(int(refused.headers["Retry-After"]) / 60)
        return templates.TemplateResponse(
            request,
            "sign_in.html",
            {"error": f"Too many wrong tries. Wait {minutes} minute{'s' if minutes != 1 else ''} and try again."},
            status.HTTP_429_TOO_MANY_REQUESTS,
            headers=refused.headers,
        )
    user = db.scalar(select(User).where(User.email == email))
    # The admin's own password (make_admin), never the app's.
    stored_hash = user.admin_password_hash if user else None
    db.commit()  # hand the connection back while the slow check runs
    password_ok, upgraded_hash = verify_and_upgrade_password(password, stored_hash or DUMMY_HASH)
    # Not an admin gets the same answer as a wrong password: the page tells
    # nobody which emails are admins.
    if user is None or stored_hash is None or not password_ok or not user.is_admin:
        return templates.TemplateResponse(
            request, "sign_in.html", {"error": WRONG_SIGN_IN}, status.HTTP_401_UNAUTHORIZED
        )
    rate_limit.release(db, tries)
    weak = admin_password_problem(password, user.email)
    if weak is not None:
        # The right password, too weak to guard every user's data: told only
        # to whoever typed it, so it gives a guesser nothing.
        return templates.TemplateResponse(
            request,
            "sign_in.html",
            {
                "error": f"Your password is right, but too weak for the admin pages. {weak} "
                "Set a stronger one in the server's terminal: make_admin password"
            },
            status.HTTP_403_FORBIDDEN,
        )
    if upgraded_hash is not None:
        user.admin_password_hash = upgraded_hash
    token = start_session(db, user)
    log(db, user, "sign-in")
    db.commit()
    response = _to("/admin")
    response.set_cookie(
        COOKIE,
        token,
        max_age=int(SESSION_LENGTH.total_seconds()),
        path="/",
        secure=True,
        httponly=True,
        samesite="strict",
    )
    return response


@router.post("/sign-out")
def sign_out(
    request: Request,
    csrf: str = Form(),
    admin: Admin = Depends(current_admin),
    db: Session = Depends(get_db),
) -> Response:
    check_origin(request)
    check_csrf(admin, csrf)
    log(db, admin.user, "sign-out")
    db.delete(admin.session)
    db.commit()
    response = _to("/admin/sign-in")
    response.delete_cookie(COOKIE, path="/", secure=True, httponly=True, samesite="strict")
    return response


# ---------- pages ----------


@router.get("", response_class=HTMLResponse)
def overview(
    request: Request, admin: Admin = Depends(current_admin), db: Session = Depends(get_db)
) -> Response:
    today = _start_of_today()
    count = func.count()
    people = db.scalar(select(count).select_from(AppInstall)) or 0
    with_account = db.scalar(select(count).where(AppInstall.user_id.is_not(None))) or 0
    numbers = {
        "people": people,
        "with_account": with_account,
        "without_account": people - with_account,
        "new_today": db.scalar(select(count).where(AppInstall.first_seen >= today)) or 0,
        "active_today": db.scalar(select(count).where(AppInstall.last_seen >= today)) or 0,
        "feedback": db.scalar(select(count).select_from(Feedback)) or 0,
        "feedback_today": db.scalar(select(count).where(Feedback.created_at >= today)) or 0,
        "churches": db.scalar(select(count).where(Church.hidden.is_(False))) or 0,
        "suggestions_waiting": db.scalar(
            select(count).where(ChurchSuggestion.status == "pending")
        )
        or 0,
    }
    return templates.TemplateResponse(
        request, "overview.html", {"admin": admin, "n": numbers, "page": "overview"}
    )


@router.get("/feedback", response_class=HTMLResponse)
def feedback(
    request: Request,
    page: int = Query(1, ge=1, le=10_000),
    admin: Admin = Depends(current_admin),
    db: Session = Depends(get_db),
) -> Response:
    rows = db.execute(
        select(Feedback, User.email)
        .outerjoin(User, User.id == Feedback.user_id)
        .order_by(Feedback.created_at.desc(), Feedback.id)
        .offset((page - 1) * FEEDBACK_PER_PAGE)
        .limit(FEEDBACK_PER_PAGE + 1)  # one more tells if there is an older page
    ).all()
    return templates.TemplateResponse(
        request,
        "feedback.html",
        {
            "admin": admin,
            "items": rows[:FEEDBACK_PER_PAGE],
            "number": page,
            "older": len(rows) > FEEDBACK_PER_PAGE,
            "page": "feedback",
        },
    )
