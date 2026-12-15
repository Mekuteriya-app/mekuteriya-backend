"""Migrations that change data, run on real rows.

The first reminders table (2d32fd9edded) was pushed, so a database may hold
rows in its shape; deb5c099f0d6 converts them. This runs it on such rows, then
back, on the test database (empty between tests), and leaves it at head.
"""

import uuid

import pytest
from alembic.config import Config
from sqlalchemy import text

from alembic import command
from mekuteriya_backend.database import engine

FIRST_REMINDERS = "2d32fd9edded"


@pytest.fixture
def alembic():
    config = Config("alembic.ini")
    yield config
    command.upgrade(config, "head")  # even when the test fails


def _rows(connection, columns="subject_id, repeat, year, month, day"):
    return {
        row.subject_id: row
        for row in connection.execute(text(f"SELECT {columns} FROM reminders"))
    }


def test_reminders_from_the_first_version_get_their_repeat(alembic):
    user_id = uuid.uuid4()
    command.downgrade(alembic, FIRST_REMINDERS)
    try:
        with engine.begin() as connection:
            connection.execute(
                text("INSERT INTO users (id, email) VALUES (:id, 'old@example.com')"),
                {"id": user_id},
            )
            # (kind, subject_id, title, year, month, day) as the first version kept them
            old = [
                ("saint", "st-michael", None, None, None, 12),  # every month
                ("saint", "st-george", None, None, 8, 23),  # every year, ሚያዝያ
                ("feast", "meskel", None, None, 1, 17),  # every year
                ("feast", "genna", None, 2019, 4, 29),  # once
                ("custom", "x1", "Visit", None, 5, 3),  # every year
                ("custom", "x2", "Exam", 2019, 10, 1),  # once
                ("custom", "x3", "Fast", None, None, 7),  # every month
            ]
            for kind, subject_id, title, year, month, day in old:
                connection.execute(
                    text(
                        "INSERT INTO reminders (user_id, kind, subject_id, title, year,"
                        " month, day, lead_days, hour, minute, enabled)"
                        " VALUES (:u, :k, :s, :t, :y, :m, :d, 0, 7, 0, true)"
                    ),
                    {"u": user_id, "k": kind, "s": subject_id, "t": title,
                     "y": year, "m": month, "d": day},
                )

        command.upgrade(alembic, "head")
        with engine.connect() as connection:
            rows = _rows(connection)
        got = {s: (r.repeat, r.year, r.month, r.day) for s, r in rows.items()}
        assert got == {
            # saints and feasts: the day comes from the calendar now
            "st-michael": ("monthly", None, None, None),
            "st-george": ("yearly", None, 8, None),
            "meskel": ("yearly", None, None, None),
            "genna": ("once", 2019, None, None),
            # the user's own keep their day
            "x1": ("yearly", None, 5, 3),
            "x2": ("once", 2019, 10, 1),
            "x3": ("monthly", None, None, 7),
        }

        # And back: the user's own reminders survive; a daily one cannot.
        with engine.begin() as connection:
            connection.execute(
                text(
                    "INSERT INTO reminders (user_id, kind, subject_id, title, repeat,"
                    " lead_days, hour, minute, enabled)"
                    " VALUES (:u, 'custom', 'pray', 'Prayer', 'daily', 0, 6, 0, true)"
                ),
                {"u": user_id},
            )
        command.downgrade(alembic, FIRST_REMINDERS)
        with engine.connect() as connection:
            rows = _rows(connection, "subject_id, year, month, day")  # no repeat before
        assert {s: (r.year, r.month, r.day) for s, r in rows.items() if s.startswith("x")} == {
            "x1": (None, 5, 3),
            "x2": (2019, 10, 1),
            "x3": (None, None, 7),
        }
        assert "pray" not in rows
    finally:
        with engine.begin() as connection:
            connection.execute(text("DELETE FROM users WHERE id = :id"), {"id": user_id})
