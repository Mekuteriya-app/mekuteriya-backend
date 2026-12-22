"""A signed-in user's reminders, kept with the account.

The phone shows the notifications itself, so they come offline and with the
app closed. It keeps its own copy and syncs it here, so the reminders come back
on a new phone. The server works out the dates: feasts and fasts that move
(ፋሲካ, ዐቢይ ጾም, ገሀድ ...) fall on a different day every year.

    GET    /reminders                          the user's reminders, newest first
    PUT    /reminders/{kind}/{subject_id}      add one, or change it
    DELETE /reminders/{kind}/{subject_id}      remove one

PUT and DELETE can safely be sent twice (e.g. again after a lost connection).
"""

from collections.abc import Callable, Iterator
from dataclasses import dataclass
from datetime import date, datetime
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Path, Query, status
from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from mekuteriya_backend import ethiopian_calendar as ec
from mekuteriya_backend.calendar_changes import fast_texts
from mekuteriya_backend.database import get_db
from mekuteriya_backend.dependencies import get_current_user, never_cache
from mekuteriya_backend.models import Feast, Reminder, Saint, User
from mekuteriya_backend.saints import ETHIOPIA, GENNA, PHONE_DATES, YEARS, date_out
from mekuteriya_backend.schemas import Localized, ReminderIn, ReminderKind, ReminderOut

router = APIRouter(prefix="/reminders", tags=["reminders"], dependencies=[Depends(never_cache)])

# Enough for every monthly saint, feast and fast, plus the user's own.
MAX_REMINDERS = 200

# How many next dates each reminder comes with (the app schedules 3 ahead).
NEXT_DATES = 3

# Saint, feast and fast ids look like "st-michael"; the phone makes up custom
# ids the same way (e.g. a short random code).
SubjectId = Annotated[str, Path(pattern=r"^[a-z0-9][a-z0-9-]{0,79}$")]

# "Today" on the phone, which may be abroad; default: today in Ethiopia.
Today = Annotated[
    date | None,
    Query(description="The phone's date (default: today in Ethiopia)", **PHONE_DATES),
]

# What the user gives, for each kind and repeat (the rest comes from the calendar).
FIELDS: dict[tuple[str, str], set[str]] = {
    ("saint", "monthly"): set(),
    ("saint", "yearly"): {"month"},
    ("saint", "once"): {"year", "month"},
    ("feast", "yearly"): set(),
    ("feast", "once"): {"year"},
    ("fast", "yearly"): set(),
    ("fast", "once"): {"year"},
    ("custom", "daily"): set(),
    ("custom", "weekly"): {"weekday"},
    ("custom", "monthly"): {"day"},
    ("custom", "yearly"): {"month", "day"},
    ("custom", "once"): {"year", "month", "day"},
}
DATE_FIELDS = ("weekday", "year", "month", "day")


def _date(year: int, month: int, day: int) -> ec.EthiopianDate | None:
    """The date, or None when it does not exist (ጳጉሜን 6 in most years)."""
    try:
        return ec.EthiopianDate(year, month, day)
    except ValueError:
        return None


@dataclass(frozen=True)
class Subject:
    """What a reminder is for, as the calendar knows it."""

    name: Localized
    monthly_day: int | None = None  # a saint: the day of every month
    # a feast or fast: its day in a given Ethiopian year (None: not that year)
    on: Callable[[int], ec.EthiopianDate | None] | None = None


def _feast_on(feast_id: str, month: int, day: int) -> Callable[[int], ec.EthiopianDate | None]:
    if feast_id == GENNA:  # ታኅሣሥ 29, or 28 in ዘመነ ዮሐንስ
        return ec.genna
    return lambda year: _date(year, month, day)


def _fast_on(fast_id: str) -> Callable[[int], ec.EthiopianDate | None]:
    return lambda year: next((f.start for f in ec.fasts(year) if f.id == fast_id), None)


