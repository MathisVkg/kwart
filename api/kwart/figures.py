"""The calculations of spec 5, in one place: for the overview, and for the VAT page. Whole cents and basis points only.

The form of an entry does the same sums in the browser, before anything is saved (web/src/lib/amounts.ts).
Both go through tests/api/vat-cases.json, so they can't drift apart.
"""

from collections import defaultdict
from dataclasses import dataclass
from datetime import date, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session as Db

from .models import Category, Entry, EntryLine

FOREIGN = ("reverse_charge_eu", "outside_eu")   # the buyer declares the Belgian VAT


@dataclass(frozen=True, order=True)
class Quarter:
    year: int
    number: int   # 1 to 4

    @classmethod
    def of(cls, day: date) -> "Quarter":
        return cls(day.year, (day.month + 2) // 3)

    @classmethod
    def parse(cls, key: str) -> "Quarter":
        """From a key like 2026-Q4."""
        return cls(int(key[:4]), int(key[6]))

    @property
    def key(self) -> str:
        return f"{self.year}-Q{self.number}"

    def beside(self, by: int) -> "Quarter":
        years, number = divmod(self.number - 1 + by, 4)
        return Quarter(self.year + years, number + 1)

    @property
    def months(self) -> list[date]:
        return [date(self.year, 3 * self.number - 2 + i, 1) for i in range(3)]

    @property
    def start(self) -> date:
        return self.months[0]

    @property
    def end(self) -> date:   # included
        return self.beside(1).start - timedelta(days=1)

    @property
    def due(self) -> date:
        """The VAT return and its payment: the 25th of the month after, without moving for a weekend."""
        return self.beside(1).start.replace(day=25)


def share(cents: int, bp: int) -> int:
    """A part of an amount, to the nearest cent, with halves away from zero: a credit note cancels its invoice exactly."""
    rounded = (2 * abs(cents) * bp + 10000) // 20000
    return -rounded if cents < 0 else rounded


def vat_of_line(direction: str, treatment: str, net: int, rate: int, vat: int, deductible: int) -> tuple[int, int]:
    """Spec 5.1, for one VAT line: what is due to the state, and what is deducted."""
    if direction == "in":
        return vat, 0   # nothing unless it was charged, and what was charged is due
    if treatment in FOREIGN:
        due = share(net, rate)
        return due, share(due, deductible)
    return 0, share(vat, deductible) if treatment == "belgium" else 0


@dataclass(frozen=True)
class Line:
    """One VAT line of an entry, and what it does to the estimate. The overview and the VAT page both add these up."""
    entry: int
    contact: int
    direction: str
    treatment: str
    day: date
    paid: date | None
    category: str
    default: int   # deductible % of the category
    net: int
    rate: int
    vat: int
    part: int      # deductible %
    due: int
    back: int

    @property
    def deductible_vat(self) -> int:
        """The Belgian VAT of an expense, before the deductible % is applied."""
        return 0 if self.direction == "in" else self.due if self.treatment in FOREIGN else self.vat if self.treatment == "belgium" else 0

    def is_in(self, section: str) -> bool:
        if section == "deductible":
            return self.deductible_vat != 0
        return self.due != 0 and (self.direction == "in") == (section == "charged")

    def could_be_in(self, section: str) -> bool:
        """The kind of entry that a section is about, with VAT or without."""
        return self.direction == "in" if section == "charged" else self.direction == "out" and (section == "deductible" or self.treatment in FOREIGN)


SECTIONS = ("charged", "reverse", "deductible")


def vat_lines(db: Db, start: date | None, end: date | None) -> list[Line]:
    """The invoice date decides, paid or not, and deleted entries count nowhere. The latest first, as in the entries list."""
    query = select(
        Entry.id, Entry.contact_id, Entry.direction, Entry.vat_treatment, Entry.invoice_date, Entry.paid_date, Category.key, Category.default_deductible_bp,
        EntryLine.net_cents, EntryLine.vat_rate_bp, EntryLine.vat_cents, EntryLine.deductible_bp,
    ).join(EntryLine, EntryLine.entry_id == Entry.id).join(Category, Category.id == Entry.category_id).where(Entry.deleted_at.is_(None))
    if start:
        query = query.where(Entry.invoice_date >= start)
    if end:
        query = query.where(Entry.invoice_date <= end)
    rows = db.execute(query.order_by(Entry.invoice_date.desc(), Entry.id.desc(), EntryLine.id))
    return [Line(*row, *vat_of_line(row[2], row[3], *row[8:])) for row in rows]


def without_vat(lines: list[Line], section: str) -> set[int]:
    """The entries that a section is about, but that have no VAT in it."""
    return {x.entry for x in lines if x.could_be_in(section)} - {x.entry for x in lines if x.is_in(section)}


def _signed(charged: int, reverse: int, deductible: int) -> dict:
    """As it is shown: + is in the user's favour, − is to pay."""
    return {"charged": -charged, "reverse": -reverse, "deductible": deductible, "balance": deductible - charged - reverse}


def vat_details(lines: list[Line]) -> dict:
    """The estimate, line by line. The rows of a section add up to its total, and the totals to the balance."""
    def row(line: Line, section: str) -> dict:
        found = {"entry": line.entry, "contact": line.contact, "date": line.day, "treatment": line.treatment, "category": line.category,
                 "net": line.net, "rate": line.rate}
        if section == "deductible":
            return found | {"vat": line.deductible_vat, "deductible": line.part, "effect": line.back}
        return found | {"effect": -line.due}

    sections = {one: [row(x, one) for x in lines if x.is_in(one)] for one in SECTIONS}
    totals = {one: sum(x["effect"] for x in rows) for one, rows in sections.items()}
    return {
        "vat": _signed(-totals["charged"], -totals["reverse"], totals["deductible"]),
        "sections": {one: {"rows": rows, "entries": len({x["entry"] for x in rows}), "without": len(without_vat(lines, one))} for one, rows in sections.items()},
    }


def quarter_figures(db: Db, quarter: Quarter) -> dict:
    """Every figure of a quarter."""
    money, unpaid = {"in": 0, "out": 0}, {"in": 0, "out": 0}
    months = {month: {"in": 0, "out": 0} for month in quarter.months}
    categories: dict[str, int] = defaultdict(int)
    charged = reverse = deductible = 0
    for line in vat_lines(db, quarter.start, quarter.end):
        total = line.net + line.vat
        money[line.direction] += total
        months[line.day.replace(day=1)][line.direction] += total
        if line.paid is None:
            unpaid[line.direction] += total
        deductible += line.back
        if line.direction == "in":
            charged += line.due
        else:
            categories[line.category] += total
            reverse += line.due
    estimate = charged + reverse - deductible
    return {
        "in": money["in"], "out": money["out"],
        "vat_charged": charged, "vat_reverse": reverse, "vat_due": charged + reverse, "vat_deductible": deductible, "vat_estimate": estimate,
        "vat": _signed(charged, reverse, deductible),
        "kept": money["in"] - money["out"] - estimate,
        "months": [{"month": month, **sides} for month, sides in months.items()],
        "categories": [{"key": key, "total": total} for key, total in sorted(categories.items(), key=lambda one: (-one[1], one[0]))],
        "unpaid_in": unpaid["in"], "unpaid_out": unpaid["out"],
        # A side where credit notes exceed the invoices is money the other way.
        "to_receive": max(unpaid["in"], 0) + max(-unpaid["out"], 0), "to_pay": max(unpaid["out"], 0) + max(-unpaid["in"], 0),
    }
