"""The tables of spec 4. Amounts in cents, rates in basis points (21% = 2100), times in UTC."""

from datetime import date, datetime

from sqlalchemy import (
    BigInteger, Boolean, CheckConstraint, Date, DateTime, ForeignKey, Identity, Index, Integer, LargeBinary, MetaData,
    SmallInteger, String, Text, UniqueConstraint, func, text,
)
from sqlalchemy.dialects.postgresql import ARRAY, INET
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from .crypto import Encrypted, EncryptedJson

DIRECTIONS = ("in", "out")
ENTRY_TYPES = ("invoice", "credit_note", "receipt")
VAT_TREATMENTS = ("belgium", "reverse_charge_eu", "outside_eu", "exempt")
VAT_HINTS = ("no_vat", "nothing_deducted", "charged_abroad")
SOURCES = ("xml", "pdf", "photo", "manual")
FREQUENCIES = ("monthly", "quarterly", "yearly")
STATUSES = ("ok", "flagged", "missing", "calculated", "known")   # known: a direction that comes from a known contact
DRAFT_STATES = ("duplicate", "waiting", "reading", "recognising", "ready", "failed")
STAGES = ("setup", "code", "full")
THEMES = ("dark", "light")
RUN_KINDS = ("backup", "check")
RUN_REASONS = ("night", "start", "asked", "retry", "restore", "week")
RUN_STATES = ("asked", "running", "done", "failed")
NAS_STATES = ("waiting", "done", "missed")


def one_of(column: str, values: tuple[str, ...]) -> CheckConstraint:
    return CheckConstraint(f"{column} IN ({', '.join(repr(v) for v in values)})", name=column)


def rate(column: str) -> CheckConstraint:
    return CheckConstraint(f"{column} BETWEEN 0 AND 10000", name=column)


class Base(DeclarativeBase):
    metadata = MetaData(naming_convention={
        "pk": "pk_%(table_name)s", "fk": "fk_%(table_name)s_%(column_0_name)s", "uq": "uq_%(table_name)s_%(column_0_name)s",
        "ix": "ix_%(table_name)s_%(column_0_name)s", "ck": "ck_%(table_name)s_%(constraint_name)s",
    })


def _id():
    return mapped_column(BigInteger, Identity(always=True), primary_key=True)


def _now(**kwargs):
    return mapped_column(DateTime(timezone=True), server_default=func.now(), **kwargs)


def _time(**kwargs):
    return mapped_column(DateTime(timezone=True), **kwargs)


class Category(Base):
    __tablename__ = "categories"
    __table_args__ = (rate("default_deductible_bp"),)
    id: Mapped[int] = _id()
    key: Mapped[str] = mapped_column(Text, unique=True)
    default_deductible_bp: Mapped[int] = mapped_column(
        Integer, comment="Only a suggestion: to check with the accountant (spec 9).")


class Company(Base):
    """The user's own company. It tells which side of an invoice is theirs."""

    __tablename__ = "company"
    __table_args__ = (CheckConstraint("id = 1", name="only_one"),)
    id: Mapped[int] = mapped_column(SmallInteger, primary_key=True, autoincrement=False, server_default="1")
    name: Mapped[str] = mapped_column(Encrypted("company.name"))
    vat_number: Mapped[str] = mapped_column(Encrypted("company.vat_number"))
    vat_number_hash: Mapped[bytes] = mapped_column(LargeBinary)


class Contact(Base):
    __tablename__ = "contacts"
    __table_args__ = (
        CheckConstraint("country ~ '^[A-Z]{2}$'", name="country"),
        one_of("default_vat_treatment", VAT_TREATMENTS),
        rate("default_deductible_bp"),
        Index("ix_contacts_vat_number_hash", "vat_number_hash", unique=True),
        Index("ix_contacts_name_hash", "name_hash"),
    )
    id: Mapped[int] = _id()
    name: Mapped[str] = mapped_column(Encrypted("contacts.name"))
    name_hash: Mapped[bytes | None] = mapped_column(LargeBinary)
    vat_number: Mapped[str | None] = mapped_column(Encrypted("contacts.vat_number"))
    vat_number_hash: Mapped[bytes | None] = mapped_column(LargeBinary)
    country: Mapped[str | None] = mapped_column(String(2))
    default_category_id: Mapped[int | None] = mapped_column(ForeignKey("categories.id"))
    default_vat_treatment: Mapped[str | None] = mapped_column(Text)
    default_deductible_bp: Mapped[int | None] = mapped_column(Integer)


