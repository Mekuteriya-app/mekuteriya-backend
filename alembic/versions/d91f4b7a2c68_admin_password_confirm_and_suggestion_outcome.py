"""admin password confirm and suggestion outcome

admin_sessions.confirmed_at: when the admin last typed their password; a
change asks for it again once that is older than 15 minutes.
church_suggestions.decided_at, church_id: when an admin approved or rejected
it, and the church it became.

Revision ID: d91f4b7a2c68
Revises: c3a8e1f6d527
Create Date: 2026-12-22 18:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'd91f4b7a2c68'
down_revision: Union[str, Sequence[str], None] = 'c3a8e1f6d527'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column(
        "admin_sessions", sa.Column("confirmed_at", sa.DateTime(timezone=True), nullable=True)
    )
    op.add_column(
        "church_suggestions", sa.Column("decided_at", sa.DateTime(timezone=True), nullable=True)
    )
    op.add_column("church_suggestions", sa.Column("church_id", sa.String(length=80), nullable=True))


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_column("church_suggestions", "church_id")
    op.drop_column("church_suggestions", "decided_at")
    op.drop_column("admin_sessions", "confirmed_at")
