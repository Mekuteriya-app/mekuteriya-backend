import json
from datetime import date, datetime, timedelta
from importlib.resources import files
from typing import Annotated
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, HTTPException, Path, Query, status
from sqlalchemy import select, tuple_
from sqlalchemy.orm import Session

from mekuteriya_backend import ethiopian_calendar as ec
from mekuteriya_backend.database import get_db
from mekuteriya_backend.dependencies import cache_for_one_hour
from mekuteriya_backend.models import Commemoration, Feast, Saint, SaintStory
from mekuteriya_backend.schemas import (
    CalendarDayOut,
    CommemorationOut,
    CommemorationSummary,
    DailyOut,
    DateOut,
    DayBase,
    FastOut,
    FeastOut,
    LanguageFlags,
    Localized,
    ObservancesOut,
    SaintOut,
    SaintSummary,
    SynaxariumDayOut,
    YearFeastOut,
)

router = APIRouter(tags=["saints"])

PAGUME = 13
# The one fixed feast whose day moves: ታኅሣሥ 28 in ዘመነ ዮሐንስ, else ታኅሣሥ 29
GENNA = "genna"

Month = Annotated[int, Path(ge=1, le=13, description="1 = Meskerem ... 13 = Pagume")]
Day = Annotated[int, Path(ge=1, le=30)]
# 1900-2099 in the Gregorian calendar, where the ፋሲካ calculation is exact
YEARS = {"ge": 1892, "le": 2091}

# The phone's date (Gregorian), kept well inside YEARS: a date far outside
# (e.g. 9999-12-31) would crash the date math instead of getting a 422.
PHONE_DATES = {"ge": date(1900, 1, 1), "le": date(2098, 12, 31)}
Year = Annotated[int, Path(**YEARS, description="Ethiopian year, e.g. 2017")]
OptionalYear = Annotated[
    int | None, Query(**YEARS, description="Ethiopian year; default: this year")
]


# "Today" is today in Ethiopia, whatever time zone the server runs in.
ETHIOPIA = ZoneInfo("Africa/Addis_Ababa")


def this_year() -> int:
    return ec.EthiopianDate.from_gregorian(datetime.now(ETHIOPIA).date()).year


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


def saint_summary(saint: Saint) -> SaintSummary:
    return SaintSummary(
        id=saint.id,
        monthly_day=saint.monthly_day,
        name=Localized(am=saint.name_am, en=saint.name_en),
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
        annual=row.saint_id is not None,
    )


def _story_text(story: SaintStory | None) -> Localized | None:
    """The story's text, or None when there is none (a row that only marks the entry)."""
    if story is None or (story.about_am is None and story.about_en is None):
        return None
    return Localized(am=story.about_am, en=story.about_en)


def feast_out(feast: Feast) -> FeastOut:
    return FeastOut(
        id=feast.id,
        name=Localized(am=feast.name_am, en=feast.name_en),
        month=feast.month,
        day=feast.day,
        annual=feast.annual,
        major=feast.major,
        saint_id=feast.saint_id,
    )


def date_out(d: ec.EthiopianDate) -> DateOut:
    return DateOut(year=d.year, month=d.month, day=d.day, gregorian=d.to_gregorian())


def year_feasts(db: Session, year: int) -> list[YearFeastOut]:
    """Every feast of one year on its date in that year, in date order."""
    out = []
    for feast in db.scalars(select(Feast)):
        if feast.month == PAGUME and feast.day > ec.days_in_month(year, PAGUME):
            continue  # a ጳጉሜን 6 feast in a year with 5 days
        when = ec.genna(year) if feast.id == GENNA else ec.EthiopianDate(year, feast.month, feast.day)
        out.append(YearFeastOut(**feast_out(feast).model_dump(), date=date_out(when), movable=False))
    easter = ec.fasika(year)
    for m in ec.MOVABLE_FEASTS:
        when = easter.plus(m.days_from_fasika)
        out.append(
            YearFeastOut(
                id=m.id, name=Localized(am=m.name_am, en=m.name_en), month=when.month,
                day=when.day, annual=False, major=True, saint_id=None,
                date=date_out(when), movable=True,
            )
        )
    return sorted(out, key=lambda f: (f.date.gregorian, f.id))


# What the Synaxarium says about each fast. The file lives inside the package
# (src/mekuteriya_backend/fasts.json), so it ships with the code in any install.
FAST_TEXTS: dict[str, dict] = json.loads(
    files("mekuteriya_backend").joinpath("fasts.json").read_text(encoding="utf-8")
)


