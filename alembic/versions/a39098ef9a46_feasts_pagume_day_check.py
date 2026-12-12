"""feasts pagume day check

Revision ID: a39098ef9a46
Revises: 22f70f25f37c
Create Date: 2026-12-10 23:35:09.593858

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'a39098ef9a46'
down_revision: Union[str, Sequence[str], None] = '22f70f25f37c'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """ጳጉሜን has 5 or 6 days: refuse feasts on ጳጉሜን 7-30."""
    op.create_check_constraint("feasts_pagume_day", "feasts", "month < 13 OR day <= 6")


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_constraint("feasts_pagume_day", "feasts", type_="check")
