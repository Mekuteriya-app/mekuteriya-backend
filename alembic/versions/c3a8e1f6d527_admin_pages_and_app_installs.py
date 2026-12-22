"""admin pages and app installs

users.is_admin: may open the admin pages (set from the server's terminal).
admin_sessions: an admin signed in in a browser (only the token's SHA-256).
admin_actions: what an admin did and when.
app_installs: one row per phone with the app (a random id the app makes),
counted once however often it is opened; with an account if someone signed in.

Revision ID: c3a8e1f6d527
Revises: b7e4c2d9f013
Create Date: 2026-12-22 14:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'c3a8e1f6d527'
down_revision: Union[str, Sequence[str], None] = 'b7e4c2d9f013'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column(
        "users",
        sa.Column("is_admin", sa.Boolean(), server_default=sa.false(), nullable=False),
    )

    op.create_table(
        "admin_sessions",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("token_hash", sa.String(length=64), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("token_hash"),
    )
    op.create_index("ix_admin_sessions_user_id", "admin_sessions", ["user_id"])

    op.create_table(
        "admin_actions",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=True),
        sa.Column("action", sa.String(length=50), nullable=False),
        sa.Column("detail", sa.String(length=500), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_admin_actions_user_id", "admin_actions", ["user_id"])
    op.create_index("ix_admin_actions_created_at", "admin_actions", ["created_at"])

    op.create_table(
        "app_installs",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=True),
        sa.Column("app_version", sa.String(length=32), nullable=True),
        sa.Column("platform", sa.String(length=20), nullable=True),
        sa.Column(
            "first_seen", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "last_seen", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_app_installs_user_id", "app_installs", ["user_id"])
    op.create_index("ix_app_installs_first_seen", "app_installs", ["first_seen"])
    op.create_index("ix_app_installs_last_seen", "app_installs", ["last_seen"])


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_index("ix_app_installs_last_seen", table_name="app_installs")
    op.drop_index("ix_app_installs_first_seen", table_name="app_installs")
    op.drop_index("ix_app_installs_user_id", table_name="app_installs")
    op.drop_table("app_installs")
    op.drop_index("ix_admin_actions_created_at", table_name="admin_actions")
    op.drop_index("ix_admin_actions_user_id", table_name="admin_actions")
    op.drop_table("admin_actions")
    op.drop_index("ix_admin_sessions_user_id", table_name="admin_sessions")
    op.drop_table("admin_sessions")
    op.drop_column("users", "is_admin")
