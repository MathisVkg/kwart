"""The checks of spec 3.3, except duplicates. They only add flags, never values."""

from __future__ import annotations

from datetime import date

from .parse import vat_check, vat_format, vat_of
from .types import Context, Document, Extraction, VatLine

TOLERANCE = 2          # cents
BELGIAN_RATES = {0, 600, 1200, 2100}
CONFIRM = {"calculated", "not EUR"}   # flags the spec always asks for, even on a right value


def line_ok(line: VatLine) -> bool:
    return abs(vat_of(line.net, line.rate) - line.vat) <= TOLERANCE


def sums_to(lines: list[VatLine], total: int) -> bool:
    return abs(sum(x.net + x.vat for x in lines) - total) <= TOLERANCE


def _years_before(day: date, years: int) -> date:
    try:
        return day.replace(year=day.year - years)
    except ValueError:
        return day.replace(year=day.year - years, day=28)


def validate(out: Extraction, doc: Document, ctx: Context) -> Extraction:
    lines, total = out["vat_lines"].value or [], out["total"].value

    if lines and total is not None and not sums_to(lines, total):
        out["vat_lines"].flag("net + VAT is not the total")
        out["total"].flag("net + VAT is not the total")
    if lines and total is None:
        out["vat_lines"].flag("no total to compare with")
    if total is not None and not lines and doc.kind == "xml":
        out["total"].flag("no VAT lines to compare with")
    for number, line in enumerate(lines, 1):
        if not line_ok(line):
            out["vat_lines"].flag(f"line {number}: net x rate is not the VAT")

    # The own company is Belgian, so its sales to Belgian clients follow the same rule.
    if out["country"].value == "BE" and any(x.rate not in BELGIAN_RATES for x in lines):
        out["vat_lines"].flag("not a Belgian VAT rate")

    vat = out["vat_number"].value
    if vat is not None:
        if not vat_format(vat):
            out["vat_number"].flag("invalid format")
        elif vat_check(vat) is False:
            out["vat_number"].flag("check digits are wrong")
        elif doc.kind == "scan" and vat_check(vat) is None:
            out["vat_number"].flag("read by OCR, without check digits to test")

    issued, due = out["invoice_date"].value, out["due_date"].value
    if issued is not None and issued > ctx.today:
        out["invoice_date"].flag("in the future")
    if issued is not None and issued < _years_before(ctx.today, 2):
        out["invoice_date"].flag("over 2 years old")
    if issued and due and due < issued:
        out["due_date"].flag("before the invoice date")

    if out["currency"].value not in (None, "EUR"):
        out["currency"].flag("not EUR")

    if doc.kind != "xml":
        for name, found in out.fields.items():
            if found.value is None or not found.raw:
                continue
            for raw in found.raw.split("\n"):
                if not doc.contains(raw):
                    found.flag("words not found in the document")
                elif name in ("invoice_date", "due_date", "invoice_number", "vat_number") and doc.unsure(raw):
                    found.flag("hard to read")
    return out
