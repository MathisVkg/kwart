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


def quarter_figures(db: Db, quarter: Quarter) -> dict:
    """Every figure of a quarter. The invoice date decides, paid or not, and deleted entries count nowhere."""
    lines = db.execute(select(
        Entry.direction, Entry.vat_treatment, Entry.invoice_date, Entry.paid_date, Category.key,
        EntryLine.net_cents, EntryLine.vat_rate_bp, EntryLine.vat_cents, EntryLine.deductible_bp,
    ).join(EntryLine, EntryLine.entry_id == Entry.id).join(Category, Category.id == Entry.category_id).where(
        Entry.deleted_at.is_(None), Entry.invoice_date.between(quarter.start, quarter.end)))
    money, unpaid = {"in": 0, "out": 0}, {"in": 0, "out": 0}
    months = {month: {"in": 0, "out": 0} for month in quarter.months}
    categories: dict[str, int] = defaultdict(int)
    charged = reverse = deductible = 0
    for direction, treatment, day, paid, category, net, rate, vat, part in lines:
        total = net + vat
        money[direction] += total
        months[day.replace(day=1)][direction] += total
        if paid is None:
            unpaid[direction] += total
        if direction == "out":
            categories[category] += total
        due, back = vat_of_line(direction, treatment, net, rate, vat, part)
        deductible += back
        if direction == "in":
            charged += due
        else:
            reverse += due
    estimate = charged + reverse - deductible
    return {
        "in": money["in"], "out": money["out"],
        "vat_charged": charged, "vat_reverse": reverse, "vat_due": charged + reverse, "vat_deductible": deductible, "vat_estimate": estimate,
        "kept": money["in"] - money["out"] - estimate,
        "months": [{"month": month, **sides} for month, sides in months.items()],
        "categories": [{"key": key, "total": total} for key, total in sorted(categories.items(), key=lambda one: (-one[1], one[0]))],
        "unpaid_in": unpaid["in"], "unpaid_out": unpaid["out"],
        # A side where credit notes exceed the invoices is money the other way.
        "to_receive": max(unpaid["in"], 0) + max(-unpaid["out"], 0), "to_pay": max(unpaid["out"], 0) + max(-unpaid["in"], 0),
    }
