"""What the overview shows (spec 5.2.1): the figures of one quarter, what is still to pay, and the reminders."""

from datetime import date, datetime

from sqlalchemy import exists, extract, func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session as Db

from . import documents
from .entries import Problem, payment
from .figures import Quarter, quarter_figures
from .jobs import today
from .models import AuditLog, Contact, Entry, EntryLine, VatReminder

OPEN_SHOWN = 4   # entries in "To pay and to receive"
LIVE = Entry.deleted_at.is_(None)


def years_with_entries(db: Db) -> set[int]:
    return set(map(int, db.scalars(select(extract("year", Entry.invoice_date)).where(LIVE).distinct())))


def latest_quarter(db: Db, current: Quarter) -> str | None:
    """The latest one with entries, to go to from an empty one."""
    day = db.scalar(select(func.max(Entry.invoice_date)).where(LIVE, Entry.invoice_date <= current.end))
    return day and Quarter.of(day).key


def _vat_reminder(db: Db, day: date) -> dict | None:
    """The quarter that just ended, from the 1st to the 25th of the month after it, until the user says it's done."""
    quarter = Quarter.of(day).beside(-1)
    if day > quarter.due or db.get(VatReminder, quarter.key):
        return None
    return {"quarter": quarter.key, "balance": quarter_figures(db, quarter)["vat"]["balance"], "due": quarter.due}


def vat_return_done(db: Db, key: str, ip: str | None, now: datetime) -> None:
    if Quarter.parse(key) >= Quarter.of(date.fromisoformat(today(now))):
        raise Problem("invalid")
    if db.scalar(insert(VatReminder).values(quarter=key, done_at=now).on_conflict_do_nothing().returning(VatReminder.quarter)):
        db.add(AuditLog(event="vat_reminder_done", ip=ip))
    db.commit()


def _open(db: Db, day: str) -> dict:
    """Unpaid entries of every period: overdue ones first, then by due date, then those without one."""
    unpaid = LIVE & Entry.paid_date.is_(None)
    total = select(func.sum(EntryLine.net_cents + EntryLine.vat_cents)).where(EntryLine.entry_id == Entry.id).scalar_subquery()
    rows = db.execute(select(Entry.id, Entry.direction, Entry.due_date, Contact.name, total.label("total")).join(Contact, Contact.id == Entry.contact_id)
                      .where(unpaid).order_by(Entry.due_date.asc().nulls_last(), Entry.invoice_date, Entry.id).limit(OPEN_SHOWN))
    shown = [{"id": r.id, "name": r.name, "direction": r.direction, "total": int(r.total), "payment": payment(r.direction, r.due_date, None, day)} for r in rows]
    return {"entries": shown, "more": db.scalar(select(func.count(Entry.id)).where(unpaid)) - len(shown)}


def overview(db: Db, wanted: str | None, now: datetime) -> dict:
    """The current quarter, or another one that has started."""
    iso = today(now)
    day = date.fromisoformat(iso)
    current = Quarter.of(day)
    quarter = min(Quarter.parse(wanted), current) if wanted else current
    years = years_with_entries(db) | {current.year}
    beside = {
        "previous": max((year for year in years if year < quarter.year), default=None),
        "next": min((year for year in years if quarter.year < year <= current.year), default=None),
    }
    count = db.scalar(select(func.count(Entry.id)).where(LIVE))
    return {
        "count": count, "quarter": quarter.key, "current": quarter == current, "today": iso,
        "quarters": [{"key": one.key, "started": one <= current} for one in (Quarter(quarter.year, n) for n in range(1, 5))],
        # Another year opens on the same quarter, or on the current one when that hasn't started.
        "years": {side: year and {"year": year, "quarter": min(Quarter(year, quarter.number), current).key} for side, year in beside.items()},
        "days": (quarter.end - quarter.start).days + 1, "days_passed": (min(day, quarter.beside(1).start) - quarter.start).days,
        "empty": not db.scalar(select(exists().where(LIVE, Entry.invoice_date.between(quarter.start, quarter.end)))),
        "latest": latest_quarter(db, current),
        "figures": quarter_figures(db, quarter), "open": _open(db, iso),
        "vat_return": _vat_reminder(db, day) if count else None, "documents": documents.waiting(db, now),
    }
