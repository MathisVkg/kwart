"""From an uploaded file to an entry (spec 3): drafts, what to ask, saving, and correction tracking."""

import re
from datetime import datetime, timedelta

from sqlalchemy import Integer, cast, distinct, func, select
from sqlalchemy.orm import Session as Db

from . import entries, files, jobs
from .crypto import file_hash, invoice_number_hash, vat_hash
from .entries import NewEntry, Problem, entry_with_file, find_contact, hash_name, known, same_invoice
from .extraction.parse import EU, half_up, normalise_vat, vat_check
from .models import AuditLog, Company, Contact, Draft, ExtractionStat

LASTS = timedelta(hours=24)
MAX_WAITING = 50
BUSY = ("waiting", "reading", "recognising")
# In the order of the questions. Reverse charge isn't here: it only leads to a VAT treatment.
FIELDS = ("direction", "party_name", "vat_number", "country", "doc_type", "invoice_number", "invoice_date", "due_date",
          "vat_lines", "total", "currency")
ASKED = ("flagged", "calculated")
PARTY = ("party_name", "vat_number", "country")   # another company for money in than for money out
OPTIONAL = ("invoice_number", "vat_number", "due_date", "country")   # an entry can do without, once the user says so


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
        draft = Draft(extracted={}, flags={}, file_ref=ref, file_name=shown_name(name), file_hash=digest, source=answer["kind"],
                      state="waiting", created_at=now, expires_at=now + LASTS)
        db.add(draft)
        db.commit()
    except BaseException:
        files.erase(ref)
        raise
    jobs.wake()
    return draft.id


def _live_drafts(db: Db, now: datetime) -> list[Draft]:
    return list(db.scalars(select(Draft).where(Draft.expires_at > now).order_by(Draft.id.desc())))


def waiting(db: Db, now: datetime) -> int:
    """How many documents wait for the user, as many as the list on "Add a document" shows."""
    return db.scalar(select(func.count(Draft.id)).where(Draft.expires_at > now))


def _known_draft(draft: Draft, reason: str) -> dict:
    total = _value(draft, "total")
    if total and _value(draft, "doc_type") == "credit_note":
        total = -abs(total)
    return {"kind": "draft", "id": draft.id, "reason": reason, "date": _value(draft, "invoice_date"), "total": total}


def _same_party(draft: Draft, vat: str | None, name: str | None) -> bool:
    """By VAT number when both have one, otherwise by name."""
    other = _value(draft, "vat_number")
    if vat and other:
        return normalise_vat(vat) == normalise_vat(other)
    return bool(name and _value(draft, "party_name")) and hash_name(name) == hash_name(_value(draft, "party_name"))


def _same_file(db: Db, draft: Draft, drafts: list[Draft]) -> dict | None:
    """Byte for byte the same as an entry's document, or as one that was uploaded before it."""
    if entry := entry_with_file(db, draft.file_hash):
        return known(db, entry, "file")
    first = [d for d in drafts if d.file_hash == draft.file_hash and d.id < draft.id]
    return _known_draft(first[-1], "file") if first else None


def _duplicate(db: Db, draft: Draft, drafts: list[Draft], vat: str | None, name: str | None, number: str | None) -> dict | None:
    """The same file, or the same supplier and invoice number. Nothing else is ever a duplicate, however close it looks."""
    if entry := same_invoice(db, find_contact(db, vat, name), number):
        return known(db, entry, "number")
    for other in drafts if number else ():
        theirs = _value(other, "invoice_number")
        if other.id != draft.id and theirs and invoice_number_hash(theirs) == invoice_number_hash(number) and _same_party(other, vat, name):
            return _known_draft(other, "number")
    return _same_file(db, draft, drafts)


def open_draft(db: Db, number: int, now: datetime, lock: bool = False) -> Draft:
    draft = db.get(Draft, number, with_for_update=lock, populate_existing=lock)
    if draft is None or draft.expires_at <= now:
        raise Problem("gone", 404)
    return draft


def discard(db: Db, number: int, ip: str | None, now: datetime) -> None:
    draft = open_draft(db, number, now, lock=True)
    ref = draft.file_ref
    db.delete(draft)
    db.add(AuditLog(event="document_discarded", ip=ip))
    db.commit()
    jobs.stop(ref)
    files.erase(ref)


def discard_all(db: Db, numbers: list[int], ip: str | None, now: datetime) -> None:
    """Only the ones the user saw, not one that arrived in the meantime."""
    for number in numbers:
        try:
            discard(db, number, ip, now)
        except Problem:   # already saved, discarded or expired
            db.rollback()


