"""The quarters whose VAT return the user marked as done."""

import sqlalchemy as sa
from alembic import op

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "vat_reminders",
        sa.Column("quarter", sa.String(7), primary_key=True),
        sa.Column("done_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("quarter ~ '^[0-9]{4}-Q[1-4]$'", name="quarter"),
    )


def downgrade() -> None:
    op.drop_table("vat_reminders")
