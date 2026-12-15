"""reminders repeat daily weekly and calendar dates

A reminder now says how it repeats (daily and weekly are new, for prayer
hours), and feasts and fasts no longer keep a month and day: the server works
out their date in each year, because many of them move with ፋሲካ.

Revision ID: deb5c099f0d6
Revises: 2d32fd9edded
Create Date: 2026-12-15 15:52:19.737820

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'deb5c099f0d6'
down_revision: Union[str, Sequence[str], None] = '2d32fd9edded'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column("reminders", sa.Column("repeat", sa.String(length=10), nullable=True))
    op.add_column("reminders", sa.Column("weekday", sa.Integer(), nullable=True))
    op.alter_column("reminders", "day", existing_type=sa.INTEGER(), nullable=True)
    op.drop_constraint("reminders_year_needs_month", "reminders", type_="check")

    # Existing rows: how they repeated followed from month and year.
    op.execute(
        """
        UPDATE reminders SET repeat = CASE
            WHEN year IS NOT NULL THEN 'once'
            WHEN month IS NOT NULL THEN 'yearly'
            ELSE 'monthly' END
        """
    )
    # The calendar gives these now: a saint's day, a feast's or fast's date.
    op.execute("UPDATE reminders SET day = NULL WHERE kind <> 'custom'")
    op.execute("UPDATE reminders SET month = NULL WHERE kind IN ('feast', 'fast')")
    op.alter_column("reminders", "repeat", existing_type=sa.String(length=10), nullable=False)

    op.create_check_constraint(
        "reminders_repeat", "reminders", "repeat IN ('daily', 'weekly', 'monthly', 'yearly', 'once')"
    )
    op.create_check_constraint(
        "reminders_weekday", "reminders", "(repeat = 'weekly') = (weekday IS NOT NULL)"
    )
    op.create_check_constraint("reminders_weekday_range", "reminders", "weekday BETWEEN 1 AND 7")
    op.create_check_constraint(
        "reminders_once_year", "reminders", "(repeat = 'once') = (year IS NOT NULL)"
    )


def downgrade() -> None:
    """Downgrade schema.

    The old table cannot hold daily or weekly reminders, fasts, or feasts that
    move with ፋሲካ: those reminders are deleted.
    """
    for name in (
        "reminders_once_year", "reminders_weekday_range", "reminders_weekday", "reminders_repeat"
    ):
        op.drop_constraint(name, "reminders", type_="check")
    op.execute("DELETE FROM reminders WHERE repeat IN ('daily', 'weekly') OR kind = 'fast'")
    op.execute(
        "UPDATE reminders r SET day = s.monthly_day FROM saints s"
        " WHERE r.kind = 'saint' AND s.id = r.subject_id"
    )
    op.execute(
        "UPDATE reminders r SET month = f.month, day = f.day FROM feasts f"
        " WHERE r.kind = 'feast' AND f.id = r.subject_id"
    )
    op.execute("DELETE FROM reminders WHERE day IS NULL")
    op.create_check_constraint(
        "reminders_year_needs_month", "reminders", "year IS NULL OR month IS NOT NULL"
    )
    op.alter_column("reminders", "day", existing_type=sa.INTEGER(), nullable=False)
    op.drop_column("reminders", "weekday")
    op.drop_column("reminders", "repeat")