class RecurringRule(Base):
    __tablename__ = "recurring_rules"
    __table_args__ = (one_of("direction", DIRECTIONS), one_of("frequency", FREQUENCIES))
    id: Mapped[int] = _id()
    direction: Mapped[str] = mapped_column(Text)
    contact_id: Mapped[int] = mapped_column(ForeignKey("contacts.id"))
    category_id: Mapped[int] = mapped_column(ForeignKey("categories.id"))
    amount_cents: Mapped[int] = mapped_column(BigInteger)
    frequency: Mapped[str] = mapped_column(Text)
    next_date: Mapped[date] = mapped_column(Date)
    active: Mapped[bool] = mapped_column(Boolean, server_default=text("true"))


class Entry(Base):
    __tablename__ = "entries"
    __table_args__ = (
        one_of("direction", DIRECTIONS), one_of("type", ENTRY_TYPES),
        one_of("vat_treatment", VAT_TREATMENTS), one_of("source", SOURCES),
        CheckConstraint("currency = 'EUR'", name="currency"),
        Index("ix_entries_invoice_date", "invoice_date"),
        Index("ix_entries_invoice_number_hash", "invoice_number_hash"),
        Index("ix_entries_file_hash", "file_hash"),
        Index("ix_entries_contact_id", "contact_id"),
    )
    id: Mapped[int] = _id()
    direction: Mapped[str] = mapped_column(Text)
    type: Mapped[str] = mapped_column(Text)
    contact_id: Mapped[int] = mapped_column(ForeignKey("contacts.id"))
    category_id: Mapped[int] = mapped_column(ForeignKey("categories.id"))
    invoice_number: Mapped[str | None] = mapped_column(Encrypted("entries.invoice_number"))
    invoice_number_hash: Mapped[bytes | None] = mapped_column(LargeBinary)
    invoice_date: Mapped[date] = mapped_column(Date)
    due_date: Mapped[date | None] = mapped_column(Date)
    paid_date: Mapped[date | None] = mapped_column(Date)
    vat_treatment: Mapped[str] = mapped_column(Text)
    currency: Mapped[str] = mapped_column(String(3), server_default="EUR")
    note: Mapped[str | None] = mapped_column(Encrypted("entries.note"))
    source: Mapped[str] = mapped_column(Text)
    file_hash: Mapped[bytes | None] = mapped_column(LargeBinary)
    recurring_rule_id: Mapped[int | None] = mapped_column(ForeignKey("recurring_rules.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = _now()
    updated_at: Mapped[datetime] = _now(onupdate=func.now())
    deleted_at: Mapped[datetime | None] = _time()


class EntryLine(Base):
    """Amounts are negative on credit notes."""

    __tablename__ = "entry_lines"
    __table_args__ = (rate("vat_rate_bp"), rate("deductible_bp"), Index("ix_entry_lines_entry_id", "entry_id"))
    id: Mapped[int] = _id()
    entry_id: Mapped[int] = mapped_column(ForeignKey("entries.id", ondelete="CASCADE"))
    net_cents: Mapped[int] = mapped_column(BigInteger)
    vat_rate_bp: Mapped[int] = mapped_column(Integer)
    vat_cents: Mapped[int] = mapped_column(BigInteger)
    deductible_bp: Mapped[int] = mapped_column(Integer)


class Draft(Base):
    __tablename__ = "drafts"
    __table_args__ = (one_of("state", DRAFT_STATES), one_of("source", SOURCES[:3]), Index("ix_drafts_expires_at", "expires_at"))
    id: Mapped[int] = _id()
    extracted: Mapped[dict] = mapped_column(EncryptedJson("drafts.extracted"))
    flags: Mapped[dict] = mapped_column(EncryptedJson("drafts.flags"))
    file_ref: Mapped[str | None] = mapped_column(Text, comment="Random name in the memory-only folder.")
    file_name: Mapped[str] = mapped_column(Encrypted("drafts.file_name"))
    file_hash: Mapped[bytes] = mapped_column(LargeBinary)
    source: Mapped[str] = mapped_column(Text)
    state: Mapped[str] = mapped_column(Text)
    problem: Mapped[str | None] = mapped_column(Text, comment="Why reading failed, as a key of the translations.")
    pages: Mapped[int] = mapped_column(SmallInteger, server_default="0")
    created_at: Mapped[datetime] = _now()
    expires_at: Mapped[datetime] = _time()


class ExtractionStat(Base):
    """One row per field of an extracted entry. Never a value (spec 3.5)."""

    __tablename__ = "extraction_stats"
    __table_args__ = (
        one_of("input_type", SOURCES[:3]), one_of("status", STATUSES),
        UniqueConstraint("entry_id", "field"),
    )
    id: Mapped[int] = _id()
    entry_id: Mapped[int] = mapped_column(ForeignKey("entries.id", ondelete="CASCADE"))
    input_type: Mapped[str] = mapped_column(Text)
    field: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(Text)
    changed: Mapped[bool] = mapped_column(Boolean)


class User(Base):
    """The only account. `id` can only be 1, so the database itself refuses a second one."""

    __tablename__ = "users"
    __table_args__ = (CheckConstraint("id = 1", name="only_one"), one_of("theme", THEMES))
    id: Mapped[int] = mapped_column(SmallInteger, primary_key=True, autoincrement=False, server_default="1")
    email: Mapped[str] = mapped_column(Text)
    password_hash: Mapped[str] = mapped_column(Text)
    totp_secret: Mapped[str] = mapped_column(Encrypted("users.totp_secret"))
    totp_last_step: Mapped[int] = mapped_column(BigInteger, server_default="0")
    theme: Mapped[str] = mapped_column(Text, server_default="dark")
    start_date: Mapped[date | None] = mapped_column(Date, comment="The day from which Kwart is used for real (spec 5.6).")
    created_at: Mapped[datetime] = _now()
    activated_at: Mapped[datetime | None] = _time(comment="Empty until the first authenticator code is confirmed.")


class RecoveryCode(Base):
    __tablename__ = "recovery_codes"
    id: Mapped[int] = _id()
    user_id: Mapped[int] = mapped_column(SmallInteger, ForeignKey("users.id", ondelete="CASCADE"))
    code_hash: Mapped[str] = mapped_column(Text)
    used_at: Mapped[datetime | None] = _time()


class Session(Base):
    """`setup` and `code` are the steps before sign-in is complete. They open nothing but the next step."""

    __tablename__ = "sessions"
    __table_args__ = (one_of("stage", STAGES),)
    token_hash: Mapped[bytes] = mapped_column(LargeBinary, primary_key=True)
    user_id: Mapped[int] = mapped_column(SmallInteger, ForeignKey("users.id", ondelete="CASCADE"))
    stage: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = _now()
    expires_at: Mapped[datetime] = _time()


class SignInGuard(Base):
    """One row that counts failures, whatever email was typed, so it says nothing about which one exists."""

    __tablename__ = "sign_in_guard"
    __table_args__ = (CheckConstraint("id = 1", name="only_one"),)
    id: Mapped[int] = mapped_column(SmallInteger, primary_key=True, autoincrement=False)
    failures: Mapped[int] = mapped_column(Integer, server_default="0")
    last_failure_at: Mapped[datetime | None] = _time()
    blocked_until: Mapped[datetime | None] = _time()


class AuditLog(Base):
    """What happened and when. Names of changed fields only, never values, passwords or codes."""

    __tablename__ = "audit_log"
    __table_args__ = (Index("ix_audit_log_at", "at"),)
    id: Mapped[int] = _id()
    at: Mapped[datetime] = _now()
    event: Mapped[str] = mapped_column(Text)
    ip: Mapped[str | None] = mapped_column(INET)
    record_table: Mapped[str | None] = mapped_column(Text)
    record_id: Mapped[int | None] = mapped_column(BigInteger)
    fields: Mapped[list[str] | None] = mapped_column(ARRAY(Text))


class BackupRun(Base):
    """One row per backup and per check. The service writes them, and the app only adds the ones the user asks for."""

    __tablename__ = "backup_runs"
    __table_args__ = (one_of("kind", RUN_KINDS), one_of("reason", RUN_REASONS), one_of("state", RUN_STATES), one_of("nas", NAS_STATES))
    id: Mapped[int] = _id()
    kind: Mapped[str] = mapped_column(Text)
    reason: Mapped[str] = mapped_column(Text)
    state: Mapped[str] = mapped_column(Text)   # of the local copy, or of the check
    started_at: Mapped[datetime] = _time()
    finished_at: Mapped[datetime | None] = _time()
    file_name: Mapped[str | None] = mapped_column(Text)
    size_bytes: Mapped[int | None] = mapped_column(BigInteger)
    nas: Mapped[str | None] = mapped_column(Text)   # empty for a check, and for a copy that isn't meant for the NAS
    problem: Mapped[str | None] = mapped_column(Text, comment="What went wrong, as a key of the translations.")


class VatReminder(Base):
    """A quarter whose VAT return the user marked as done, so the reminder about it stays away."""

    __tablename__ = "vat_reminders"
    __table_args__ = (CheckConstraint("quarter ~ '^[0-9]{4}-Q[1-4]$'", name="quarter"),)
    quarter: Mapped[str] = mapped_column(String(7), primary_key=True)
    done_at: Mapped[datetime] = _time()


class VatHintSeen(Base):
    """A hint of the VAT page that the user marked as right. It comes back when the entry changes."""

    __tablename__ = "vat_hints_seen"
    __table_args__ = (one_of("hint", VAT_HINTS),)
    entry_id: Mapped[int] = mapped_column(ForeignKey("entries.id", ondelete="CASCADE"), primary_key=True)
    hint: Mapped[str] = mapped_column(Text, primary_key=True)
    seen_at: Mapped[datetime] = _time()
