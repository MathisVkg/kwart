"""From an uploaded file to an entry (spec 3): drafts, what to ask, saving, and correction tracking."""

import re
from datetime import date, datetime, timedelta

from pydantic import BaseModel, Field, field_validator
from sqlalchemy import Integer, cast, distinct, func, select
from sqlalchemy.orm import Session as Db

from . import files, jobs
from .crypto import file_hash, invoice_number_hash, name_hash, vat_hash
from .extraction.parse import EU, fold, half_up, normalise_vat, vat_check
from .extraction.rules import plain_name
from .extraction.validate import TOLERANCE
from .models import AuditLog, Category, Company, Contact, Draft, Entry, EntryLine, ExtractionStat

LASTS = timedelta(hours=24)
MAX_WAITING = 50
LIMIT = 10**11   # one billion euros, in cents
BUSY = ("duplicate", "waiting", "reading", "recognising")
# In the order of the questions. Reverse charge isn't here: it only leads to a VAT treatment.
FIELDS = ("direction", "party_name", "vat_number", "country", "doc_type", "invoice_number", "invoice_date", "due_date",
          "vat_lines", "total", "currency")
ASKED = ("flagged", "calculated")


class Problem(Exception):
    """Something the user can solve. The key of its text, and sometimes more."""

    def __init__(self, key: str, status: int = 422, **more):
        super().__init__(key)
        self.key, self.status, self.more = key, status, more


# --- Company ----------------------------------------------------------------

def company(db: Db) -> dict | None:
    found = db.get(Company, 1)
    return found and {"name": found.name, "vat_number": found.vat_number}


def set_company(db: Db, name: str, vat: str, ip: str | None) -> None:
    name, vat = " ".join(name.split()), normalise_vat(vat)
    if vat[:1].isdecimal():
        vat = normalise_vat("BE" + vat)
    if not name:
        raise Problem("name")
    if not vat.startswith("BE") or not vat_check(vat):
        raise Problem("vat")
    found = db.get(Company, 1)
    if found is None:
        db.add(Company(id=1, name=name, vat_number=vat, vat_number_hash=vat_hash(vat)))
        changed = ["name", "vat_number"]
    else:
        changed = [k for k, v in (("name", name), ("vat_number", vat)) if getattr(found, k) != v]
        found.name, found.vat_number, found.vat_number_hash = name, vat, vat_hash(vat)
    if changed:
        db.add(AuditLog(event="company_changed", ip=ip, record_table="company", record_id=1, fields=changed))


# --- Receiving --------------------------------------------------------------

def shown_name(name: str) -> str:
    """The original file name, for display only: no folder, no control characters."""
    name = re.sub(r"[\x00-\x1f\x7f\u200e\u200f\u202a-\u202e\u2066-\u2069]", "", re.split(r"[/\\]", name)[-1])
    return " ".join(name.split())[:200] or "-"


def receive(db: Db, ref: str, name: str, now: datetime) -> int:
    """Accepts or refuses a file that was just written to the folder. A refused one is erased."""
    try:
        if db.scalar(select(func.count(Draft.id))) >= MAX_WAITING:
            raise Problem("full", 409)
        db.rollback()   # no open transaction while the file is checked
        answer = jobs.check(ref)
        if "problem" in answer:
            raise Problem(answer["problem"])
        digest = file_hash(files.path(ref).read_bytes())
        if db.scalar(select(Draft.id).where(Draft.file_hash == digest, Draft.expires_at > now).limit(1)):
            raise Problem("waiting", 409)
        known = _entry_with_file(db, digest)
        draft = Draft(extracted={}, flags={}, file_ref=ref, file_name=shown_name(name), file_hash=digest, source=answer["kind"],
                      state="duplicate" if known else "waiting", created_at=now, expires_at=now + LASTS)
        db.add(draft)
        db.commit()
    except BaseException:
        files.erase(ref)
        raise
    jobs.wake()
    return draft.id


def _live(entry_query):
    return entry_query.where(Entry.deleted_at.is_(None)).order_by(Entry.id.desc()).limit(1)


def _entry_with_file(db: Db, digest: bytes) -> Entry | None:
    return db.scalar(_live(select(Entry).where(Entry.file_hash == digest)))


def _reference(entry: Entry | None) -> dict | None:
    return entry and {"id": entry.id, "date": jobs.today(entry.created_at)}


def open_draft(db: Db, number: int, now: datetime, lock: bool = False) -> Draft:
    draft = db.get(Draft, number, with_for_update=lock, populate_existing=lock)
    if draft is None or draft.expires_at <= now:
        raise Problem("gone", 404)
    return draft