def _subject(db: Session, kind: str, subject_id: str, title: str | None) -> Subject | None:
    """None when there is no such saint, feast or fast."""
    if kind == "custom":
        return Subject(Localized(am=title, en=title))
    if kind == "saint":
        saint = db.get(Saint, subject_id)
        day = saint and (saint.monthly_day or saint.also_monthly_day)
        if saint is None or day is None:
            return None  # saints without a monthly day: remind of their yearly feast
        return Subject(Localized(am=saint.name_am, en=saint.name_en), monthly_day=day)
    if kind == "feast":
        for movable in ec.MOVABLE_FEASTS:  # counted from ፋሲካ
            if movable.id == subject_id:
                n = movable.days_from_fasika
                return Subject(
                    Localized(am=movable.name_am, en=movable.name_en),
                    on=lambda year, n=n: ec.fasika(year).plus(n),
                )
        feast = db.get(Feast, subject_id)
        if feast is None:
            return None
        return Subject(
            Localized(am=feast.name_am, en=feast.name_en),
            on=_feast_on(feast.id, feast.month, feast.day),
        )
    # every fast has an entry each year (see ethiopian_calendar.fasts)
    fast = next((f for f in ec.fasts(YEARS["ge"]) if f.id == subject_id), None)
    if fast is None:
        return None
    names = fast_texts(db)[fast.id]  # with the admin's changes
    return Subject(Localized(am=names["name_am"], en=names["name_en"]), on=_fast_on(fast.id))


def _days(
    r: Reminder | ReminderIn, kind: str, subject: Subject, start: ec.EthiopianDate
) -> Iterator[ec.EthiopianDate]:
    """Every day the reminder is for, on or after [start], in order."""
    years = range(start.year, YEARS["le"] + 1)  # ፋሲካ is exact up to here

    if r.repeat == "once":
        assert r.year is not None
        if subject.on is not None:
            when = subject.on(r.year)
        else:
            assert r.month is not None
            when = _date(r.year, r.month, subject.monthly_day or r.day or 0)
        if when is not None and when >= start:
            yield when
    elif r.repeat == "daily":
        day = start
        while True:
            yield day
            day = day.plus(1)
    elif r.repeat == "weekly":
        assert r.weekday is not None
        day = start.plus((r.weekday - start.to_gregorian().isoweekday()) % 7)
        while True:
            yield day
            day = day.plus(7)
    elif r.repeat == "monthly":
        day_of_month = subject.monthly_day or r.day
        assert day_of_month is not None
        for year in years:
            for month in range(1, 14):
                when = _date(year, month, day_of_month)
                if when is not None and when >= start:
                    yield when
    else:  # yearly
        for year in years:
            if subject.on is not None:
                when = subject.on(year)
            else:
                assert r.month is not None
                when = _date(year, r.month, subject.monthly_day or r.day or 0)
            if when is not None and when >= start:
                yield when


def _today(today: date | None) -> ec.EthiopianDate:
    return ec.EthiopianDate.from_gregorian(today or datetime.now(ETHIOPIA).date())


def next_dates(
    r: Reminder | ReminderIn, kind: str, subject: Subject, today: ec.EthiopianDate
) -> list[ec.EthiopianDate]:
    """The next days the reminder is for whose notification is still to come
    (today or later, lead_days before the day)."""
    out = []
    for day in _days(r, kind, subject, today.plus(r.lead_days)):
        out.append(day)
        if len(out) == NEXT_DATES:
            break
    return out


def _check(db: Session, kind: str, subject_id: str, body: ReminderIn) -> Subject:
    """Refuses what the phone could not remind of correctly."""

    def wrong(message: str) -> HTTPException:
        return HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, message)

    needed = FIELDS.get((kind, body.repeat))
    if needed is None:
        choices = ", ".join(repeat for k, repeat in FIELDS if k == kind)
        raise wrong(f"A {kind} reminder repeats: {choices}.")
    given = {field for field in DATE_FIELDS if getattr(body, field) is not None}
    if given != needed:
        raise wrong(
            f"A {body.repeat} {kind} reminder needs: {', '.join(sorted(needed)) or 'no date'}."
        )
    if (kind == "custom") != (body.title is not None):
        raise wrong("Only a custom reminder has a title, and it needs one.")
    if body.repeat in ("daily", "weekly") and body.lead_days != 0:
        raise wrong("Daily and weekly reminders come on the day.")

    subject = _subject(db, kind, subject_id, body.title)
    if subject is None:
        raise wrong(f"No {kind} {subject_id!r}.")

    # The day must exist: a one-time reminder's in its year, a yearly one's within
    # 4 years (ጳጉሜን 6 comes once in 4 years; ጳጉሜን 12 never).
    if body.repeat == "once":
        assert body.year is not None
        first = next(_days(body, kind, subject, ec.EthiopianDate(body.year, 1, 1)), None)
        exists = first is not None
    else:
        this_year = _today(None).year
        first = next(_days(body, kind, subject, ec.EthiopianDate(this_year, 1, 1)), None)
        exists = first is not None and first.year < this_year + 4
    if not exists:
        raise wrong("That day does not exist in the Ethiopian calendar.")
    return subject


