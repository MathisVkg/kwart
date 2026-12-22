"""The VAT page (spec 5.5): the estimate of a quarter, entry by entry, and what is worth checking. The figures come from figures.py."""

from datetime import date, datetime

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session as Db

from .entries import Problem, log
from .figures import Line, Quarter, vat_details, vat_lines
from .jobs import today
from .models import Contact, Entry, VatHintSeen
from .overview import LIVE, latest_quarter, years_with_entries


def _beside(quarter: Quarter, current: Quarter, years: set[int]) -> dict:
    """As on the ring: every quarter that has started, of this year and of each year with entries."""
    before, after = quarter.beside(-1), quarter.beside(1)
    if before.year not in years:
        before = max((Quarter(year, 4) for year in years if year < quarter.year), default=None)
    if after.year not in years:
        after = min((Quarter(year, 1) for year in years if year > quarter.year), default=None)
    return {"previous": before and before.key, "next": after.key if after and after <= current else None}


def _hints(lines: list[Line]) -> dict[tuple[int, str], Line]:
    """What could be a mistake. They never change a figure."""
    found = {}
    with_vat = {x.entry for x in lines if x.vat}
    for line in lines:
        if line.direction == "out" and line.treatment == "belgium" and line.entry not in with_vat:
            found.setdefault((line.entry, "no_vat"), line)
        if line.deductible_vat and line.part == 0 and line.default > 0:
            found.setdefault((line.entry, "nothing_deducted"), line)
        if line.direction == "in" and line.treatment != "belgium" and line.vat:
            found.setdefault((line.entry, "charged_abroad"), line)
    return found


def vat_page(db: Db, wanted: str | None, now: datetime) -> dict:
    """The current quarter, or another one that has started."""
    current = Quarter.of(date.fromisoformat(today(now)))
    quarter = min(Quarter.parse(wanted), current) if wanted else current
    lines = vat_lines(db, quarter.start, quarter.end)
    found = vat_details(lines)
    names = dict(db.execute(select(Contact.id, Contact.name).where(Contact.id.in_({x.contact for x in lines}))).all())
    for section in found["sections"].values():
        for row in section["rows"]:
            row["name"] = names[row.pop("contact")]
    seen = set(db.execute(select(VatHintSeen.entry_id, VatHintSeen.hint).where(VatHintSeen.entry_id.in_({x.entry for x in lines}))).tuples())
    return {
        "count": db.scalar(select(func.count(Entry.id)).where(LIVE)), "quarter": quarter.key, "current": quarter == current,
        **_beside(quarter, current, years_with_entries(db) | {current.year}),
        "empty": not lines, "latest": latest_quarter(db, current), **found,
        "hints": [{"entry": entry, "hint": hint, "date": line.day, "name": names[line.contact], "category": line.category, "default": line.default, "treatment": line.treatment}
                  for (entry, hint), line in _hints(lines).items() if (entry, hint) not in seen],
    }


def looks_right(db: Db, number: int, hint: str, ip: str | None, now: datetime) -> None:
    """Hides a hint, until that entry changes."""
    entry = db.get(Entry, number, with_for_update=True)
    if entry is None or entry.deleted_at:
        raise Problem("gone", 404)
    if db.scalar(insert(VatHintSeen).values(entry_id=number, hint=hint, seen_at=now).on_conflict_do_nothing().returning(VatHintSeen.hint)):
        log(db, "vat_hint_seen", entry, ip)
    db.commit()