def year_fasts(year: int) -> list[FastOut]:
    return [
        FastOut(
            id=f.id, name=Localized(am=f.name_am, en=f.name_en), start=date_out(f.start),
            end=date_out(f.end), days=(f.end.to_gregorian() - f.start.to_gregorian()).days + 1,
            about=Localized(
                am=FAST_TEXTS.get(f.id, {}).get("about_am"), en=FAST_TEXTS.get(f.id, {}).get("about_en")
            ),
        )
        for f in ec.fasts(year)
    ]


def _feasts_by_day(feasts: list[YearFeastOut], month: int) -> dict[int, list[YearFeastOut]]:
    """{day: [its feasts]} for one month."""
    by_day: dict[int, list[YearFeastOut]] = {}
    for feast in feasts:
        if feast.date.month == month:
            by_day.setdefault(feast.date.day, []).append(feast)
    return by_day


def _fast_on(fasts: list[FastOut], d: ec.EthiopianDate) -> FastOut | None:
    day = d.to_gregorian()
    return next((f for f in fasts if f.start.gregorian <= day <= f.end.gregorian), None)


# A day story shorter than this is only a note ("on this day is his feast"):
# the saint's general text is shown after it.
SHORT_STORY = 600


def _day_text(story: str | None, general: str | None) -> str | None:
    """The day's story, else the general text; a short story is followed by the general text."""
    if story and general and len(story) < SHORT_STORY:
        return f"{story}\n\n{general}"
    return story or general


def _day_base(
    year: int,
    month: int,
    day: int,
    story: SaintStory | None,
    feasts: list[YearFeastOut],
    fast: FastOut | None,
) -> DayBase:
    """The fields every day has (shared by CalendarDayOut and SynaxariumDayOut)."""
    when = ec.EthiopianDate(year, month, day)
    return DayBase(
        month=month,
        day=day,
        date=date_out(when),
        saint_story_today=LanguageFlags(
            am=story is not None and story.about_am is not None,
            en=story is not None and story.about_en is not None,
        ),
        feasts=feasts,
        fast_id=fast.id if fast else None,
        wednesday_friday_fast=ec.is_wednesday_friday_fast(when),
    )


def _saint_about(saint: Saint, story: SaintStory | None) -> Localized:
    """Each language on its own: a story may be only in one book."""
    return Localized(
        am=_day_text(story.about_am if story else None, saint.about_am),
        en=_day_text(story.about_en if story else None, saint.about_en),
    )


def _monthly_saints(db: Session) -> dict[int, Saint]:
    saints = db.scalars(select(Saint).where(Saint.monthly_day.is_not(None))).all()
    return {s.monthly_day: s for s in saints if s.monthly_day is not None}


# ---------- endpoints ----------


@router.get("/saints", dependencies=[Depends(cache_for_one_hour)])
def monthly_saints(db: Session = Depends(get_db)) -> list[SaintOut]:
    """The 30 monthly commemorations, day 1 to 30."""
    saints = db.scalars(
        select(Saint).where(Saint.monthly_day.is_not(None)).order_by(Saint.monthly_day)
    ).all()
    return [saint_out(s) for s in saints]


@router.get("/saints/{saint_id}", dependencies=[Depends(cache_for_one_hour)])
def get_saint(saint_id: str, db: Session = Depends(get_db)) -> SaintOut:
    saint = db.get(Saint, saint_id)
    if saint is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Saint not found.")
    return saint_out(saint)


@router.get("/feasts", dependencies=[Depends(cache_for_one_hour)])
def feasts(db: Session = Depends(get_db)) -> list[FeastOut]:
    """Every fixed feast, in calendar order (the list in data/feasts.json).
    For the dates in a given year, use /observances/{year}."""
    rows = db.scalars(select(Feast).order_by(Feast.month, Feast.day, Feast.id)).all()
    return [feast_out(f) for f in rows]


@router.get("/observances/{year}", dependencies=[Depends(cache_for_one_hour)])
def observances(year: Year, db: Session = Depends(get_db)) -> ObservancesOut:
    """One year's ፋሲካ, every feast on its date, and the fasting seasons (ባሕረ ሐሳብ)."""
    return ObservancesOut(
        year=year,
        evangelist=ec.evangelist(year),
        fasika=date_out(ec.fasika(year)),
        feasts=year_feasts(db, year),
        fasts=year_fasts(year),
    )