def read_anyway(db: Db, number: int, now: datetime) -> None:
    draft = open_draft(db, number, now, lock=True)
    if draft.state == "duplicate":
        draft.state = "waiting"
        db.commit()
        jobs.wake()


def discard(db: Db, number: int, ip: str | None, now: datetime) -> None:
    draft = open_draft(db, number, now, lock=True)
    ref = draft.file_ref
    db.delete(draft)
    db.add(AuditLog(event="document_discarded", ip=ip))
    db.commit()
    jobs.stop(ref)
    files.erase(ref)


# --- Showing ----------------------------------------------------------------

def _value(draft: Draft, name: str):
    return draft.extracted.get("fields", {}).get(name, {}).get("value")


def _status(draft: Draft, name: str) -> str:
    return draft.flags.get(name, {}).get("status", "missing")


def wrong_currency(draft: Draft) -> bool:
    """Only another currency is printed. With several, the user is asked."""
    return _value(draft, "currency") not in (None, "EUR") and "several_currencies" not in draft.flags["currency"]["reasons"]


def questions(draft: Draft) -> list[str]:
    asked = [name for name in FIELDS if _status(draft, name) in ASKED and _value(draft, name) is not None]
    return [name for name in asked if not (name == "currency" and wrong_currency(draft))]


def waiting_list(db: Db, now: datetime) -> list[dict]:
    drafts = db.scalars(select(Draft).where(Draft.expires_at > now).order_by(Draft.id.desc()))
    return [{
        "id": d.id, "name": d.file_name, "state": d.state, "problem": d.problem, "source": d.source,
        "supplier": _value(d, "party_name"), "total": _value(d, "total"), "credit": _value(d, "doc_type") == "credit_note",
        "currency": _value(d, "currency"), "questions": len(questions(d)),
        "duplicate": _reference(_entry_with_file(db, d.file_hash)) if d.state == "duplicate" else None,
        "available": files.exists(d.file_ref),
    } for d in drafts]


def _name_hash(name: str) -> bytes:
    return name_hash(plain_name(name) or " ".join(fold(name).split()))


def find_contact(db: Db, vat: str | None, name: str | None) -> Contact | None:
    """By VAT number, otherwise by name. A name that belongs to another VAT number isn't the same contact."""
    if vat and (found := db.scalar(select(Contact).where(Contact.vat_number_hash == vat_hash(normalise_vat(vat))))):
        return found
    if not name:
        return None
    query = select(Contact).where(Contact.name_hash == _name_hash(name)).order_by(Contact.id.desc())
    return db.scalar((query.where(Contact.vat_number_hash.is_(None)) if vat else query).limit(1))


def suggest_treatment(draft: Draft) -> str:
    country, lines = _value(draft, "country"), _value(draft, "vat_lines") or []
    charged = any(vat for _, _, vat in lines)
    belgian = country in (None, "BE") or (_value(draft, "vat_number") or "").startswith("BE")
    if not charged and (_value(draft, "reverse_charge") or (not belgian and country in EU)):
        return "reverse_charge_eu"
    if belgian:
        return "belgium"
    # VAT of another country can't be deducted in Belgium.
    return "exempt" if charged else "outside_eu"


def _same_invoice(db: Db, contact: Contact | None, number: str | None) -> Entry | None:
    if not contact or not number:
        return None
    return db.scalar(_live(select(Entry).where(Entry.contact_id == contact.id, Entry.invoice_number_hash == invoice_number_hash(number))))


def review(db: Db, number: int, now: datetime) -> dict:
    draft = open_draft(db, number, now)
    if draft.state in BUSY:
        raise Problem("busy", 409)
    contact = find_contact(db, _value(draft, "vat_number"), _value(draft, "party_name"))
    same = _entry_with_file(db, draft.file_hash) or _same_invoice(db, contact, _value(draft, "invoice_number"))
    category = contact and db.scalar(select(Category.key).where(Category.id == contact.default_category_id))
    treatment = (contact and contact.default_vat_treatment) or suggest_treatment(draft)
    fields, here = draft.extracted.get("fields", {}), files.exists(draft.file_ref)
    return {
        "id": draft.id, "name": draft.file_name, "state": draft.state, "problem": draft.problem, "source": draft.source,
        "available": here, "pages": draft.pages if here else 0,
        "summary": draft.extracted.get("summary"), "places": draft.extracted.get("places", {}),
        "fields": {name: {"value": _value(draft, name), "raw": fields.get(name, {}).get("raw", ""), "status": _status(draft, name),
                          "reasons": draft.flags.get(name, {}).get("reasons", [])} for name in FIELDS},
        "questions": questions(draft), "wrong_currency": _value(draft, "currency") if wrong_currency(draft) else None,
        "suggestions": {"category": category, "vat_treatment": treatment, "deductible": contact and contact.default_deductible_bp},
        "duplicate": _reference(same),
        "categories": [{"key": c.key, "deductible": c.default_deductible_bp} for c in db.scalars(select(Category).order_by(Category.id))],
    }