# --- Showing ----------------------------------------------------------------

def _side(draft: Draft) -> str:
    """What was read: money in or out."""
    return draft.extracted.get("fields", {}).get("direction", {}).get("value") or "out"


def _known_contact(db: Db, draft: Draft) -> tuple[str, Contact] | None:
    """The side of a contact that is already known (spec 3.7), for a document that names both companies but not who sent it."""
    read = draft.extracted
    if _status(draft, "direction") != "flagged" or {"own_missing", "contradict"} & set(_read(draft, "direction")["reasons"]):
        return None
    numbers, names = ([bytes.fromhex(x) for x in read.get(one, [])] for one in ("numbers", "names"))
    found = db.scalars(select(Contact).where(Contact.vat_number_hash.in_(numbers) | Contact.name_hash.in_(names)).limit(2)).all()
    if len(found) != 1:
        return None
    contact, sides = found[0], entries.sides_of(db, found[0].id)
    if len(sides) != 1 or not set(read.get("hints", [])) <= sides:
        return None
    side = next(iter(sides))
    if contact.vat_number_hash not in numbers:   # then by its name: exactly the same, and no VAT number beside it
        printed = _value(draft, "party_name", side)
        if numbers or not printed or " ".join(printed.split()).casefold() != " ".join(contact.name.split()).casefold():
            return None
    return side, contact


def _proposed(db: Db, draft: Draft) -> str:
    """Money in or out, before the user says anything."""
    known = _known_contact(db, draft)
    return known[0] if known else _side(draft)


def _read(draft: Draft, name: str, side: str | None = None) -> dict:
    """What was read for a field. The other company depends on the side: on who sent the document."""
    found = draft.extracted.get("sides", {}).get(side or _side(draft), {}).get(name)   # older drafts have none
    return found or draft.extracted.get("fields", {}).get(name, {}) | draft.flags.get(name, {})


def _value(draft: Draft, name: str, side: str | None = None):
    return _read(draft, name, side).get("value")


def _status(draft: Draft, name: str, side: str | None = None) -> str:
    return _read(draft, name, side).get("status", "missing")


def _other_side(db: Db, draft: Draft) -> bool:
    """The document says one side, and this contact has always been on the other one."""
    side, contact = _side(draft), _contact(db, draft)
    return contact is not None and _value(draft, "direction") is not None and entries.sides_of(db, contact.id) == {"out" if side == "in" else "in"}


def wrong_currency(draft: Draft) -> bool:
    """Only another currency is printed. With several, the user is asked."""
    return _value(draft, "currency") not in (None, "EUR") and "several_currencies" not in draft.flags["currency"]["reasons"]


def _to_ask(draft: Draft, name: str, side: str) -> bool:
    if _value(draft, name, side) is None:   # the side and the euro are asked too when nothing says them
        return name in OPTIONAL or name in ("direction", "currency")
    return _status(draft, name, side) in ASKED and not (name == "currency" and wrong_currency(draft))


def proposed_payment(draft: Draft, now: datetime) -> str | None:
    """The document says it was paid by card or in cash, so probably on its own date."""
    issued = _value(draft, "invoice_date")
    return issued if draft.extracted.get("paid") and issued and issued <= jobs.today(now) else None


def questions(db: Db, draft: Draft, side: str, now: datetime) -> list[str]:
    """In the order they are asked. The direction comes first: the name and the treatment depend on it."""
    contact = _contact(db, draft, side)
    answered = _known_contact(db, draft) is not None
    asked = [name for name in FIELDS if (_to_ask(draft, name, side) or name == "direction" and _other_side(db, draft)) and not (name == "direction" and answered)]
    if proposed_payment(draft, now):
        asked.append("paid_date")
    # What was chosen before for this contact isn't asked again.
    exempt = draft.extracted.get("insurance") and not (contact and contact.default_vat_treatment)
    return [*asked, "vat_treatment"] if exempt else asked


def _contact(db: Db, draft: Draft, side: str | None = None) -> Contact | None:
    return find_contact(db, _value(draft, "vat_number", side), _value(draft, "party_name", side))


def _read_duplicate(db: Db, draft: Draft, drafts: list[Draft], side: str | None = None) -> dict | None:
    return _duplicate(db, draft, drafts, _value(draft, "vat_number", side), _value(draft, "party_name", side), _value(draft, "invoice_number"))


