"""Answer sheets: the empty form, and reading a filled one."""

from __future__ import annotations

import re
from pathlib import Path

from kwart.extraction import VatLine
from kwart.extraction.parse import find_dates, normalise_vat, to_cents, to_rate, vat_format
from kwart.extraction.types import FIELDS

SHEET = """\
# Answer sheet for {name}
# Open the document and fill in what it says. Leave a field empty if it isn't in the document.
# When everything is filled in, change "done: no" to "done: yes". Other sheets are skipped.
done: no

# The other company: the supplier, or the client if your own company sent the document. Never your own
party_name:
# Look in the footer too. With its country letters: BE 0123.456.789
vat_number:
# Two letters: BE, FR, DE, US...
country:
# invoice, credit_note or receipt
doc_type:
invoice_number:
# 31/12/2026
invoice_date:
# If only a term such as "30 days" is printed, write the date it works out to
# Leave empty if neither is printed. Don't repeat the invoice date
due_date:
# One line per VAT rate printed, including 0%: net | rate | VAT. For example: vat_line: 1.000,00 | 21 | 210,00
# Use amounts without a minus sign, also on a credit note. Leave empty if no VAT rate is shown.
vat_line:
vat_line:
vat_line:
# Including VAT
total:
# EUR, USD...
currency:
# yes only if the document says so: reverse charge, autoliquidation, btw verlegd, article 196... Otherwise no
reverse_charge:
"""

_EXPECTED = {
    "done": "yes or no",
    "vat_number": "country letters and number, such as BE 0123.456.789",
    "country": "two letters, such as BE, FR or US (GB for the United Kingdom, GR for Greece)",
    "doc_type": "invoice, credit_note or receipt",
    "invoice_date": "one date, such as 31/12/2026",
    "due_date": "one date, such as 31/12/2026",
    "vat_line": "net | rate | VAT, such as 1.000,00 | 21 | 210,00",
    "total": "one amount, such as 1.210,00",
    "currency": "three letters, such as EUR",
    "reverse_charge": "yes or no",
}


class SheetError(Exception):
    """Every problem in one sheet. Names lines and formats, never what was written."""

    def __init__(self, problems: list[str]) -> None:
        super().__init__("; ".join(problems))
        self.problems = problems


def load_sheet(path: Path) -> dict | None:
    """The answers, or None when the sheet isn't marked as done."""
    answers: dict = {name: None for name in FIELDS}
    answers["vat_lines"] = []
    done, problems, filled, broken = False, [], set(), set()
    for number, row in enumerate(path.read_text("utf-8-sig", "replace").splitlines(), 1):
        row = row.strip()
        if not row or row.startswith("#"):
            continue
        key, colon, value = row.partition(":")
        key, value = key.strip().lower(), value.strip()
        if not colon or key == "vat_lines" or key not in (*FIELDS, "vat_line", "done"):
            problems.append(f"line {number} is not a known field. Expected: a field name from the sheet, a colon, then the value")
            continue
        if not value:
            continue
        if key in filled and key != "vat_line":
            problems.append(f"line {number} ({key}) is filled in twice. Expected: one line")
            continue
        filled.add(key)
        try:
            parsed = _answer(key, value)
        except ValueError:
            broken.add(key)
            problems.append(f"line {number} ({key}) can't be understood. Expected: {_EXPECTED[key]}")
            continue
        if key == "done":
            done = parsed
        elif key == "vat_line":
            answers["vat_lines"].append(parsed)
        else:
            answers[key] = parsed
    if not done and "done" not in broken:
        return None
    for needed in ("doc_type", "total"):
        if needed not in filled:
            problems.append(f"{needed} is empty. Expected: {_EXPECTED[needed]}")
    if problems:
        raise SheetError(problems)
    answers["reverse_charge"] = bool(answers["reverse_charge"])
    return answers


def _answer(key: str, value: str):
    if key in ("invoice_date", "due_date"):
        dates = find_dates(value, month_first=False)
        if len(dates) != 1:
            raise ValueError
        return dates[0].value
    if key == "total":
        return _amount(value)
    if key == "vat_line":
        net, rate, vat = value.split("|")
        basis_points = to_rate(rate)
        if basis_points is None:
            raise ValueError
        return VatLine(_amount(net), basis_points, _amount(vat))
    if key in ("reverse_charge", "done"):
        if value.lower() not in ("yes", "no"):
            raise ValueError
        return value.lower() == "yes"
    if key == "doc_type":
        kind = re.sub(r"[\s-]+", "_", value.lower())
        if kind not in ("invoice", "credit_note", "receipt"):
            raise ValueError
        return kind
    if key == "vat_number":
        if not vat_format(normalise_vat(value)):
            raise ValueError
        return value
    if key == "country":
        if not re.fullmatch(r"[A-Za-z]{2}", value) or value.upper() in ("UK", "EL"):
            raise ValueError
        return value.upper()
    if key == "currency":
        if not re.fullmatch(r"[A-Za-z]{3}", value):
            raise ValueError
        return value.upper()
    return value


_AMOUNT = re.compile(r"-?(?:\d{1,3}(?:([ .,'])\d{3})(?:\1\d{3})*|\d+)(?:[.,]\d{1,2})?")


def _amount(text: str) -> int:
    plain = re.sub(r"€|\$|£|\b[A-Za-z]{3}\b", "", text.replace("\u00a0", " ").replace("\u202f", " ")).strip()
    cents = to_cents(plain) if _AMOUNT.fullmatch(plain) else None
    if cents is None:
        raise ValueError
    return abs(cents)