def page_image(db: Db, number: int, page: int, now: datetime) -> bytes:
    draft = open_draft(db, number, now)
    try:
        return files.path(draft.file_ref, page).read_bytes() if 1 <= page <= draft.pages else b""
    except FileNotFoundError:
        return b""


# --- Saving -----------------------------------------------------------------

class NewLine(BaseModel):
    net: int = Field(strict=True, ge=-LIMIT, le=LIMIT)
    rate: int = Field(strict=True, ge=0, le=10000)
    vat: int = Field(strict=True, ge=-LIMIT, le=LIMIT)
    deductible: int = Field(strict=True, ge=0, le=10000)


class NewEntry(BaseModel):
    """What the review screen sends. Amounts as printed: a credit note is made negative here."""

    direction: str = Field(pattern="^(in|out)$")
    type: str = Field(pattern="^(invoice|credit_note|receipt)$")
    name: str = Field(min_length=1, max_length=200)
    vat_number: str | None = Field(None, max_length=40)
    country: str | None = Field(None, pattern="^[A-Z]{2}$")
    invoice_number: str | None = Field(None, max_length=100)
    invoice_date: date = Field(ge=date(2000, 1, 1), le=date(2100, 1, 1))
    due_date: date | None = Field(None, ge=date(2000, 1, 1), le=date(2100, 1, 1))
    category: str = Field(max_length=50)
    vat_treatment: str = Field(pattern="^(belgium|reverse_charge_eu|outside_eu|exempt)$")
    currency: str = Field(max_length=10)
    lines: list[NewLine] = Field(min_length=1, max_length=20)
    total: int = Field(strict=True, ge=0, le=LIMIT)
    confirmed: list[str] = Field(default=[], max_length=20)
    duplicate_ok: bool = False

    @field_validator("name", "vat_number", "country", "invoice_number", mode="before")
    @classmethod
    def _trim(cls, value):
        return (" ".join(value.split()) or None) if isinstance(value, str) else value


def _changed(draft: Draft, new: NewEntry) -> dict[str, bool]:
    """Whether the user changed each field. Only this is kept, never the values."""
    final = {
        "direction": new.direction, "party_name": new.name, "vat_number": new.vat_number and normalise_vat(new.vat_number),
        "country": new.country, "doc_type": new.type, "invoice_number": new.invoice_number,
        "invoice_date": new.invoice_date.isoformat(), "due_date": new.due_date and new.due_date.isoformat(),
        "vat_lines": sorted([x.net, x.rate, x.vat] for x in new.lines), "total": new.total,
    }
    read = {name: _value(draft, name) for name in final}
    for name in ("party_name", "invoice_number"):
        read[name] = read[name] and " ".join(read[name].split())
    read["vat_lines"] = sorted(read["vat_lines"] or [])
    if draft.extracted.get("fields") and _value(draft, "doc_type") == "credit_note" and (read["total"] or 0) < 0:
        read["total"], read["vat_lines"] = -read["total"], sorted([-n, r, -v] for n, r, v in read["vat_lines"])
    if new.vat_treatment != "belgium":   # the rate is then the Belgian one that applies, not what was printed
        final["vat_lines"], read["vat_lines"] = (sorted([n, v] for n, _, v in x) for x in (final["vat_lines"], read["vat_lines"]))
    changed = {name: final[name] != read[name] for name in final}
    # Several currencies were printed, and the user said it is the euro after all.
    changed["currency"] = _value(draft, "currency") not in (None, "EUR")
    return changed