def waiting_list(db: Db, now: datetime) -> list[dict]:
    drafts = _live_drafts(db, now)
    sides = {d.id: _proposed(db, d) for d in drafts}
    return [{
        "id": d.id, "name": d.file_name, "state": d.state, "problem": d.problem, "source": d.source,
        "supplier": _value(d, "party_name", sides[d.id]), "total": _value(d, "total"), "credit": _value(d, "doc_type") == "credit_note",
        "currency": _value(d, "currency"),
        "questions": 0 if wrong_currency(d) else len(questions(db, d, sides[d.id], now)) + (_read_duplicate(db, d, drafts, sides[d.id]) is not None),
        "same_file": _same_file(db, d, drafts),
        "available": files.exists(d.file_ref),
    } for d in drafts]


def suggest_treatment(draft: Draft, side: str) -> str:
    if draft.extracted.get("insurance"):
        return "exempt"
    country, lines = _value(draft, "country", side), _value(draft, "vat_lines") or []
    charged = any(vat for _, _, vat in lines)
    belgian = country in (None, "BE") or (_value(draft, "vat_number", side) or "").startswith("BE")
    if side == "in" and charged:
        return "belgium"   # the own company only charges Belgian VAT
    if not charged and (_value(draft, "reverse_charge") or (not belgian and country in EU)):
        return "reverse_charge_eu"
    if belgian:
        return "belgium"
    # VAT of another country can't be deducted in Belgium.
    return "exempt" if charged else "outside_eu"


def _side_review(db: Db, draft: Draft, side: str, drafts: list[Draft], now: datetime) -> dict:
    """What depends on the answer to "Did you send this invoice, or receive it?"."""
    contact = _contact(db, draft, side)
    # What is remembered from the other side says nothing about this one.
    memory = entries.memory(db, contact if contact and side in entries.sides_of(db, contact.id) else None)
    places = draft.extracted.get("places", {})
    return {
        "fields": {name: _shown(draft, name, side) for name in PARTY},
        "places": {name: places.get(f"{side}.{name}", places.get(name) if side == _side(draft) else None) for name in PARTY},
        "questions": questions(db, draft, side, now),
        "suggestions": {"category": memory["category"], "vat_treatment": memory["vat_treatment"] or suggest_treatment(draft, side),
                        "deductible": memory["deductible"]},
        "duplicate": _read_duplicate(db, draft, drafts, side),
    }


def _shown(draft: Draft, name: str, side: str) -> dict:
    found = _read(draft, name, side)
    return {"value": found.get("value"), "raw": found.get("raw", ""), "status": found.get("status", "missing"), "reasons": found.get("reasons", [])}


def review(db: Db, number: int, now: datetime) -> dict:
    draft = open_draft(db, number, now)
    if draft.state in BUSY:
        raise Problem("busy", 409)
    known_contact = _known_contact(db, draft)
    side = known_contact[0] if known_contact else _side(draft)
    here, drafts = files.exists(draft.file_ref), _live_drafts(db, now)
    fields = {name: _shown(draft, name, side) for name in FIELDS}
    if _other_side(db, draft):
        fields["direction"] |= {"status": "flagged", "reasons": ["known_side"]}
    if known_contact:
        fields["direction"] = {"value": side, "raw": "", "status": "known", "reasons": []}
    sides = {one: _side_review(db, draft, one, drafts, now) for one in ("in", "out")}
    places = {name: place for name, place in draft.extracted.get("places", {}).items() if "." not in name}
    return {
        "id": draft.id, "name": draft.file_name, "state": draft.state, "problem": draft.problem, "source": draft.source,
        "available": here, "pages": draft.pages if here else 0, "summary": draft.extracted.get("summary"), "places": places, "fields": fields,
        "known": known_contact and {"direction": side, "name": known_contact[1].name},
        # As it was read, and for each side what depends on it.
        **{name: sides[side][name] for name in ("questions", "suggestions", "duplicate")}, "sides": sides,
        "paid_date": proposed_payment(draft, now), "wrong_currency": _value(draft, "currency") if wrong_currency(draft) else None,
        "categories": entries.categories(db),
    }


