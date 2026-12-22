"""admin password separate from the app password

The admin pages get their own password (users.admin_password_hash), set only
from the terminal (make_admin). Admins of today keep signing in with the
password they use now: it is copied once, and from then on the app's password
and the admin's are separate.

Revision ID: e1bc72b317a8
Revises: 7c2e9f4a1b83
Create Date: 2026-12-22 21:48:31.019475

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'e1bc72b317a8'
down_revision: Union[str, Sequence[str], None] = '7c2e9f4a1b83'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("users", sa.Column("admin_password_hash", sa.String(), nullable=True))
    op.execute("UPDATE users SET admin_password_hash = password_hash WHERE is_admin")


def downgrade() -> None:
    op.drop_column("users", "admin_password_hash")
