"""The start date of spec 5.6, empty until the user chooses one. Directions that come from a known contact are recorded as such."""

import sqlalchemy as sa
from alembic import op

revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None

READ = "'ok', 'flagged', 'missing', 'calculated'"


def _statuses(values: str) -> None:
    op.drop_constraint(op.f("ck_extraction_stats_status"), "extraction_stats", type_="check")
    op.create_check_constraint(op.f("ck_extraction_stats_status"), "extraction_stats", f"status IN ({values})")


def upgrade() -> None:
    op.add_column("users", sa.Column("start_date", sa.Date, comment="The day from which Kwart is used for real (spec 5.6)."))
    _statuses(f"{READ}, 'known'")


def downgrade() -> None:
    op.execute("UPDATE extraction_stats SET status = 'flagged' WHERE status = 'known'")
    _statuses(READ)
    op.drop_column("users", "start_date")