def _out(db: Session, reminder: Reminder, today: ec.EthiopianDate) -> ReminderOut:
    subject = _subject(db, reminder.kind, reminder.subject_id, reminder.title)
    return ReminderOut(
        kind=reminder.kind,  # type: ignore[arg-type]  # the table only allows the 4 kinds
        subject_id=reminder.subject_id,
        # a saint or feast later removed from the data keeps its reminder, without a name or dates
        name=subject.name if subject else Localized(am=None, en=None),
        repeat=reminder.repeat,  # type: ignore[arg-type]
        weekday=reminder.weekday,
        year=reminder.year,
        month=reminder.month,
        day=reminder.day,
        lead_days=reminder.lead_days,
        hour=reminder.hour,
        minute=reminder.minute,
        enabled=reminder.enabled,
        note=reminder.note,
        updated_at=reminder.updated_at,
        next_dates=[date_out(d) for d in next_dates(reminder, reminder.kind, subject, today)]
        if subject
        else [],
    )


@router.get("")
def list_reminders(
    today: Today = None, user: User = Depends(get_current_user), db: Session = Depends(get_db)
) -> list[ReminderOut]:
    """The signed-in user's reminders, newest first, each with its next dates."""
    rows = db.scalars(
        select(Reminder)
        .where(Reminder.user_id == user.id)
        .order_by(Reminder.created_at.desc(), Reminder.kind, Reminder.subject_id)
    ).all()
    # Load their saints and feasts in 2 queries, not 1 per reminder: _subject's
    # db.get then finds them in the session without asking the database again.
    # (The session only remembers rows something still holds: hence [loaded].)
    loaded: list[Saint | Feast] = []
    for model, kind in ((Saint, "saint"), (Feast, "feast")):
        ids = [r.subject_id for r in rows if r.kind == kind]
        if ids:
            loaded += db.scalars(select(model).where(model.id.in_(ids))).all()
    return [_out(db, r, _today(today)) for r in rows]


@router.put("/{kind}/{subject_id}")
def save_reminder(
    kind: ReminderKind,
    subject_id: SubjectId,
    body: ReminderIn,
    today: Today = None,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ReminderOut:
    """Adds the reminder, or changes it when the user already has one for it."""
    _check(db, kind, subject_id, body)
    key = (user.id, kind, subject_id)
    if db.get(Reminder, key) is None:
        count = db.scalar(select(func.count()).where(Reminder.user_id == user.id))
        if count >= MAX_REMINDERS:
            raise HTTPException(
                status.HTTP_409_CONFLICT, f"At most {MAX_REMINDERS} reminders. Remove one first."
            )
    # One statement that adds or changes ("upsert"): when the app sends the same
    # new reminder twice at once (a retry), the second changes the first instead
    # of failing on the duplicate key.
    values = body.model_dump()
    db.execute(
        insert(Reminder)
        .values(user_id=user.id, kind=kind, subject_id=subject_id, **values)
        .on_conflict_do_update(
            index_elements=["user_id", "kind", "subject_id"],
            set_={**values, "updated_at": func.clock_timestamp()},
        )
    )
    db.commit()
    reminder = db.get_one(Reminder, key, populate_existing=True)  # as saved, with updated_at
    return _out(db, reminder, _today(today))


@router.delete("/{kind}/{subject_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_reminder(
    kind: ReminderKind,
    subject_id: SubjectId,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> None:
    """Removes the reminder. Removing one that is already gone is fine too."""
    reminder = db.get(Reminder, (user.id, kind, subject_id))
    if reminder is not None:
        db.delete(reminder)
        db.commit()