def save(db: Db, number: int, new: NewEntry, ip: str | None, now: datetime) -> int:
    """One transaction: contact, entry, lines, statistics, audit log and draft. Then the file is erased."""
    draft = open_draft(db, number, now, lock=True)
    if draft.state in BUSY:
        raise Problem("busy", 409)
    if new.currency != "EUR" or wrong_currency(draft):
        raise Problem("currency")
    changed = _changed(draft, new)
    if [name for name in questions(draft) if name not in new.confirmed and (name == "currency" or not changed[name])]:
        raise Problem("unconfirmed")
    if abs(sum(x.net + x.vat for x in new.lines) - new.total) > TOLERANCE:
        raise Problem("sum")
    category = db.scalar(select(Category).where(Category.key == new.category))
    if category is None:
        raise Problem("category")

    contact = find_contact(db, new.vat_number, new.name)
    same = _entry_with_file(db, draft.file_hash) or _same_invoice(db, contact, new.invoice_number)
    if same and not new.duplicate_ok:
        raise Problem("duplicate", 409, duplicate=_reference(same))
    if contact is None:
        db.add(contact := Contact(name=new.name, name_hash=_name_hash(new.name)))
    if new.vat_number and not contact.vat_number:
        contact.vat_number = normalise_vat(new.vat_number)
        contact.vat_number_hash = vat_hash(contact.vat_number)
    contact.country = new.country or contact.country
    contact.default_category_id, contact.default_vat_treatment = category.id, new.vat_treatment
    if new.direction == "out":
        contact.default_deductible_bp = max(new.lines, key=lambda x: abs(x.net)).deductible
    db.flush()

    sign = -1 if new.type == "credit_note" else 1
    entry = Entry(
        direction=new.direction, type=new.type, contact_id=contact.id, category_id=category.id, invoice_number=new.invoice_number,
        invoice_number_hash=invoice_number_hash(new.invoice_number) if new.invoice_number else None, invoice_date=new.invoice_date,
        due_date=new.due_date, vat_treatment=new.vat_treatment, source=draft.source, file_hash=draft.file_hash,
    )
    db.add(entry)
    db.flush()
    db.add_all(EntryLine(entry_id=entry.id, net_cents=sign * x.net, vat_rate_bp=x.rate, vat_cents=sign * x.vat, deductible_bp=x.deductible)
               for x in new.lines)
    kind = "photo" if draft.extracted.get("kind") == "scan" else draft.source   # a scanned PDF is read like a photo
    db.add_all(ExtractionStat(entry_id=entry.id, input_type=kind, field=name, status=_status(draft, name), changed=changed[name])
               for name in FIELDS)
    db.add(AuditLog(event="entry_created", ip=ip, record_table="entries", record_id=entry.id))
    ref = draft.file_ref
    db.delete(draft)
    db.commit()
    files.erase(ref)
    return entry.id


# --- Entries and quality ----------------------------------------------------

def show_entry(db: Db, number: int) -> dict:
    entry = db.get(Entry, number)
    if entry is None or entry.deleted_at:
        raise Problem("gone", 404)
    contact, category = db.get(Contact, entry.contact_id), db.get(Category, entry.category_id)
    lines = db.scalars(select(EntryLine).where(EntryLine.entry_id == number).order_by(EntryLine.id)).all()
    return {
        "id": entry.id, "direction": entry.direction, "type": entry.type, "name": contact.name, "category": category.key,
        "invoice_number": entry.invoice_number, "invoice_date": entry.invoice_date, "due_date": entry.due_date,
        "vat_treatment": entry.vat_treatment, "saved": jobs.today(entry.created_at), "total": sum(x.net_cents + x.vat_cents for x in lines),
        "lines": [{"net": x.net_cents, "rate": x.vat_rate_bp, "vat": x.vat_cents, "deductible": x.deductible_bp} for x in lines],
    }


def _share(part: int, whole: int) -> int:
    return half_up(part * 10000, whole) if whole else 0


def quality(db: Db) -> list[dict]:
    """Per way of reading: how often the user had to correct (spec 3.5)."""
    stats = ExtractionStat
    changed = func.sum(cast(stats.changed, Integer))
    silent = func.count().filter(stats.status == "ok", stats.changed)
    documents = {kind: count for kind, count in db.execute(
        select(stats.input_type, func.count(distinct(stats.entry_id))).group_by(stats.input_type))}
    fields: dict[str, list] = {kind: [] for kind in documents}
    for kind, name, count, wrong, unseen in db.execute(
            select(stats.input_type, stats.field, func.count(), changed, silent).group_by(stats.input_type, stats.field)):
        fields[kind].append((name, count, wrong, unseen))
    return [{
        "type": kind, "documents": documents[kind],
        "changed": _share(sum(f[2] for f in fields[kind]), sum(f[1] for f in fields[kind])),
        "silent": sum(f[3] for f in fields[kind]),
        "silent_fields": [{"field": f[0], "count": f[3]} for f in sorted(fields[kind], key=lambda f: (-f[3], f[0])) if f[3]],
        "most_changed": [{"field": f[0], "count": f[2], "share": _share(f[2], f[1])}
                         for f in sorted(fields[kind], key=lambda f: (-f[2], f[0])) if f[2]][:5],
    } for kind in ("xml", "pdf", "photo") if kind in documents]
