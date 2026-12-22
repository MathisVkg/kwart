"""Hints of the VAT page that the user marked as right. What is proposed for a contact comes from its latest entry."""

import sqlalchemy as sa
from alembic import op

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "vat_hints_seen",
        sa.Column("entry_id", sa.BigInteger, sa.ForeignKey("entries.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("hint", sa.Text, primary_key=True),
        sa.Column("seen_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("hint IN ('no_vat', 'nothing_deducted', 'charged_abroad')", name="hint"),
    )
    # Until now it was what was saved last, also when that was corrected in another entry or deleted since.
    op.execute("""
        UPDATE contacts SET default_category_id = latest.category_id, default_vat_treatment = latest.vat_treatment,
                            default_deductible_bp = CASE WHEN latest.direction = 'out' THEN latest.deductible_bp END
        FROM contacts AS every
        LEFT JOIN LATERAL (
            SELECT entries.category_id, entries.vat_treatment, entries.direction, entry_lines.deductible_bp
            FROM entries JOIN entry_lines ON entry_lines.entry_id = entries.id
            WHERE entries.contact_id = every.id AND entries.deleted_at IS NULL
            ORDER BY entries.id DESC, abs(entry_lines.net_cents) DESC, entry_lines.id LIMIT 1
        ) AS latest ON true
        WHERE contacts.id = every.id""")


def downgrade() -> None:
    op.drop_table("vat_hints_seen")
