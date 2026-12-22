"""Reads Peppol UBL invoices and credit notes directly."""

from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from datetime import date
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from xml.parsers import expat

from .parse import due_from_term, find_dates, find_term, fold, normalise_vat, vat_country
from .rules import _DUE, _PAID, is_own_vat, plain_name, says_paid_at_once
from .types import Context, Extraction, Field, ReadError, VatLine


def _parse(data: bytes) -> ET.Element:
    # UBL never needs a DOCTYPE. Refusing it rules out entities of every kind.
    def refuse(*_):
        raise ReadError("the XML contains a DOCTYPE, which is refused")

    checker = expat.ParserCreate()
    checker.StartDoctypeDeclHandler = refuse
    try:
        checker.Parse(data, True)
        root = ET.fromstring(data)
    except (expat.ExpatError, ET.ParseError, ValueError, LookupError):
        raise ReadError("the XML is damaged") from None
    for element in root.iter():
        if isinstance(element.tag, str):
            element.tag = element.tag.rsplit("}", 1)[-1]
    if root.tag not in ("Invoice", "CreditNote"):   # may be inside a Peppol envelope
        root = next((e for e in root.iter() if e.tag in ("Invoice", "CreditNote")), root)
    if root.tag not in ("Invoice", "CreditNote"):
        raise ReadError("the XML is not a UBL invoice or credit note")
    return root


def _text(node: ET.Element | None, *paths: str) -> str | None:
    for path in paths:
        found = node.findtext(path) if node is not None else None
        if found and found.strip():
            return " ".join(found.split())
    return None


def _scaled(text: str | None) -> int | None:
    """'21.00' becomes 2100: cents for amounts, basis points for rates."""
    try:
        return int((Decimal(text) * 100).quantize(Decimal(1), ROUND_HALF_UP)) if text else None
    except (InvalidOperation, ValueError, OverflowError):
        return None


def _iso(text: str | None) -> date | None:
    try:
        return date.fromisoformat(text[:10]) if text else None
    except ValueError:
        return None


def _vat(party: ET.Element | None) -> str | None:
    for scheme in party.findall("PartyTaxScheme") if party is not None else []:
        if (_text(scheme, "TaxScheme/ID") or "VAT").upper() == "VAT" and _text(scheme, "CompanyID"):
            return normalise_vat(_text(scheme, "CompanyID"))
    return None


_CARD_CASH_DEBIT = {"10", "48", "49", "54", "55", "59"}   # UNCL 4461: cash, card, direct debit


_CARD_CASH, _DEBIT = {"10", "48", "54", "55"}, {"49", "59"}


def paid_at_once(data: bytes) -> bool:
    """Paid by card or in cash, says the code or a note. Never for a direct debit."""
    root = _parse(data)
    codes = {_text(e, ".") for e in root.findall("PaymentMeans/PaymentMeansCode")}
    if codes & _DEBIT or root.find("PaymentMeans/PaymentMandate") is not None:
        return False
    notes = " ".join(" ".join((e.text or "").split()) for e in root.iter() if e.tag in ("Note", "InstructionNote"))
    return bool(codes & _CARD_CASH) or says_paid_at_once(notes)


def _due_date(root: ET.Element, issued: date | None, out: Extraction) -> None:
    """A printed due date anywhere it may stand, then a term, then payment by card, cash or direct debit."""
    for path in ("DueDate", "PaymentMeans/PaymentDueDate", "PaymentTerms/PaymentDueDate", "PaymentTerms/SettlementPeriod/EndDate"):
        for element in root.findall(path):
            if (due := _iso(_text(element, "."))):
                out["due_date"] = Field(due)
                return
    payment = [e for part in ("PaymentMeans", "PaymentTerms") for p in root.findall(part) for e in p.iter()]
    notes = " ".join(" ".join((e.text or "").split()) for e in [*(e for e in root.iter() if e.tag == "Note"), *payment])
    mandate = any(e.tag == "PaymentMandate" for e in payment)   # a direct debit mandate
    for found in find_dates(notes, month_first=False):
        if _DUE.search(fold(notes[max(0, found.start - 60):found.start])):
            out["due_date"] = Field(found.value)
            return
    if not issued:
        return
    if (term := find_term(notes)):
        out["due_date"] = Field(due_from_term(issued, term[0], term[1]), term[2], ["calculated"])
    elif mandate or {_text(e, ".") for e in root.findall("PaymentMeans/PaymentMeansCode")} & _CARD_CASH_DEBIT or _PAID.search(fold(notes)):
        out["due_date"] = Field(issued, "", ["calculated"])


