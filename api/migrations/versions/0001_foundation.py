"""Every table of spec 4, and the categories."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql as pg

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None

# Default deductible %, in basis points. ONLY SUGGESTIONS, to check with the accountant (spec 9).
CATEGORIES = {
    "software": 10000,
    "hardware": 10000,
    "car_fuel": 5000,
    "phone_internet": 10000,
    "accountant": 10000,
    "insurance": 0,
    "consulting": 10000,
    "restaurants": 0,
    "taxes_contributions": 0,
    "other": 10000,
}

VAT_TREATMENTS = "'belgium', 'reverse_charge_eu', 'outside_eu', 'exempt'"


def _id() -> sa.Column:
    return sa.Column("id", sa.BigInteger, sa.Identity(always=True), primary_key=True)


def _time(name: str, **kwargs) -> sa.Column:
    return sa.Column(name, sa.DateTime(timezone=True), **kwargs)


def _now(name: str) -> sa.Column:
    return _time(name, nullable=False, server_default=sa.func.now())


def _ref(name: str, target: str, ondelete: str | None = None, **kwargs) -> sa.Column:
    return sa.Column(name, sa.BigInteger, sa.ForeignKey(target, ondelete=ondelete), **kwargs)


def _check(name: str, rule: str) -> sa.CheckConstraint:
    return sa.CheckConstraint(rule, name=name)


def _rate(name: str) -> sa.CheckConstraint:
    return _check(name, f"{name} BETWEEN 0 AND 10000")


def upgrade() -> None:
    categories = op.create_table(
        "categories", _id(),
        sa.Column("key", sa.Text, nullable=False, unique=True),
        sa.Column("default_deductible_bp", sa.Integer, nullable=False,
                  comment="Only a suggestion: to check with the accountant (spec 9)."),
        _rate("default_deductible_bp"),
    )
    op.create_table(
        "contacts", _id(),
        sa.Column("name", sa.LargeBinary, nullable=False),
        sa.Column("vat_number", sa.LargeBinary),
        sa.Column("vat_number_hash", sa.LargeBinary),
        sa.Column("country", sa.String(2)),
        _ref("default_category_id", "categories.id"),
        sa.Column("default_vat_treatment", sa.Text),
        sa.Column("default_deductible_bp", sa.Integer),
        _check("country", "country ~ '^[A-Z]{2}$'"),
        _check("default_vat_treatment", f"default_vat_treatment IN ({VAT_TREATMENTS})"),
        _rate("default_deductible_bp"),
    )
    op.create_index("ix_contacts_vat_number_hash", "contacts", ["vat_number_hash"], unique=True)
    op.create_table(
        "recurring_rules", _id(),
        sa.Column("direction", sa.Text, nullable=False),
        _ref("contact_id", "contacts.id", nullable=False),
        _ref("category_id", "categories.id", nullable=False),
        sa.Column("amount_cents", sa.BigInteger, nullable=False),
        sa.Column("frequency", sa.Text, nullable=False),
        sa.Column("next_date", sa.Date, nullable=False),
        sa.Column("active", sa.Boolean, nullable=False, server_default=sa.text("true")),
        _check("direction", "direction IN ('in', 'out')"),
        _check("frequency", "frequency IN ('monthly', 'quarterly', 'yearly')"),
    )
    op.create_table(
        "entries", _id(),
        sa.Column("direction", sa.Text, nullable=False),
        sa.Column("type", sa.Text, nullable=False),
        _ref("contact_id", "contacts.id", nullable=False),
        _ref("category_id", "categories.id", nullable=False),
        sa.Column("invoice_number", sa.LargeBinary),
        sa.Column("invoice_number_hash", sa.LargeBinary),
        sa.Column("invoice_date", sa.Date, nullable=False),
        sa.Column("due_date", sa.Date),
        sa.Column("paid_date", sa.Date),
        sa.Column("vat_treatment", sa.Text, nullable=False),
        sa.Column("currency", sa.String(3), nullable=False, server_default="EUR"),
        sa.Column("note", sa.LargeBinary),
        sa.Column("source", sa.Text, nullable=False),
        sa.Column("file_hash", sa.LargeBinary),
        _ref("recurring_rule_id", "recurring_rules.id", "SET NULL"),
        _now("created_at"), _now("updated_at"), _time("deleted_at"),
        _check("direction", "direction IN ('in', 'out')"),
        _check("type", "type IN ('invoice', 'credit_note', 'receipt')"),
        _check("vat_treatment", f"vat_treatment IN ({VAT_TREATMENTS})"),
        _check("source", "source IN ('xml', 'pdf', 'photo', 'manual')"),
        _check("currency", "currency = 'EUR'"),
    )
    for column in ("invoice_date", "invoice_number_hash", "file_hash", "contact_id"):
        op.create_index(f"ix_entries_{column}", "entries", [column])
    op.create_table(
        "entry_lines", _id(),
        _ref("entry_id", "entries.id", "CASCADE", nullable=False),
        sa.Column("net_cents", sa.BigInteger, nullable=False),
        sa.Column("vat_rate_bp", sa.Integer, nullable=False),
        sa.Column("vat_cents", sa.BigInteger, nullable=False),
        sa.Column("deductible_bp", sa.Integer, nullable=False),
        _rate("vat_rate_bp"), _rate("deductible_bp"),
    )
    op.create_index("ix_entry_lines_entry_id", "entry_lines", ["entry_id"])
    op.create_table(
        "drafts", _id(),
        sa.Column("extracted", sa.LargeBinary, nullable=False),
        sa.Column("flags", sa.LargeBinary, nullable=False),
        sa.Column("file_ref", sa.Text, comment="Random name in the memory-only folder."),
        _now("created_at"), _time("expires_at", nullable=False),
    )
    op.create_index("ix_drafts_expires_at", "drafts", ["expires_at"])
    op.create_table(
        "extraction_stats", _id(),
        _ref("entry_id", "entries.id", "CASCADE", nullable=False),
        sa.Column("input_type", sa.Text, nullable=False),
        sa.Column("field", sa.Text, nullable=False),
        sa.Column("status", sa.Text, nullable=False),
        sa.Column("changed", sa.Boolean, nullable=False),
        _check("input_type", "input_type IN ('xml', 'pdf', 'photo')"),
        _check("status", "status IN ('ok', 'flagged', 'missing')"),
        sa.UniqueConstraint("entry_id", "field"),
    )
    op.create_table(
        "users",
        sa.Column("id", sa.SmallInteger, primary_key=True, autoincrement=False, server_default="1"),
        sa.Column("email", sa.Text, nullable=False),
        sa.Column("password_hash", sa.Text, nullable=False),
        sa.Column("totp_secret", sa.LargeBinary, nullable=False),
        sa.Column("totp_last_step", sa.BigInteger, nullable=False, server_default="0"),
        sa.Column("theme", sa.Text, nullable=False, server_default="dark"),
        _now("created_at"), _time("activated_at", comment="Empty until the first authenticator code is confirmed."),
        _check("only_one", "id = 1"), _check("theme", "theme IN ('dark', 'light')"),
    )
    op.create_table(
        "recovery_codes", _id(),
        sa.Column("user_id", sa.SmallInteger, sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("code_hash", sa.Text, nullable=False),
        _time("used_at"),
    )
    op.create_table(
        "sessions",
        sa.Column("token_hash", sa.LargeBinary, primary_key=True),
        sa.Column("user_id", sa.SmallInteger, sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("stage", sa.Text, nullable=False),
        _now("created_at"), _time("expires_at", nullable=False),
        _check("stage", "stage IN ('setup', 'code', 'full')"),
    )
    guard = op.create_table(
        "sign_in_guard",
        sa.Column("id", sa.SmallInteger, primary_key=True, autoincrement=False),
        sa.Column("failures", sa.Integer, nullable=False, server_default="0"),
        _time("last_failure_at"), _time("blocked_until"),
        _check("only_one", "id = 1"),
    )
    op.create_table(
        "audit_log", _id(), _now("at"),
        sa.Column("event", sa.Text, nullable=False),
        sa.Column("ip", pg.INET),
        sa.Column("record_table", sa.Text),
        sa.Column("record_id", sa.BigInteger),
        sa.Column("fields", pg.ARRAY(sa.Text)),
    )
    op.create_index("ix_audit_log_at", "audit_log", ["at"])

    op.bulk_insert(categories, [{"key": key, "default_deductible_bp": rate} for key, rate in CATEGORIES.items()])
    op.bulk_insert(guard, [{"id": 1}])


def downgrade() -> None:
    for table in ("audit_log", "sign_in_guard", "sessions", "recovery_codes", "users", "extraction_stats", "drafts",
                  "entry_lines", "entries", "recurring_rules", "contacts", "categories"):
        op.drop_table(table)
