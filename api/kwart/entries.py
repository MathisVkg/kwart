"""Entries (spec 4 and 5): saving them from a document or by hand, finding, correcting, deleting and restoring them."""

import re
from collections.abc import Iterable
from datetime import date, datetime, timedelta
from typing import Literal

from pydantic import BaseModel, Field, field_validator
from sqlalchemy import delete, func, select, update
from sqlalchemy.orm import Session as Db

from .crypto import invoice_number_hash, name_hash, vat_hash
from .extraction.parse import fold, normalise_vat
from .extraction.rules import plain_name
from .extraction.validate import TOLERANCE
from .figures import vat_lines, without_vat
from .jobs import KEEP_DELETED, today
from .models import AuditLog, Category, Contact, Entry, EntryLine, ExtractionStat, RecurringRule, VatHintSeen

LIMIT = 10**11   # one billion euros, in cents
FIRST, LAST = date(2000, 1, 1), date(2100, 1, 1)


class Problem(Exception):
    """Something the user can solve. The key of its text, and sometimes more."""

    def __init__(self, key: str, status: int = 422, **more):
        super().__init__(key)
        self.key, self.status, self.more = key, status, more


# --- What the forms send ----------------------------------------------------

class NewLine(BaseModel):
    net: int = Field(strict=True, ge=-LIMIT, le=LIMIT)
    rate: int = Field(strict=True, ge=0, le=10000)
    vat: int = Field(strict=True, ge=-LIMIT, le=LIMIT)
    deductible: int = Field(strict=True, ge=0, le=10000)


class NewEntry(BaseModel):
    """The same for a review, a manual entry and a correction. Amounts as printed: a credit note is made negative here."""

    direction: str = Field(pattern="^(in|out)$")
    type: str = Field(pattern="^(invoice|credit_note|receipt)$")
    name: str = Field(min_length=1, max_length=200)
    vat_number: str | None = Field(None, max_length=40)
    country: str | None = Field(None, pattern="^[A-Z]{2}$")
    invoice_number: str | None = Field(None, max_length=100)
    invoice_date: date = Field(ge=FIRST, le=LAST)
    due_date: date | None = Field(None, ge=FIRST, le=LAST)
    paid_date: date | None = Field(None, ge=FIRST, le=LAST)
    category: str = Field(max_length=50)
    vat_treatment: str = Field(pattern="^(belgium|reverse_charge_eu|outside_eu|exempt)$")
    currency: str = Field(max_length=10)
    note: str | None = Field(None, max_length=2000)
    lines: list[NewLine] = Field(min_length=1, max_length=20)
    total: int = Field(strict=True, ge=0, le=LIMIT)
    confirmed: list[str] = Field(default=[], max_length=20)
    duplicate_ok: bool = False

    @field_validator("name", "vat_number", "country", "invoice_number", mode="before")
    @classmethod
    def _trim(cls, value):
        return (" ".join(value.split()) or None) if isinstance(value, str) else value

    @field_validator("note", mode="before")
    @classmethod
    def _trim_note(cls, value):   # a note keeps its lines
        return (value.replace("\r\n", "\n").strip() or None) if isinstance(value, str) else value


# --- Contacts ---------------------------------------------------------------

def hash_name(name: str) -> bytes:
    return name_hash(plain_name(name) or " ".join(fold(name).split()))


def find_contact(db: Db, vat: str | None, name: str | None) -> Contact | None:
    """By VAT number, otherwise by name. A name that belongs to another VAT number isn't the same contact."""
    if vat and (found := db.scalar(select(Contact).where(Contact.vat_number_hash == vat_hash(normalise_vat(vat))))):
        return found
    if not name:
        return None
    query = select(Contact).where(Contact.name_hash == hash_name(name)).order_by(Contact.id.desc())
    return db.scalar((query.where(Contact.vat_number_hash.is_(None)) if vat else query).limit(1))


def memory(db: Db, contact: Contact | None) -> dict:
    """What is proposed for a contact."""
    category = contact and contact.default_category_id and db.get(Category, contact.default_category_id)
    return {"category": category.key if category else None, "vat_treatment": contact and contact.default_vat_treatment,
            "deductible": contact and contact.default_deductible_bp}


def sides_of(db: Db, contact_id: int) -> set[str]:
    """Whether a contact pays, is paid, or both."""
    return set(db.scalars(select(Entry.direction).where(Entry.contact_id == contact_id, Entry.deleted_at.is_(None)).distinct()))


