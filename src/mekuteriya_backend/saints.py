import json
import re
from datetime import date, datetime, timedelta
from importlib.resources import files
from typing import Annotated, NamedTuple
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, HTTPException, Path, Query, status
from sqlalchemy import select, tuple_
from sqlalchemy.orm import Session

from mekuteriya_backend import ethiopian_calendar as ec
from mekuteriya_backend.churches_osm import latin_letters, skeleton
from mekuteriya_backend.database import get_db
from mekuteriya_backend.dependencies import cache_for_one_hour
from mekuteriya_backend.models import Commemoration, Feast, Saint, SaintStory
from mekuteriya_backend.schemas import (
    AboutFrom,
    CalendarDayOut,
    CommemorationFoundOut,
    CommemorationOut,
    CommemorationSummary,
    DailyOut,
    DateOut,
    DayBase,
    FastOut,
    FeastOut,
    LanguageFlags,
    Localized,
    MonthDay,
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


# A saint the English book has on another day than the Ethiopian feast, under
# its own entry: (month, day, position) of that entry. Its English "About"
# comes from there; it is not a yearly feast (the Church keeps the Amharic book's day).
ENGLISH_BOOK_ENTRY = {"gebre-menfes-kidus": (7, 30, 4)}  # መጋቢት 30 #4 "Abba Gabra Manfas Kedus"

# This many letters from the start of an "About" find the book text it was taken from.
ABOUT_START = 60


class About(NamedTuple):
    text: Localized
    source: AboutFrom


# (month, day, text_am, text_en): one of a saint's texts in the books
_BookText = tuple[int, int, str | None, str | None]


def _taken_from(about: str | None, texts: list[_BookText], lang: int) -> MonthDay | None:
    """The day of the book text (lang 2: am, 3: en) that [about] starts with a part of."""
    if not about:
        return None
    start = about[:ABOUT_START]
    for text in texts:
        if text[lang] and start in text[lang]:
            return MonthDay(month=text[0], day=text[1])
    return None


def book_abouts(db: Session, saints: list[Saint]) -> dict[str, About]:
    """{saint id: "About" and the book day it was taken from, in each language}.
    "About" is the saint's own about_am/about_en (data/monthly_saints.json): a few
    whole sentences chosen from the Synaxarium, not the whole story (that is shown
    on its own day). The day is found by looking for its first words in the
    saint's stories (data/saint_stories.json) and yearly feast entries."""
    ids = [s.id for s in saints if s.about_am or s.about_en]
    texts: dict[str, list[_BookText]] = {i: [] for i in ids}
    if ids:
        for story in db.scalars(
            select(SaintStory)
            .where(SaintStory.saint_id.in_(ids))
            .order_by(SaintStory.month, SaintStory.day, SaintStory.position)
        ):
            texts[story.saint_id].append((story.month, story.day, story.about_am, story.about_en))
        for row in db.scalars(
            select(Commemoration)
            .where(Commemoration.saint_id.in_(ids))
            .order_by(Commemoration.month, Commemoration.day, Commemoration.position)
        ):
            if row.saint_id:
                texts[row.saint_id].append((row.month, row.day, row.text_am, row.text_en))
        for saint_id in set(ids) & ENGLISH_BOOK_ENTRY.keys():
            month, day, position = ENGLISH_BOOK_ENTRY[saint_id]
            row = db.scalar(
                select(Commemoration).where(
                    Commemoration.month == month,
                    Commemoration.day == day,
                    Commemoration.position == position,
                )
            )
            if row is not None:
                texts[saint_id].append((month, day, None, row.text_en))
    return {
        s.id: About(
            Localized(am=s.about_am, en=s.about_en),
            AboutFrom(
                am=_taken_from(s.about_am, texts.get(s.id, []), 2),
                en=_taken_from(s.about_en, texts.get(s.id, []), 3),
            ),
        )
        for s in saints
    }


def saint_out(saint: Saint, about: About) -> SaintOut:
    """[about] from book_abouts."""
    return SaintOut(
        id=saint.id,
        monthly_day=saint.monthly_day,
        also_monthly_day=saint.also_monthly_day,
        name=Localized(am=saint.name_am, en=saint.name_en),
        title=Localized(am=saint.title_am, en=saint.title_en),
        about=about.text,
        about_from=about.source,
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


# The book names a feast in the entry's name: "የከበረ መስቀል በዓል", "Festival of the Four
# Beasts". Not "ደቅስዮስ የብሥራትን በዓል ያደረገበት" (a story of someone holding a feast).
_FEAST_NAME_EN = re.compile(r"\s*festival\b", re.IGNORECASE)


def book_names_a_feast(name_am: str | None, name_en: str | None) -> bool:
    """Does the Synaxarium name this entry as a feast (በዓል)?"""
    if name_am and "በዓል" in name_am and "ያደረገበት" not in name_am:
        return True
    return bool(name_en and _FEAST_NAME_EN.match(name_en))


def feast_entries(db: Session) -> set[tuple[int, int, int]]:
    """(month, day, position) of the entries that are a feast in data/feasts.json,
    e.g. "የጌታችን ጥምቀት" on ጥር 11: their names do not say "በዓል"."""
    return {
        (month, day, position)
        for month, day, position in db.execute(
            select(Feast.month, Feast.day, Feast.position).where(Feast.position.is_not(None))
        )
    }


def commemoration_summary(
    row: Commemoration, feasts: set[tuple[int, int, int]]
) -> CommemorationSummary:
    """[feasts]: from feast_entries()."""
    return CommemorationSummary(
        id=row.id,
        position=row.position,
        name=Localized(am=row.name_am, en=row.name_en),
        major=row.major,
        saint_id=row.saint_id,
        annual=row.saint_id is not None,
        feast=row.saint_id is not None
        or (row.month, row.day, row.position) in feasts
        or book_names_a_feast(row.name_am, row.name_en),
        has_text=LanguageFlags(am=bool(row.text_am), en=bool(row.text_en)),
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


def _saint_about(general: Localized, story: SaintStory | None) -> Localized:
    """The day's whole story (on a yearly feast: Abba Kiros on ሐምሌ 8), else the
    saint's short About; each language on its own (a story may be only in one book)."""
    return Localized(
        am=(story.about_am if story else None) or general.am,
        en=(story.about_en if story else None) or general.en,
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
    abouts = book_abouts(db, list(saints))
    return [saint_out(s, abouts[s.id]) for s in saints]


@router.get("/saints/{saint_id}", dependencies=[Depends(cache_for_one_hour)])
def get_saint(saint_id: str, db: Session = Depends(get_db)) -> SaintOut:
    saint = db.get(Saint, saint_id)
    if saint is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Saint not found.")
    return saint_out(saint, book_abouts(db, [saint])[saint.id])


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
    about = book_abouts(db, [saint])[saint.id] if saint else None
    feasts = feast_entries(db)
    return SynaxariumDayOut(
        **dict(base),
        saint=saint_out(saint, about) if saint and about else None,
        saint_about=_saint_about(about.text, story) if about else None,
        fast=fast,
        also_monthly=[
            saint_summary(s)
            for s in db.scalars(select(Saint).where(Saint.also_monthly_day == day).order_by(Saint.id))
        ],
        commemorations=[commemoration_summary(r, feasts) for r in rows],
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
    feast_rows = feast_entries(db)
    out = []
    for d in when:
        saint = saints.get(d.day)
        fast = next((f for f in fasts[d.year] if f.contains(d)), None)
        out.append(
            DailyOut(
                date=date_out(d),
                saint=saint_summary(saint) if saint else None,
                remembered=[
                    commemoration_summary(r, feast_rows)
                    for r in rows
                    if (r.month, r.day) == (d.month, d.day)
                ],
                feasts=[f for f in feasts[d.year] if (f.date.month, f.date.day) == (d.month, d.day)],
                fast=Localized(am=fast.name_am, en=fast.name_en) if fast else None,
                wednesday_friday_fast=ec.is_wednesday_friday_fast(d),
            )
        )
    return out


SEARCH_RESULTS = 50


@router.get("/commemorations", dependencies=[Depends(cache_for_one_hour)])
def search_commemorations(
    q: Annotated[str, Query(min_length=2, max_length=80, description="part of a name")],
    db: Session = Depends(get_db),
) -> list[CommemorationFoundOut]:
    """Everyone in the Synaxarium whose name has [q], in calendar order. Amharic
    letters that sound the same match each other (ሐ ሀ ኀ, ሠ ሰ ...), and so do
    the vowel forms of a letter (ማርያም finds ማሪያም)."""
    am, en = skeleton(q), latin_letters(q)
    if not am and len(en) < 2:
        return []
    # Only the names are compared: the stories (most of the data) are read
    # just for the entries that are shown.
    names = db.execute(
        select(Commemoration.id, Commemoration.name_am, Commemoration.name_en).order_by(
            Commemoration.month, Commemoration.day, Commemoration.position
        )
    )
    found = [
        row.id
        for row in names
        if (am and am in skeleton(row.name_am or ""))
        or (len(en) >= 2 and en in latin_letters(row.name_en or ""))
    ][:SEARCH_RESULTS]
    rows = {
        row.id: row
        for row in db.scalars(select(Commemoration).where(Commemoration.id.in_(found)))
    }
    feasts = feast_entries(db)
    return [
        CommemorationFoundOut(
            **commemoration_summary(rows[i], feasts).model_dump(),
            month=rows[i].month,
            day=rows[i].day,
        )
        for i in found
    ]


@router.get("/commemorations/{commemoration_id}", dependencies=[Depends(cache_for_one_hour)])
def get_commemoration(commemoration_id: int, db: Session = Depends(get_db)) -> CommemorationOut:
    """The full text from the book, for the detail page."""
    row = db.get(Commemoration, commemoration_id)
    if row is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Commemoration not found.")
    return CommemorationOut(
        **commemoration_summary(row, feast_entries(db)).model_dump(),
        month=row.month,
        day=row.day,
        text=Localized(am=row.text_am, en=row.text_en),
        story=_story_text(db.get(SaintStory, (row.saint_id, row.month, row.day)))
        if row.saint_id
        else None,
    )
