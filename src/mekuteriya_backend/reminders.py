"""A signed-in user's reminders, kept with the account.

The phone shows the notifications itself, so they work offline; it keeps its
own copy and syncs it here, so the reminders come back on a new phone.

    GET    /reminders                          the user's reminders, newest first
    PUT    /reminders/{kind}/{subject_id}      add one, or change it
    DELETE /reminders/{kind}/{subject_id}      remove one

PUT and DELETE can safely be sent twice (e.g. again after a lost connection).
"""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Path, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from mekuteriya_backend import ethiopian_calendar as ec
from mekuteriya_backend.database import get_db
from mekuteriya_backend.dependencies import get_current_user
from mekuteriya_backend.models import Feast, Reminder, Saint, User
from mekuteriya_backend.saints import this_year
from mekuteriya_backend.schemas import Localized, ReminderIn, ReminderKind, ReminderOut

router = APIRouter(prefix="/reminders", tags=["reminders"])

# Enough for every monthly saint, feast and fast, plus the user's own.
MAX_REMINDERS = 200

# Saint, feast and fast ids look like "st-michael"; the phone makes up custom
# ids the same way (e.g. a short random code).
SubjectId = Annotated[str, Path(pattern=r"^[a-z0-9][a-z0-9-]{0,79}$")]

def _fixed_fasts() -> dict[str, ec.Fast]:
    """The fasts that start on the same day every year (ጾመ ነቢያት, ጾመ ፍልሰታ).
    The others move with ፋሲካ or the weekday, so a reminder on a fixed day
    would be wrong in other years (the app leaves them out too)."""
    year = this_year()
    next_year = {f.id: f.start for f in ec.fasts(year + 1)}
    return {
        f.id: f
        for f in ec.fasts(year)
        if (f.start.month, f.start.day) == (next_year[f.id].month, next_year[f.id].day)
    }


def _name(db: Session, kind: str, subject_id: str, title: str | None) -> Localized | None:
    """What the reminder is for, in both languages; None when there is no such
    saint, feast or fast."""
    if kind == "custom":
        return Localized(am=title, en=title)
    if kind == "saint":
        saint = db.get(Saint, subject_id)
        return Localized(am=saint.name_am, en=saint.name_en) if saint else None
    if kind == "feast":
        feast = db.get(Feast, subject_id)
        return Localized(am=feast.name_am, en=feast.name_en) if feast else None
    fast = _fixed_fasts().get(subject_id)
    return Localized(am=fast.name_am, en=fast.name_en) if fast else None


def _check(db: Session, kind: str, subject_id: str, body: ReminderIn) -> None:
    """Stops reminders on a wrong day: the phone would remind of a saint or
    feast on a day that is not theirs."""

    def wrong(message: str) -> HTTPException:
        return HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, message)

    if (kind == "custom") != (body.title is not None):
        raise wrong("Only a custom reminder has a title, and it needs one.")
    if body.month is None and kind in ("feast", "fast"):
        raise wrong("Feasts and fasts come once a year: give their month.")

    if kind == "saint":
        saint = db.get(Saint, subject_id)
        if saint is None or saint.monthly_day is None:
            # saints without a monthly day have yearly feasts: remind of those
            raise wrong(f"No monthly saint {subject_id!r}.")
        if body.day != saint.monthly_day:
            raise wrong(f"{subject_id} is remembered on day {saint.monthly_day}, not {body.day}.")
    elif kind == "feast":
        feast = db.get(Feast, subject_id)
        if feast is None:
            raise wrong(f"No feast {subject_id!r} (feasts counted from ፋሲካ move every year).")
        if (body.month, body.day) != (feast.month, feast.day):
            raise wrong(f"{subject_id} is on {feast.month}/{feast.day}, not {body.month}/{body.day}.")
    elif kind == "fast":
        fast = _fixed_fasts().get(subject_id)
        if fast is None:
            raise wrong(f"No fast {subject_id!r} that starts on the same day every year.")
        if (body.month, body.day) != (fast.start.month, fast.start.day):
            raise wrong(
                f"{subject_id} starts on {fast.start.month}/{fast.start.day}, "
                f"not {body.month}/{body.day}."
            )

    if body.year is not None and body.month is not None:
        days = ec.days_in_month(body.year, body.month)
        if body.day > days:
            raise wrong(f"ጳጉሜን has only {days} days in {body.year}.")


def _out(db: Session, reminder: Reminder) -> ReminderOut:
    # A saint or feast later removed from the data keeps its reminder, without a name.
    name = _name(db, reminder.kind, reminder.subject_id, reminder.title)
    return ReminderOut(
        kind=reminder.kind,  # type: ignore[arg-type]  # the table only allows the 4 kinds
        subject_id=reminder.subject_id,
        name=name or Localized(am=None, en=None),
        month=reminder.month,
        year=reminder.year,
        day=reminder.day,
        lead_days=reminder.lead_days,
        hour=reminder.hour,
        minute=reminder.minute,
        enabled=reminder.enabled,
        updated_at=reminder.updated_at,
    )


@router.get("")
def list_reminders(
    user: User = Depends(get_current_user), db: Session = Depends(get_db)
) -> list[ReminderOut]:
    """The signed-in user's reminders, newest first."""
    rows = db.scalars(
        select(Reminder)
        .where(Reminder.user_id == user.id)
        .order_by(Reminder.created_at.desc(), Reminder.kind, Reminder.subject_id)
    )
    return [_out(db, r) for r in rows]


@router.put("/{kind}/{subject_id}")
def save_reminder(
    kind: ReminderKind,
    subject_id: SubjectId,
    body: ReminderIn,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ReminderOut:
    """Adds the reminder, or changes it when the user already has one for it."""
    _check(db, kind, subject_id, body)
    reminder = db.get(Reminder, (user.id, kind, subject_id))
    if reminder is None:
        count = db.scalar(select(func.count()).where(Reminder.user_id == user.id))
        if count >= MAX_REMINDERS:
            raise HTTPException(
                status.HTTP_409_CONFLICT, f"At most {MAX_REMINDERS} reminders. Remove one first."
            )
        reminder = Reminder(user_id=user.id, kind=kind, subject_id=subject_id)
        db.add(reminder)
    for field, value in body.model_dump().items():
        setattr(reminder, field, value)
    db.commit()
    db.refresh(reminder)  # updated_at comes from the database
    return _out(db, reminder)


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