def contacts(db: Db) -> list[dict]:
    """To suggest while a name is typed, with what was used last."""
    keys = {c.id: c.key for c in db.scalars(select(Category))}
    return sorted(({
        "id": c.id, "name": c.name, "vat_number": c.vat_number, "country": c.country, "category": keys.get(c.default_category_id),
        "vat_treatment": c.default_vat_treatment, "deductible": c.default_deductible_bp,
    } for c in db.scalars(select(Contact))), key=lambda c: fold(c["name"]))


def categories(db: Db) -> list[dict]:
    return [{"key": c.key, "deductible": c.default_deductible_bp} for c in db.scalars(select(Category).order_by(Category.id))]


def set_category(db: Db, key: str, deductible: int, ip: str | None) -> None:
    """Only what is suggested from now on. Saved entries keep their own percentage, on each of their lines."""
    category = db.scalar(select(Category).where(Category.key == key).with_for_update())
    if category is None:
        raise Problem("category", 404)
    if category.default_deductible_bp != deductible:
        category.default_deductible_bp = deductible
        db.add(AuditLog(event="category_changed", ip=ip, record_table="categories", record_id=category.id, fields=["default_deductible_bp"]))
    db.commit()


def _set_vat(contact: Contact, vat: str | None) -> None:
    contact.vat_number = normalise_vat(vat) if vat else None
    contact.vat_number_hash = vat_hash(contact.vat_number) if contact.vat_number else None


def _new_contact(db: Db, new: NewEntry) -> Contact:
    db.add(contact := Contact(name=new.name, name_hash=hash_name(new.name)))
    return contact


def _uses(db: Db, contact_id: int, but: int) -> int:
    """How many other entries have this contact, deleted ones included: they can still be restored."""
    return db.scalar(select(func.count(Entry.id)).where(Entry.contact_id == contact_id, Entry.id != but))


def _corrected_contact(db: Db, entry: Entry, new: NewEntry) -> Contact:
    """A correction of the name or country belongs to the contact, so it shows on all its entries. Another VAT number is another company."""
    current = db.get(Contact, entry.contact_id)
    found = find_contact(db, new.vat_number, new.name)
    if found is None and not _uses(db, current.id, entry.id):
        found = current
        _set_vat(current, new.vat_number)
    if found is None:
        found = _new_contact(db, new)
    if found is current:
        current.name, current.name_hash, current.country = new.name, hash_name(new.name), new.country
        if not new.vat_number:
            _set_vat(current, None)
    return found


def _drop_unused(db: Db, contact_id: int) -> None:
    """A contact that was only a typing error isn't suggested later."""
    rules = db.scalar(select(func.count(RecurringRule.id)).where(RecurringRule.contact_id == contact_id))
    if not rules and not _uses(db, contact_id, 0):
        db.execute(delete(Contact).where(Contact.id == contact_id))


# --- Duplicates -------------------------------------------------------------

def _latest_live(query):
    return query.where(Entry.deleted_at.is_(None)).order_by(Entry.id.desc()).limit(1)


def entry_with_file(db: Db, digest: bytes | None) -> Entry | None:
    return digest and db.scalar(_latest_live(select(Entry).where(Entry.file_hash == digest)))


def same_invoice(db: Db, contact: Contact | None, number: str | None, but: int = 0) -> Entry | None:
    if not contact or not contact.id or not number:
        return None
    return db.scalar(_latest_live(select(Entry).where(
        Entry.contact_id == contact.id, Entry.invoice_number_hash == invoice_number_hash(number), Entry.id != but)))


def known(db: Db, entry: Entry, reason: str) -> dict:
    """What the question about a duplicate shows."""
    total = db.scalar(select(func.sum(EntryLine.net_cents + EntryLine.vat_cents)).where(EntryLine.entry_id == entry.id))
    return {"kind": "entry", "id": entry.id, "reason": reason, "date": entry.invoice_date.isoformat(), "total": int(total)}


def _ask_about(db: Db, same: Entry | None, reason: str = "number") -> None:
    if same:
        raise Problem("duplicate", 409, duplicate=known(db, same, reason))


# --- Saving -----------------------------------------------------------------

def _not_in_the_future(paid: date | None, now: datetime) -> None:
    if paid and paid.isoformat() > today(now):
        raise Problem("paid_future")


def check(db: Db, new: NewEntry, now: datetime) -> Category:
    if new.currency != "EUR":
        raise Problem("currency")
    if abs(sum(x.net + x.vat for x in new.lines) - new.total) > TOLERANCE:
        raise Problem("sum")
    _not_in_the_future(new.paid_date, now)
    category = db.scalar(select(Category).where(Category.key == new.category))
    if category is None:
        raise Problem("category")
    return category


