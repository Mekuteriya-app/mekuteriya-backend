"""The words church search looks through (names, area, city, the saint's
names), kept a few minutes in memory: each search would otherwise read all
~5,400 churches from the database. Any change to churches forgets them at once
(an admin's edit, hiding, a load), so a search never finds a church that was
just hidden (the results are checked again in the database anyway).

The memory is each server process's own. Render runs one process, so a change
is found at once. With several (deploy/mekuteriya.service has --workers 2), the
other process may still use its copy: a church added or renamed there can take
up to KEEP_FOR to be found by search (a hidden one is still never shown)."""

import time

from sqlalchemy import event, select
from sqlalchemy.orm import Session

from mekuteriya_backend.models import Church, Saint
from mekuteriya_backend.search_text import Forms, field_forms

KEEP_FOR = 300.0  # seconds

_kept: tuple[float, list[tuple[str, Forms]]] | None = None


def _forget(*_: object) -> None:
    global _kept
    _kept = None


def forget_search_names(db: Session) -> None:
    """Forgets the names now, and again once [db]'s change is saved: a search
    in between still reads the old churches and would keep them KEEP_FOR."""
    _forget()
    # Not once=True: a used once-listener stays registered and blocks a new one.
    if not event.contains(db, "after_commit", _forget):
        event.listen(db, "after_commit", _forget)


def names_to_search(db: Session) -> list[tuple[str, Forms]]:
    """(church id, its words made ready to compare), for each church the app shows."""
    global _kept
    now = time.monotonic()
    if _kept is not None and now - _kept[0] < KEEP_FOR:
        return _kept[1]
    saints = {
        id_: (am, en) for id_, am, en in db.execute(select(Saint.id, Saint.name_am, Saint.name_en))
    }
    rows = db.execute(
        select(
            Church.id, Church.name_am, Church.name_en, Church.area_am, Church.area_en,
            Church.city, Church.dedicated_to,
        ).where(Church.hidden.is_(False))
    )
    names = [
        (row.id, field_forms((row.name_am, row.name_en, row.area_am, row.area_en, row.city,
                              *saints.get(row.dedicated_to, ()))))
        for row in rows
    ]
    _kept = (now, names)
    return names
