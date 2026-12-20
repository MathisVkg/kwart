"""Reads Peppol UBL invoices and credit notes directly."""

from __future__ import annotations

import xml.etree.ElementTree as ET
from datetime import date
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from xml.parsers import expat

from .parse import due_from_term, find_term, normalise_vat, vat_country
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


def extract_ubl(data: bytes, ctx: Context) -> Extraction:
    root = _parse(data)
    out = Extraction()

    def put(name, value, raw=""):
        out[name] = Field(value, raw)

    supplier = root.find("AccountingSupplierParty/Party")
    customer = root.find("AccountingCustomerParty/Party")
    own = normalise_vat(ctx.own.vat)
    party = customer if own and _vat(supplier) == own else supplier
    vat = _vat(party)
    put("party_name", _text(party, "PartyLegalEntity/RegistrationName", "PartyName/Name"))
    put("vat_number", vat)
    put("country", _text(party, "PostalAddress/Country/IdentificationCode") or (vat_country(vat) if vat else None))

    credit = root.tag == "CreditNote" or _text(root, "InvoiceTypeCode") == "381"
    put("doc_type", "credit_note" if credit else "invoice")
    put("invoice_number", _text(root, "ID"))
    issued = _iso(_text(root, "IssueDate"))
    put("invoice_date", issued)
    put("currency", _text(root, "DocumentCurrencyCode"))

    put("due_date", _iso(_text(root, "DueDate", "PaymentMeans/PaymentDueDate")))
    terms = _text(root, "PaymentTerms/Note")
    if out["due_date"].value is None and issued and terms and (term := find_term(terms)):
        put("due_date", due_from_term(issued, term[0], term[1]), term[2])
        out["due_date"].flag("calculated")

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