@router.get("/calendar/{month}", dependencies=[Depends(cache_for_one_hour)])
def calendar_month(
    month: Month, year: OptionalYear = None, db: Session = Depends(get_db)
) -> list[CalendarDayOut]:
    """Every day of one month: its main saint, feasts and fasts (30 days; ጳጉሜን 5 or 6)."""
    year = year or this_year()
    saints = _monthly_saints(db)
    feasts_on = _feasts_by_day(year_feasts(db, year), month)
    fasts = year_fasts(year)
    stories = {
        (s.saint_id, s.day): s
        for s in db.scalars(select(SaintStory).where(SaintStory.month == month))
    }
    out = []
    for day in range(1, ec.days_in_month(year, month) + 1):
        saint = saints.get(day)
        story = stories.get((saint.id, day)) if saint else None
        when = ec.EthiopianDate(year, month, day)
        base = _day_base(year, month, day, story, feasts_on.get(day, []), _fast_on(fasts, when))
        out.append(CalendarDayOut(**dict(base), saint=saint_summary(saint) if saint else None))
    return out


@router.get("/synaxarium/{month}/{day}", dependencies=[Depends(cache_for_one_hour)])
def synaxarium_day(
    month: Month, day: Day, year: OptionalYear = None, db: Session = Depends(get_db)
) -> SynaxariumDayOut:
    """One day: its main saint, feasts, fasts and the names of everyone remembered on it."""
    if year is None:
        year = this_year()
        if month == PAGUME and day == 6:
            # The reading for ጳጉሜን 6 is always in the book: show it with the
            # next year that has a ጳጉሜን 6 (ዘመነ ሉቃስ) instead of a 404.
            while ec.days_in_month(year, PAGUME) < 6:
                year += 1
    if day > ec.days_in_month(year, month):
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"ጳጉሜን has only {ec.days_in_month(year, month)} days in {year}.")
    saint = db.scalar(select(Saint).where(Saint.monthly_day == day))
    story = db.get(SaintStory, (saint.id, month, day)) if saint else None
    rows = db.scalars(
        select(Commemoration)
        .where(Commemoration.month == month, Commemoration.day == day)
        .order_by(Commemoration.position)
    ).all()
    fast = _fast_on(year_fasts(year), ec.EthiopianDate(year, month, day))
    base = _day_base(
        year, month, day, story, _feasts_by_day(year_feasts(db, year), month).get(day, []), fast
    )
    return SynaxariumDayOut(
        **dict(base),
        saint=saint_out(saint) if saint else None,
        saint_about=_saint_about(saint, story) if saint else None,
        fast=fast,
        commemorations=[commemoration_summary(r) for r in rows],
    )


@router.get("/daily", dependencies=[Depends(cache_for_one_hour)])
def daily(
    start: Annotated[
        date, Query(description="The first day, the phone's date (YYYY-MM-DD)", **PHONE_DATES)
    ],
    days: Annotated[int, Query(ge=1, le=31)] = 14,
    db: Session = Depends(get_db),
) -> list[DailyOut]:
    """The next [days] days from [start] (Gregorian), for the morning "today's
    saint" notifications the phone schedules ahead: each day's saint, everyone
    remembered on it, its feasts and fasts. Crosses months and years."""
    when = [ec.EthiopianDate.from_gregorian(start + timedelta(days=i)) for i in range(days)]
    if not all(YEARS["ge"] <= d.year <= YEARS["le"] for d in when):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "That date is out of range.")
    saints = _monthly_saints(db)
    feasts = {year: year_feasts(db, year) for year in {d.year for d in when}}
    fasts = {year: ec.fasts(year) for year in feasts}
    rows = db.scalars(
        select(Commemoration)
        .where(tuple_(Commemoration.month, Commemoration.day).in_([(d.month, d.day) for d in when]))
        .order_by(Commemoration.position)
    ).all()
    out = []
    for d in when:
        saint = saints.get(d.day)
        fast = next((f for f in fasts[d.year] if f.contains(d)), None)
        out.append(
            DailyOut(
                date=date_out(d),
                saint=saint_summary(saint) if saint else None,
                remembered=[
                    commemoration_summary(r) for r in rows if (r.month, r.day) == (d.month, d.day)
                ],
                feasts=[f for f in feasts[d.year] if (f.date.month, f.date.day) == (d.month, d.day)],
                fast=Localized(am=fast.name_am, en=fast.name_en) if fast else None,
                wednesday_friday_fast=ec.is_wednesday_friday_fast(d),
            )
        )
    return out


@router.get("/commemorations/{commemoration_id}", dependencies=[Depends(cache_for_one_hour)])
def get_commemoration(commemoration_id: int, db: Session = Depends(get_db)) -> CommemorationOut:
    """The full text from the book, for the detail page."""
    row = db.get(Commemoration, commemoration_id)
    if row is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Commemoration not found.")
    return CommemorationOut(
        **commemoration_summary(row).model_dump(),
        month=row.month,
        day=row.day,
        text=Localized(am=row.text_am, en=row.text_en),
        story=_story_text(db.get(SaintStory, (row.saint_id, row.month, row.day)))
        if row.saint_id
        else None,
    )
