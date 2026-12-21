"""Company settings, and what a draft needs from upload to saving."""

import sqlalchemy as sa
from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None

STATES = "'duplicate', 'waiting', 'reading', 'recognising', 'ready', 'failed'"


def upgrade() -> None:
    op.create_table(
        "company",
        sa.Column("id", sa.SmallInteger, primary_key=True, autoincrement=False, server_default="1"),
        sa.Column("name", sa.LargeBinary, nullable=False),
        sa.Column("vat_number", sa.LargeBinary, nullable=False),
        sa.Column("vat_number_hash", sa.LargeBinary, nullable=False),
        sa.CheckConstraint("id = 1", name="only_one"),
    )
    op.add_column("contacts", sa.Column("name_hash", sa.LargeBinary))
    op.create_index("ix_contacts_name_hash", "contacts", ["name_hash"])

    op.execute("DELETE FROM drafts")   # nothing could create one before this version
    op.add_column("drafts", sa.Column("file_name", sa.LargeBinary, nullable=False))
    op.add_column("drafts", sa.Column("file_hash", sa.LargeBinary, nullable=False))
    op.add_column("drafts", sa.Column("source", sa.Text, nullable=False))
    op.add_column("drafts", sa.Column("state", sa.Text, nullable=False))
    op.add_column("drafts", sa.Column("problem", sa.Text, comment="Why reading failed, as a key of the translations."))
    op.add_column("drafts", sa.Column("pages", sa.SmallInteger, nullable=False, server_default="0"))
    op.create_check_constraint("state", "drafts", f"state IN ({STATES})")
    op.create_check_constraint("source", "drafts", "source IN ('xml', 'pdf', 'photo')")

    op.drop_constraint(op.f("ck_extraction_stats_status"), "extraction_stats")
    op.create_check_constraint("status", "extraction_stats", "status IN ('ok', 'flagged', 'missing', 'calculated')")


def downgrade() -> None:
    op.execute("UPDATE extraction_stats SET status = 'flagged' WHERE status = 'calculated'")
    op.drop_constraint(op.f("ck_extraction_stats_status"), "extraction_stats")
    op.create_check_constraint("status", "extraction_stats", "status IN ('ok', 'flagged', 'missing')")
    for column in ("pages", "problem", "state", "source", "file_hash", "file_name"):
        op.drop_column("drafts", column)
    op.drop_index("ix_contacts_name_hash", "contacts")
    op.drop_column("contacts", "name_hash")
    op.drop_table("company")
