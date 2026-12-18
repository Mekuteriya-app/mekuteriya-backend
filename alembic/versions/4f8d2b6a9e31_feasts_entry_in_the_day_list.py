"""a feast's entry in the day's Synaxarium list

feasts.position: the entry of the day's list that is this feast
(commemorations.position), e.g. "የጌታችን ጥምቀት" on ጥር 11 for Timket. That
entry is shown as a feast (bold, with a candle) even when its name does not
say "በዓል".

Revision ID: 4f8d2b6a9e31
Revises: 7c1e2a9b4d10
Create Date: 2026-12-18 12:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '4f8d2b6a9e31'
down_revision: Union[str, Sequence[str], None] = '7c1e2a9b4d10'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column("feasts", sa.Column("position", sa.Integer(), nullable=True))


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_column("feasts", "position")
