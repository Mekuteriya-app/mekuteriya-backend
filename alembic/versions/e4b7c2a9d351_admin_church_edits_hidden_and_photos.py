"""admin church edits, hidden and photos

churches.hidden: an admin hid it; the app doesn't show it.
church_edits: what the admin changed on a church, put back on top of each new
OpenStreetMap load.
church_photos: the photos the admin adds (JPEG in the database, as the server's
disk is wiped on every deploy).

Revision ID: e4b7c2a9d351
Revises: d91f4b7a2c68
Create Date: 2026-12-22 19:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


# revision identifiers, used by Alembic.
revision: str = 'e4b7c2a9d351'
down_revision: Union[str, Sequence[str], None] = 'd91f4b7a2c68'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column(
        "churches", sa.Column("hidden", sa.Boolean(), server_default="false", nullable=False)
    )
    op.create_table(
        "church_edits",
        sa.Column("church_id", sa.String(length=40), nullable=False),
        sa.Column(
            "fields", postgresql.JSONB(astext_type=sa.Text()), server_default="{}", nullable=False
        ),
        sa.Column("hidden", sa.Boolean(), server_default="false", nullable=False),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False
        ),
        sa.Column("updated_by", sa.Uuid(), nullable=True),
        sa.ForeignKeyConstraint(["updated_by"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("church_id"),
    )
    op.create_table(
        "church_photos",
        sa.Column("church_id", sa.String(length=40), nullable=False),
        sa.Column("jpeg", sa.LargeBinary(), nullable=False),
        sa.Column("width", sa.Integer(), nullable=False),
        sa.Column("height", sa.Integer(), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False
        ),
        sa.PrimaryKeyConstraint("church_id"),
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_table("church_photos")
    op.drop_table("church_edits")
    op.drop_column("churches", "hidden")
