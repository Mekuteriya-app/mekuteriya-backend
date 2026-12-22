"""feast and fast changes in text_edits

The admin's changes to feasts (names, date, on the calendar) and fasts (names,
the book's text) are kept in text_edits too, like the saints'.

Revision ID: 7c2e9f4a1b83
Revises: 0fa87d1cc97d
Create Date: 2026-12-22 21:00:00.000000

"""
from typing import Sequence, Union

from alembic import op


# revision identifiers, used by Alembic.
revision: str = '7c2e9f4a1b83'
down_revision: Union[str, Sequence[str], None] = '0fa87d1cc97d'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.drop_constraint("text_edits_target", "text_edits", type_="check")
    op.create_check_constraint(
        "text_edits_target", "text_edits", "target IN ('saint', 'story', 'feast', 'fast')"
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.execute("DELETE FROM text_edits WHERE target IN ('feast', 'fast')")
    op.drop_constraint("text_edits_target", "text_edits", type_="check")
    op.create_check_constraint("text_edits_target", "text_edits", "target IN ('saint', 'story')")
