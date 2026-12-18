"""saints also remembered on a monthly day

A saint may be remembered every month on a day that already has its monthly
saint (one of the 30): Abune Estinfase Kristos on the 9th, with St. Thomas.
Such a saint shows in that day's list, but the day's saint stays the one of
the 30.

Revision ID: 7c1e2a9b4d10
Revises: deb5c099f0d6
Create Date: 2026-12-17 15:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '7c1e2a9b4d10'
down_revision: Union[str, Sequence[str], None] = 'deb5c099f0d6'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column("saints", sa.Column("also_monthly_day", sa.Integer(), nullable=True))
    op.create_check_constraint(
        "saints_also_monthly_day_range", "saints", "also_monthly_day BETWEEN 1 AND 30"
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_constraint("saints_also_monthly_day_range", "saints", type_="check")
    op.drop_column("saints", "also_monthly_day")
