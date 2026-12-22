"""What happened with each backup and each check."""

import sqlalchemy as sa
from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    time = lambda name, **kwargs: sa.Column(name, sa.DateTime(timezone=True), **kwargs)  # noqa: E731
    op.create_table(
        "backup_runs",
        sa.Column("id", sa.BigInteger, sa.Identity(always=True), primary_key=True),
        sa.Column("kind", sa.Text, nullable=False),
        sa.Column("reason", sa.Text, nullable=False),
        sa.Column("state", sa.Text, nullable=False),
        time("started_at", nullable=False), time("finished_at"),
        sa.Column("file_name", sa.Text),
        sa.Column("size_bytes", sa.BigInteger),
        sa.Column("nas", sa.Text),
        sa.Column("problem", sa.Text, comment="What went wrong, as a key of the translations."),
        sa.CheckConstraint("kind IN ('backup', 'check')", name="kind"),
        sa.CheckConstraint("reason IN ('night', 'start', 'asked', 'retry', 'restore', 'week')", name="reason"),
        sa.CheckConstraint("state IN ('asked', 'running', 'done', 'failed')", name="state"),
        sa.CheckConstraint("nas IN ('waiting', 'done', 'missed')", name="nas"),
    )


def downgrade() -> None:
    op.drop_table("backup_runs")