def _lines(new: NewEntry) -> list[tuple[int, int, int, int]]:
    sign = -1 if new.type == "credit_note" else 1
    return [(sign * x.net, x.rate, sign * x.vat, x.deductible) for x in new.lines]


def _add_lines(db: Db, entry: Entry, lines: Iterable[tuple[int, int, int, int]]) -> None:
    db.add_all(EntryLine(entry_id=entry.id, net_cents=net, vat_rate_bp=rate, vat_cents=vat, deductible_bp=deductible)
               for net, rate, vat, deductible in lines)


def _fill(entry: Entry, new: NewEntry, contact: Contact, category: Category) -> None:
    entry.direction, entry.type, entry.contact_id, entry.category_id = new.direction, new.type, contact.id, category.id
    if entry.invoice_number != new.invoice_number:
        entry.invoice_number = new.invoice_number
        entry.invoice_number_hash = invoice_number_hash(new.invoice_number) if new.invoice_number else None
    entry.invoice_date, entry.due_date, entry.paid_date = new.invoice_date, new.due_date, new.paid_date
    entry.vat_treatment = new.vat_treatment
    if entry.note != new.note:   # written only when it changed: encrypting gives another result each time
        entry.note = new.note


def _remember(db: Db, contact_id: int) -> None:
    """What is proposed for a contact comes from its latest entry as it is now, so a correction or a deletion corrects that too."""
    db.flush()
    latest = db.scalar(_latest_live(select(Entry).where(Entry.contact_id == contact_id)))
    line = latest and latest.direction == "out" and db.scalar(
        select(EntryLine).where(EntryLine.entry_id == latest.id).order_by(func.abs(EntryLine.net_cents).desc(), EntryLine.id).limit(1))
    db.execute(update(Contact).where(Contact.id == contact_id).values(
        default_category_id=latest and latest.category_id, default_vat_treatment=latest and latest.vat_treatment,
        default_deductible_bp=line.deductible_bp if line else None))


def log(db: Db, event: str, entry: Entry, ip: str | None, fields: list[str] | None = None) -> None:
    db.add(AuditLog(event=event, ip=ip, record_table="entries", record_id=entry.id, fields=fields))


def add(db: Db, new: NewEntry, category: Category, ip: str | None, now: datetime, source: str = "manual", digest: bytes | None = None) -> Entry:
    """The entry with its contact, its lines and the audit log. The caller has checked it, and commits."""
    contact = find_contact(db, new.vat_number, new.name) or _new_contact(db, new)
    if new.vat_number and not contact.vat_number:
        _set_vat(contact, new.vat_number)
    contact.country = new.country or contact.country
    db.flush()
    entry = Entry(source=source, file_hash=digest, created_at=now, updated_at=now)
    _fill(entry, new, contact, category)
    db.add(entry)
    db.flush()
    _add_lines(db, entry, _lines(new))
    _remember(db, contact.id)
    log(db, "entry_created", entry, ip)
    return entry


def create(db: Db, new: NewEntry, ip: str | None, now: datetime) -> int:
    category = check(db, new, now)
    if not new.duplicate_ok:
        _ask_about(db, same_invoice(db, find_contact(db, new.vat_number, new.name), new.invoice_number))
    entry = add(db, new, category, ip, now)
    db.commit()
    return entry.id


def _get(db: Db, number: int) -> Entry:
    entry = db.get(Entry, number, with_for_update=True, populate_existing=True)
    if entry is None or entry.deleted_at:
        raise Problem("gone", 404)
    return entry


def _stored_lines(db: Db, number: int) -> list[tuple[int, int, int, int]]:
    return [tuple(row) for row in db.execute(select(
        EntryLine.net_cents, EntryLine.vat_rate_bp, EntryLine.vat_cents, EntryLine.deductible_bp
    ).where(EntryLine.entry_id == number).order_by(EntryLine.id))]


def _values(db: Db, entry: Entry) -> dict:
    """Under the names that the audit log uses."""
    contact = db.get(Contact, entry.contact_id)
    return {
        "direction": entry.direction, "doc_type": entry.type, "party_name": contact.name, "vat_number": contact.vat_number,
        "country": contact.country, "category": entry.category_id, "invoice_number": entry.invoice_number,
        "invoice_date": entry.invoice_date, "due_date": entry.due_date, "paid_date": entry.paid_date,
        "vat_treatment": entry.vat_treatment, "note": entry.note, "vat_lines": _stored_lines(db, entry.id),
    }