def page_image(db: Db, number: int, page: int, now: datetime, large: bool = False) -> bytes:
    draft = open_draft(db, number, now)
    if not 1 <= page <= draft.pages:
        return b""
    ref, large = draft.file_ref, large and draft.state not in BUSY
    if large:
        source = draft.source
        db.rollback()   # no open transaction while it is drawn
        large = jobs.draw_large(ref, page, source)
        db.expire_all()
        if db.get(Draft, number) is None:   # saved or discarded in the meantime
            files.erase(ref)
            return b""
    try:
        return files.path(ref, page, large).read_bytes()
    except FileNotFoundError:
        return b""


# --- Saving -----------------------------------------------------------------

def _changed(draft: Draft, new: NewEntry, proposed: str) -> dict[str, bool]:
    """Whether the user changed each field. Only this is kept, never the values."""
    final = {
        "direction": new.direction, "party_name": new.name, "vat_number": new.vat_number and normalise_vat(new.vat_number),
        "country": new.country, "doc_type": new.type, "invoice_number": new.invoice_number,
        "invoice_date": new.invoice_date.isoformat(), "due_date": new.due_date and new.due_date.isoformat(),
        "vat_lines": sorted([x.net, x.rate, x.vat] for x in new.lines), "total": new.total,
    }
    read = {name: _value(draft, name, new.direction) for name in final}
    if _value(draft, "direction"):
        read["direction"] = proposed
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
    known_side = _known_contact(db, draft) is not None
    changed = _changed(draft, new, _proposed(db, draft))
    paid = new.paid_date and new.paid_date.isoformat()
    changed_too = {**changed, "currency": False, "vat_treatment": new.vat_treatment != "exempt", "paid_date": paid != proposed_payment(draft, now)}
    asked = questions(db, draft, new.direction, now)
    if [name for name in asked if name not in new.confirmed and not changed_too[name]]:
        raise Problem("unconfirmed")
    category = entries.check(db, new, now)
    same = _duplicate(db, draft, _live_drafts(db, now), new.vat_number, new.name, new.invoice_number)
    if same and not new.duplicate_ok:
        raise Problem("duplicate", 409, duplicate=same)
    entry = entries.add(db, new, category, ip, now, draft.source, draft.file_hash)
    kind = "photo" if draft.extracted.get("kind") == "scan" else draft.source   # a scanned PDF is read like a photo
    status = {name: _status(draft, name, new.direction) for name in FIELDS}
    if "direction" in asked and status["direction"] == "ok":
        status["direction"] = "flagged"   # it was asked because of the contact
    if known_side:
        status["direction"] = "known"
    db.add_all(ExtractionStat(entry_id=entry.id, input_type=kind, field=name, status=status[name], changed=changed[name])
               for name in FIELDS)
    ref = draft.file_ref
    db.delete(draft)
    db.commit()
    files.erase(ref)
    return entry.id


# --- Quality ----------------------------------------------------

def _share(part: int, whole: int) -> int:
    return half_up(part * 10000, whole) if whole else 0


def quality(db: Db) -> list[dict]:
    """Per way of reading: how often the user had to correct (spec 3.5). Directions that come from a known contact weren't read, so they count apart."""
    stats, live = ExtractionStat, entries.live_stats()
    changed = func.sum(cast(stats.changed, Integer))
    from_contact = {kind: {"count": count, "changed": wrong} for kind, count, wrong in db.execute(
        select(stats.input_type, func.count(), changed).where(live, stats.status == "known").group_by(stats.input_type))}
    silent = func.count().filter(stats.status == "ok", stats.changed)
    documents = {kind: count for kind, count in db.execute(
        select(stats.input_type, func.count(distinct(stats.entry_id))).where(live).group_by(stats.input_type))}
    fields: dict[str, list] = {kind: [] for kind in documents}
    for kind, name, count, wrong, unseen in db.execute(
            select(stats.input_type, stats.field, func.count(), changed, silent).where(live, stats.status != "known").group_by(stats.input_type, stats.field)):
        fields[kind].append((name, count, wrong, unseen))
    return [{
        "type": kind, "documents": documents[kind],
        "changed": _share(sum(f[2] for f in fields[kind]), sum(f[1] for f in fields[kind])),
        "known": from_contact.get(kind),
        "silent": sum(f[3] for f in fields[kind]),
        "silent_fields": [{"field": f[0], "count": f[3]} for f in sorted(fields[kind], key=lambda f: (-f[3], f[0])) if f[3]],
        "most_changed": [{"field": f[0], "count": f[2], "share": _share(f[2], f[1])}
                         for f in sorted(fields[kind], key=lambda f: (-f[2], f[0])) if f[2]][:5],
    } for kind in ("xml", "pdf", "photo") if kind in documents]
