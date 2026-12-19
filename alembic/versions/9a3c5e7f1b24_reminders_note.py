"""a reminder's note

reminders.note: the user's own words for the notification (at most 200
characters, as in the app), e.g. "bring candles". Kept with the account, so
it is on every phone the user signs in on.

Revision ID: 9a3c5e7f1b24
Revises: 4f8d2b6a9e31
Create Date: 2026-12-19 10:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '9a3c5e7f1b24'
down_revision: Union[str, Sequence[str], None] = '4f8d2b6a9e31'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column("reminders", sa.Column("note", sa.String(length=200), nullable=True))


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_column("reminders", "note")