def change(db: Db, number: int, new: NewEntry, ip: str | None, now: datetime) -> None:
    """Corrects an entry. The extraction statistics stay: they tell what happened at the review."""
    entry = _get(db, number)
    category = check(db, new, now)
    before, was = _values(db, entry), entry.contact_id
    contact = _corrected_contact(db, entry, new)
    if new.vat_number and not contact.vat_number:
        _set_vat(contact, new.vat_number)
    contact.country = new.country or contact.country
    db.flush()
    # Asked only when this correction makes it look like another one.
    if not new.duplicate_ok and (contact.id != was or new.invoice_number != before["invoice_number"]):
        _ask_about(db, same_invoice(db, contact, new.invoice_number, but=number))
    _fill(entry, new, contact, category)
    if _lines(new) != before["vat_lines"]:
        db.execute(delete(EntryLine).where(EntryLine.entry_id == number))
        _add_lines(db, entry, _lines(new))
    db.flush()
    after = _values(db, entry)
    changed = [name for name in after if after[name] != before[name]]
    for one in {contact.id, was}:
        _remember(db, one)
    if changed:
        entry.updated_at = now
        db.execute(delete(VatHintSeen).where(VatHintSeen.entry_id == number))   # what looked right was the entry as it was
        log(db, "entry_changed", entry, ip, changed)
    db.flush()
    if contact.id != was:
        _drop_unused(db, was)
    db.commit()


def set_paid(db: Db, number: int, paid: date | None, ip: str | None, now: datetime) -> None:
    entry = _get(db, number)
    _not_in_the_future(paid, now)
    if entry.paid_date != paid:
        entry.paid_date, entry.updated_at = paid, now
        log(db, "entry_changed", entry, ip, ["paid_date"])
    db.commit()


# --- Deleting and restoring -------------------------------------------------

def _set_deleted(db: Db, entry: Entry, at: datetime | None) -> None:
    """Not a change of what the entry says, so "changed on" stays."""
    db.execute(update(Entry).where(Entry.id == entry.id).values(deleted_at=at, updated_at=Entry.updated_at))
    _remember(db, entry.contact_id)


def remove(db: Db, number: int, ip: str | None, now: datetime) -> None:
    entry = _get(db, number)
    _set_deleted(db, entry, now)
    log(db, "entry_deleted", entry, ip)
    db.commit()


def restore(db: Db, number: int, duplicate_ok: bool, ip: str | None, now: datetime) -> None:
    entry = db.get(Entry, number, with_for_update=True, populate_existing=True)
    if entry is None or entry.deleted_at and entry.deleted_at <= now - KEEP_DELETED:
        raise Problem("erased", 404)
    if entry.deleted_at:   # otherwise it is already back
        if not duplicate_ok:
            _ask_about(db, same_invoice(db, db.get(Contact, entry.contact_id), entry.invoice_number, but=number))
            _ask_about(db, entry_with_file(db, entry.file_hash), "file")
        _set_deleted(db, entry, None)
        log(db, "entry_restored", entry, ip)
    db.commit()


def _sums():
    return (select(EntryLine.entry_id, func.sum(EntryLine.net_cents + EntryLine.vat_cents).label("total"), func.sum(EntryLine.vat_cents).label("vat"))
            .group_by(EntryLine.entry_id).subquery())


