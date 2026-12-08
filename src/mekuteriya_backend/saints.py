from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Path, Response, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from mekuteriya_backend.database import get_db
from mekuteriya_backend.models import Commemoration, Saint, SynaxariumDay
from mekuteriya_backend.schemas import (
    CalendarDayOut,
    CommemorationOut,
    CommemorationSummary,
    Localized,
    SaintOut,
    SynaxariumDayOut,
)

router = APIRouter(tags=["saints"])

PAGUME = 13
# Saints and the Synaxarium rarely change: phones may reuse an answer for 1 hour.
CACHE_FOR_ONE_HOUR = "public, max-age=3600"

Month = Annotated[int, Path(ge=1, le=13, description="1 = Meskerem ... 13 = Pagume")]
Day = Annotated[int, Path(ge=1, le=30)]


def _cache(response: Response) -> None:
    response.headers["Cache-Control"] = CACHE_FOR_ONE_HOUR


def days_in(month: int) -> int:
    return 6 if month == PAGUME else 30


# ---------- turning rows into API answers ----------


def saint_out(saint: Saint) -> SaintOut:
    return SaintOut(
        id=saint.id,
        monthly_day=saint.monthly_day,
        name=Localized(am=saint.name_am, en=saint.name_en),
        title=Localized(am=saint.title_am, en=saint.title_en),
        about=Localized(am=saint.about_am, en=saint.about_en),
        image_url=saint.image_url,
        major=saint.major,
    )


def commemoration_summary(row: Commemoration) -> CommemorationSummary:
    return CommemorationSummary(
        id=row.id,
        position=row.position,
        name=Localized(am=row.name_am, en=row.name_en),
        major=row.major,
        saint_id=row.saint_id,
    )


def _summary(day: SynaxariumDay | None) -> Localized:
    return Localized(
        am=day.summary_am if day else None, en=day.summary_en if day else None
    )


def _monthly_saints(db: Session) -> dict[int, Saint]:
    saints = db.scalars(select(Saint).where(Saint.monthly_day.is_not(None))).all()
    return {s.monthly_day: s for s in saints if s.monthly_day is not None}


# ---------- endpoints ----------


@router.get("/saints", dependencies=[Depends(_cache)])
def monthly_saints(db: Session = Depends(get_db)) -> list[SaintOut]:
    """The 30 monthly commemorations, day 1 to 30."""
    saints = db.scalars(
        select(Saint).where(Saint.monthly_day.is_not(None)).order_by(Saint.monthly_day)
    ).all()
    return [saint_out(s) for s in saints]


@router.get("/saints/{saint_id}", dependencies=[Depends(_cache)])
def get_saint(saint_id: str, db: Session = Depends(get_db)) -> SaintOut:
    saint = db.get(Saint, saint_id)
    if saint is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Saint not found.")
    return saint_out(saint)


@router.get("/calendar/{month}", dependencies=[Depends(_cache)])
def calendar_month(month: Month, db: Session = Depends(get_db)) -> list[CalendarDayOut]:
    """Every day of one month with its main saint (30 days; Pagume 6)."""
    saints = _monthly_saints(db)
    days = {
        d.day: d
        for d in db.scalars(select(SynaxariumDay).where(SynaxariumDay.month == month))
    }
    return [
        CalendarDayOut(
            month=month,
            day=day,
            saint=saint_out(saints[day]) if day in saints else None,
            summary=_summary(days.get(day)),
        )
        for day in range(1, days_in(month) + 1)
    ]


@router.get("/synaxarium/{month}/{day}", dependencies=[Depends(_cache)])
def synaxarium_day(month: Month, day: Day, db: Session = Depends(get_db)) -> SynaxariumDayOut:
    """One day: its main saint and the names of everyone remembered on it."""
    if day > days_in(month):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Pagume has only 6 days.")
    saint = db.scalar(select(Saint).where(Saint.monthly_day == day))
    rows = db.scalars(
        select(Commemoration)
        .where(Commemoration.month == month, Commemoration.day == day)
        .order_by(Commemoration.position)
    ).all()
    return SynaxariumDayOut(
        month=month,
        day=day,
        saint=saint_out(saint) if saint else None,
        summary=_summary(db.get(SynaxariumDay, (month, day))),
        commemorations=[commemoration_summary(r) for r in rows],
    )


@router.get("/commemorations/{commemoration_id}", dependencies=[Depends(_cache)])
def get_commemoration(
    commemoration_id: int, db: Session = Depends(get_db)
) -> CommemorationOut:
    """The full text from the book, for the detail page."""
    row = db.get(Commemoration, commemoration_id)
    if row is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Commemoration not found.")
    return CommemorationOut(
        **commemoration_summary(row).model_dump(),
        month=row.month,
        day=row.day,
        text=Localized(am=row.text_am, en=row.text_en),
    )