def _is_own(party: ET.Element | None, ctx: Context) -> bool:
    """By VAT number. A party without one can still carry it as its company or Peppol number. Otherwise by name."""
    vat = _vat(party)
    numbers = [_text(party, path) for path in ("PartyLegalEntity/CompanyID", "EndpointID", "PartyIdentification/ID")]
    if not vat and any(is_own_vat(re.sub(r"^\d{4}:", "", number), ctx) for number in numbers if number):
        return True
    names = [_text(party, path) for path in ("PartyName/Name", "PartyLegalEntity/RegistrationName")]
    own = plain_name(ctx.own.name)
    return is_own_vat(vat, ctx) if vat else bool(own) and any(plain_name(name) == own for name in names if name)


def named_companies(data: bytes, ctx: Context) -> tuple[set[str], set[str]]:
    """The seller and the buyer, as far as they aren't the own company."""
    root = _parse(data)
    others = [p for p in (root.find(f"Accounting{side}Party/Party") for side in ("Supplier", "Customer")) if p is not None and not _is_own(p, ctx)]
    names = {_text(p, path) for p in others for path in ("PartyName/Name", "PartyLegalEntity/RegistrationName")}
    return {vat for p in others if (vat := _vat(p))}, {name for name in names if name}


def extract_ubl(data: bytes, ctx: Context, side: str | None = None) -> Extraction:
    root = _parse(data)
    out = Extraction()

    def put(name, value, raw=""):
        out[name] = Field(value, raw)

    supplier = root.find("AccountingSupplierParty/Party")
    customer = root.find("AccountingCustomerParty/Party")
    sent, received = _is_own(supplier, ctx), _is_own(customer, ctx)
    out.direction = Field("in" if sent and not received else "out", "", [] if sent != received else
                          ["signs contradict each other" if sent else "own company not found"])
    if side:
        out.direction.value = side
    party = customer if out.direction.value == "in" else supplier
    vat = _vat(party)
    # The trade name first: it is the name printed on the invoice. The registered name is the fallback.
    put("party_name", _text(party, "PartyName/Name", "PartyLegalEntity/RegistrationName"))
    put("vat_number", vat)
    put("country", _text(party, "PostalAddress/Country/IdentificationCode") or (vat_country(vat) if vat else None))

    credit = root.tag == "CreditNote" or _text(root, "InvoiceTypeCode") == "381"
    put("doc_type", "credit_note" if credit else "invoice")
    put("invoice_number", _text(root, "ID"))
    issued = _iso(_text(root, "IssueDate"))
    put("invoice_date", issued)
    put("currency", _text(root, "DocumentCurrencyCode"))

    _due_date(root, issued, out)

    total = _scaled(_text(root, "LegalMonetaryTotal/TaxInclusiveAmount"))
    sign = -1 if credit and (total or 0) < 0 else 1   # credit notes are read as positive amounts
    put("total", sign * total if total is not None else None)

    lines, reverse, broken = [], False, False
    for group in root.findall("TaxTotal"):
        subtotals = group.findall("TaxSubtotal")
        for sub in subtotals:
            net, tax = _scaled(_text(sub, "TaxableAmount")), _scaled(_text(sub, "TaxAmount"))
            rate = _scaled(_text(sub, "TaxCategory/Percent") or "0")
            reverse |= _text(sub, "TaxCategory/ID") in ("AE", "K")
            if net is None or tax is None or rate is None:
                broken = True
            else:
                lines.append(VatLine(sign * net, rate, sign * tax))
        if subtotals:
            break   # a second TaxTotal only repeats the VAT in the accounting currency
    put("vat_lines", lines or None)
    if broken:
        out["vat_lines"].flag("a VAT line is incomplete")
    put("reverse_charge", reverse)
    return out