def deleted(db: Db, now: datetime) -> list[dict]:
    sums = _sums()
    rows = db.execute(select(Entry, Contact.name, sums.c.total).join(Contact, Contact.id == Entry.contact_id).join(sums, sums.c.entry_id == Entry.id)
                      .where(Entry.deleted_at > now - KEEP_DELETED).order_by(Entry.deleted_at.desc(), Entry.id.desc()))
    day = timedelta(days=1)
    return [{
        "id": e.id, "name": name, "date": e.invoice_date, "direction": e.direction, "type": e.type, "total": int(total),
        "deleted": today(e.deleted_at), "days_left": -((now - e.deleted_at - KEEP_DELETED) // day),
    } for e, name, total in rows]


# --- Showing and finding ----------------------------------------------------

def payment(direction: str, due: date | None, paid: date | None, today: str) -> dict:
    """Spec 5.4: worked out from the dates, never stored."""
    if paid:
        return {"status": "paid", "date": paid}
    if due is None:
        return {"status": "unpaid", "date": None}
    if due.isoformat() < today:
        return {"status": "overdue", "date": due}
    return {"status": "expected" if direction == "in" else "due", "date": due}


def show(db: Db, number: int, now: datetime) -> dict:
    entry = db.get(Entry, number)
    if entry is None or entry.deleted_at:
        raise Problem("gone", 404)
    contact, category = db.get(Contact, entry.contact_id), db.get(Category, entry.category_id)
    lines = _stored_lines(db, number)
    return {
        "id": entry.id, "direction": entry.direction, "type": entry.type, "name": contact.name, "vat_number": contact.vat_number,
        "country": contact.country, "category": category.key, "invoice_number": entry.invoice_number, "invoice_date": entry.invoice_date,
        "due_date": entry.due_date, "paid_date": entry.paid_date, "payment": payment(entry.direction, entry.due_date, entry.paid_date, today(now)),
        "vat_treatment": entry.vat_treatment, "note": entry.note, "source": entry.source, "created": today(entry.created_at),
        "changed": today(entry.updated_at) if entry.updated_at > entry.created_at else None,
        "others": _uses(db, contact.id, number), "total": sum(net + vat for net, _, vat, _ in lines),
        "lines": [{"net": net, "rate": rate, "vat": vat, "deductible": deductible} for net, rate, vat, deductible in lines],
    }


class Wanted(BaseModel):
    """Which entries to list. The search text comes in the body, so it is in no address and no log."""

    start: date | None = None
    end: date | None = None   # included
    show: Literal["all", "in", "out", "unpaid"] = "all"
    category: str | None = Field(None, max_length=50)
    no_vat: Literal["charged", "reverse", "deductible"] | None = None   # entries without VAT in this section of the VAT page
    search: str = Field("", max_length=200)
    # What the search text can mean besides words: categories by their translated name, and a total between two amounts.
    search_categories: list[str] = Field([], max_length=50)
    search_total: tuple[int, int] | None = None


def _plain(text: str) -> str:
    return re.sub(r"\s+", " ", fold(text)).strip()


def find(db: Db, wanted: Wanted, now: datetime) -> dict:
    """The names are encrypted, so the period is decrypted in memory and searched here."""
    live = Entry.deleted_at.is_(None)
    count, latest = db.execute(select(func.count(Entry.id), func.max(Entry.invoice_date)).where(live)).one()
    text, sums = _plain(wanted.search), _sums()
    columns = [Entry.id, Entry.invoice_date, Entry.direction, Entry.type, Entry.contact_id, Entry.vat_treatment, Entry.due_date, Entry.paid_date,
               Category.key, sums.c.total, sums.c.vat]
    query = (select(*columns, *([Entry.invoice_number, Entry.note] if text else [])).join(Category, Category.id == Entry.category_id)
             .join(sums, sums.c.entry_id == Entry.id).where(live).order_by(Entry.invoice_date.desc(), Entry.id.desc()))
    if wanted.start:
        query = query.where(Entry.invoice_date >= wanted.start)
    if wanted.end:
        query = query.where(Entry.invoice_date <= wanted.end)
    rows = db.execute(query).all()
    names = dict(db.execute(select(Contact.id, Contact.name).where(Contact.id.in_({r.contact_id for r in rows}))).all())

    without = without_vat(vat_lines(db, wanted.start, wanted.end), wanted.no_vat) if wanted.no_vat else None

    def matches(row) -> bool:
        if without is not None and row.id not in without:
            return False
        if wanted.show in ("in", "out") and row.direction != wanted.show or wanted.show == "unpaid" and row.paid_date:
            return False
        if wanted.category and row.key != wanted.category:
            return False
        if not text:
            return True
        if row.key in wanted.search_categories or any(text in _plain(x) for x in (names[row.contact_id], row.invoice_number, row.note) if x):
            return True
        return wanted.search_total is not None and wanted.search_total[0] <= abs(row.total) <= wanted.search_total[1]

    found = [row for row in rows if matches(row)]
    day = today(now)
    return {
        "count": count, "latest": latest, "in_period": len(rows),
        "in": int(sum(r.total for r in found if r.direction == "in")), "out": int(sum(r.total for r in found if r.direction == "out")),
        "categories": list(db.scalars(select(Category.key).order_by(Category.id))),
        "entries": [{
            "id": r.id, "date": r.invoice_date, "name": names[r.contact_id], "category": r.key, "vat_treatment": r.vat_treatment,
            "direction": r.direction, "type": r.type, "vat": int(r.vat), "total": int(r.total),
            "payment": payment(r.direction, r.due_date, r.paid_date, day),
        } for r in found],
    }


def live_stats():
    """A deleted entry counts nowhere, so not in the extraction quality either."""
    return ExtractionStat.entry_id.in_(select(Entry.id).where(Entry.deleted_at.is_(None)))
