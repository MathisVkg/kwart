"""Extractor A: patterns only."""

from __future__ import annotations

import re
from itertools import product

from .parse import (
    EU, Found, due_from_term, find_dates, find_money, find_rates, find_term, find_vat,
    fold, normalise_vat, vat_country,
)
from .types import Context, Document, Extraction, Field, VatLine
from .validate import line_ok, sums_to

_INVOICE = r"(?:invoice|facture|factuur|rechnungs?|credit ?note|credit ?nota|note de credit|gutschrifts?|receipt|ticket|bon)"
_NUMBER_LABEL = re.compile(
    rf"\b{_INVOICE}[\s-]*(?:number|nummer|numero|num|nr|no|n|id|#)(?![a-z])\s*[.°º]*\s*[:.#]*\s*"
    r"|\b(?:numero|n°|nr\.?|nummer) (?:de |du |van )?(?:la )?(?:facture|factuur|rechnung|ticket)\s*:?\s*"
)
_NUMBER_LOOSE = re.compile(rf"\b{_INVOICE}\s*[:#]?\s+(?=\S*\d)")
_TOKEN = re.compile(r"[A-Za-z0-9][A-Za-z0-9/_.-]*")

_DATE_STRONG = re.compile(
    r"\b(?:invoice|billing|facture|factuur|rechnungs?|credit ?note|creditnota|gutschrifts?)[ -]?dat(?:e|um)\b"
    r"|\bdate (?:de |d')?(?:la )?(?:facture|facturation|emission|note)|\b(?:date of issue|issue date|issued(?: on)?)\b"
    r"|\bdatum (?:van de )?factuur\b|\bfacture du\b|\bfactuur van\b|\brechnung vom\b"
)
_DATE_WEAK = re.compile(r"^\W*(?:date|datum|le)\b(?! (?:d'echeance|de livraison|limite|de commande|de prestation))")
_DUE = re.compile(
    r"\b(?:due(?: date| on| by)?|pay(?:able|ment)? (?:due|by|before)|echeance|a payer (?:avant|pour)|date limite"
    r"|verval(?:datum|dag)?|te betalen (?:voor|tegen)|uiterlijk|fallig(?:keit)?(?:sdatum| am| bis)?|zahlbar bis)\b"
)
_TERM_LINE = re.compile(r"\b(?:pay|paiement|payable|paye|terms?|net|echeance|betal|verval|zahl|fallig|due)")

_TOTAL_EXCLUDED = re.compile(
    r"\b(?:sub|sous)[ -]?tota|zwischensumme|\btota\w* (?:ht|htva|hors|excl|exkl|net\b|netto|tva\b|vat\b|btw\b|mwst|tax\b)"
    r"|\bexcl|\bhors\b|\bnetto"
)
_TOTAL_STRONG = re.compile(
    r"\btota\w* (?:ttc|tvac|incl|inkl|general|due|amount|a payer|te betalen|brutto)|\bmontant (?:total|a payer)|\bgrand total"
    r"|\bte betalen|\ba payer\b|\bnet a payer|\b(?:amount|balance) due|\bgesamt(?:betrag|summe)?\b|\brechnungsbetrag|\bendbetrag"
    r"|\bzu zahlen|\btotaalbedrag|\btotaal\b|\bbruttobetrag"
)
_TOTAL_WEAK = re.compile(r"\btotal\b")
_VAT_WORD = re.compile(r"\b(?:tva|btw|vat|mwst|ust|tax|umsatzsteuer|mehrwertsteuer|iva)(?![a-z])")

_REVERSE = re.compile(
    r"reverse[ -]charge|autoliquidation|auto-liquidation|verlegd|steuerschuldnerschaft|cocontractant|medecontractant"
    r"|art(?:icle|ikel|\.)? ?196\b"
)
_CREDIT = re.compile(r"^\W*(?:credit ?note|credit ?nota|note de credit|kredietnota|gutschrift|avoir\b|stornorechnung)")
_BILL = re.compile(r"^\W*(?:(?:tax |commercial |vat )?invoice|facture|factuur|rechnung)")
_RECEIPT = re.compile(r"\b(?:ticket|kasticket|kassaticket|kassabon|recu|receipt|quittung|kassenbon|bon de caisse|bewijsstuk)\b")

_LEGAL = re.compile(
    r"(?<!\w)(?:srl|sprl|bv|bvba|nv|s\.?a\.?|sas|sarl|eurl|gmbh|ag|ug|kg|ltd|limited|llc|inc\.?|corp\.?|plc|b\.v\.|n\.v\."
    r"|s\.r\.l\.|asbl|vzw|sc|cv|comm\.?v|snc|vof|oy|ab|aps|a/s|s\.l\.|sp\. z o\.o\.|pty|pte|s\.p\.a\.)(?!\w)"
)
_COUNTRIES = {
    "BE": "belgium belgique belgie belgien", "FR": "france frankrijk frankreich",
    "NL": "netherlands nederland pays-bas niederlande", "DE": "germany deutschland allemagne duitsland",
    "LU": "luxembourg luxemburg", "IE": "ireland irlande ierland irland", "ES": "spain espana espagne spanje spanien",
    "IT": "italy italia italie italien", "PT": "portugal", "AT": "austria osterreich autriche oostenrijk",
    "PL": "poland polska pologne polen", "SE": "sweden sverige suede zweden schweden", "DK": "denmark danmark danemark",
    "FI": "finland suomi finlande", "CZ": "czechia tschechien tchequie", "EE": "estonia eesti", "GR": "greece grece",
    "GB": "united_kingdom england scotland royaume-uni", "US": "united_states usa etats-unis", "CH": "switzerland suisse schweiz",
    "CA": "canada", "AU": "australia", "SG": "singapore", "JP": "japan", "CN": "china", "IN": "india", "NO": "norway norge",
    "IL": "israel", "HK": "hong_kong", "NZ": "new_zealand",
}
_CURRENCIES = {"EUR": r"€|\beur\b|\beuros?\b", "USD": r"\$|\busd\b", "GBP": r"£|\bgbp\b", "CHF": r"\bchf\b"}


def plain_name(name: str) -> str:
    """A name without case, accents, punctuation and legal form, for comparing."""
    return " ".join(re.sub(r"[^\w]+", " ", _LEGAL.sub(" ", fold(name))).split())


def is_own_name(name: str, ctx: Context) -> bool:
    own = plain_name(ctx.own.name)
    return bool(own) and own in plain_name(name)


def named_countries(text: str) -> list[str]:
    folded = fold(text)
    return [
        code for code, names in _COUNTRIES.items()
        if any(re.search(rf"(?<![\w-]){re.escape(n.replace('_', ' '))}(?![\w-])", folded) for n in names.split())
    ]


def labelled(doc: Document, label: re.Pattern, find, skip: re.Pattern | None = None) -> list[Found]:
    """Values right of a label, or under it when the label is a column header."""
    results = []
    for i, line in enumerate(doc.lines):
        for j, cell in enumerate(line.cells):
            folded = fold(cell.text)
            m = label.search(folded)
            if not m or (skip and skip.search(folded)):
                continue
            hit = find(cell.text[m.end():])
            for other in line.cells[j + 1:]:
                if hit:
                    break
                hit = find(other.text)
                if not hit and sum(c.isalpha() for c in other.text) > 4:
                    break   # another label starts here
            for below in doc.lines[i + 1:i + 3]:
                if hit:
                    break
                for other in below.cells:
                    if other.x0 <= cell.x1 and other.x1 >= cell.x0:
                        hit = find(other.text)
                        if hit:
                            break
            if hit:
                results.append(hit[0])
    return results


def _distinct(found: list[Found]) -> dict:
    values: dict = {}
    for f in found:
        values.setdefault(f.value, f)
    return values


def extract_rules(doc: Document, ctx: Context) -> Extraction:
    out = Extraction()
    _parties(doc, ctx, out)
    _type(doc, out)
    _invoice_number(doc, out)
    _dates(doc, out)
    _amounts(doc, out)
    _currency(doc, out)
    out["reverse_charge"] = Field(_REVERSE.search(fold(doc.text)) is not None)
    return out


# --- Parties ---------------------------------------------------------------

def other_vat_numbers(doc: Document, ctx: Context) -> dict[str, Found]:
    """Every distinct VAT number except the own one."""
    own = normalise_vat(ctx.own.vat)
    return _distinct([f for line in doc.lines for c in line.cells for f in find_vat(c.text) if f.value != own])


def _parties(doc: Document, ctx: Context, out: Extraction) -> None:
    numbers = other_vat_numbers(doc, ctx)
    if numbers:
        value, first = next(iter(numbers.items()))
        out["vat_number"] = Field(value, first.raw)
        out["country"] = Field(vat_country(value))
        if len(numbers) > 1:
            out["vat_number"].flag("several VAT numbers in the document")
            out["country"].flag("several VAT numbers in the document")
        elif not ctx.own.vat:
            out["vat_number"].flag("own VAT number is not set, so this could be yours")
    else:
        named = named_countries(doc.text)
        foreign = [c for c in named if c != "BE"]
        if named:
            out["country"] = Field((foreign or named)[0])
            if len(foreign) != 1:
                out["country"].flag("not certain")

    candidates: dict[str, str] = {}
    for line in doc.lines:
        for cell in line.cells:
            if len(cell.text) <= 60 and _LEGAL.search(fold(cell.text)) and not is_own_name(cell.text, ctx):
                if plain_name(cell.text):
                    candidates.setdefault(plain_name(cell.text), cell.text)
    if candidates:
        name = next(iter(candidates.values()))
        out["party_name"] = Field(name, name)
        if len(candidates) > 1:
            out["party_name"].flag("several company names in the document")
        return
    for line in doc.lines:
        for cell in line.cells:
            folded = fold(cell.text)
            if sum(x.isalpha() for x in folded) > 2 and not is_own_name(cell.text, ctx) \
                    and not _BILL.search(folded) and not _CREDIT.search(folded):
                out["party_name"] = Field(cell.text, cell.text)
                out["party_name"].flag("guessed from the first line")
                return


def _type(doc: Document, out: Extraction) -> None:
    cells = [fold(c.text) for line in doc.lines for c in line.cells]
    bill = any(_BILL.search(c) for c in cells)
    if any(_CREDIT.search(c) for c in cells):
        out["doc_type"] = Field("credit_note")
    elif not bill and any(_RECEIPT.search(c) for c in cells):
        out["doc_type"] = Field("receipt")
    else:
        out["doc_type"] = Field("receipt" if doc.kind == "scan" and not bill else "invoice")
        if not bill:
            out["doc_type"].flag("no title found")


def _invoice_number(doc: Document, out: Extraction) -> None:
    def token(text: str) -> list[Found]:
        taken = find_dates(text) + find_money(text)
        for m in _TOKEN.finditer(text):
            word = m[0].rstrip(".-/")
            if any(m.start() < t.end and t.start < m.end() for t in taken):
                continue
            if any(c.isdigit() for c in word):
                return [Found(word, word, m.start(), m.start() + len(word))]
            if len(word) > 4:
                return []   # running text, not a number
        return []

    values = _distinct(labelled(doc, _NUMBER_LABEL, token)) or _distinct(labelled(doc, _NUMBER_LOOSE, token))
    if values:
        value, found = next(iter(values.items()))
        out["invoice_number"] = Field(value, found.raw)
        if len(values) > 1:
            out["invoice_number"].flag("several possible numbers")


# --- Dates -----------------------------------------------------------------

def month_first(doc: Document, country: str | None) -> bool | None:
    """Whether 03/04 means March 4. None when nothing in the document tells."""
    if country in EU or country in ("GB", "CH", "NO", "AU", "NZ"):
        return False
    for m in re.finditer(r"(?<![\w./-])(\d{1,2})[/-](\d{1,2})[/-](?:20)?\d\d(?!\w)", doc.text):
        if int(m[1]) > 12:
            return False
        if int(m[2]) > 12:
            return True
    return None


def _dates(doc: Document, out: Extraction) -> None:
    order = month_first(doc, out["country"].value)

    def find(text: str) -> list[Found]:
        return find_dates(text, order)

    strong = _distinct(labelled(doc, _DATE_STRONG, find, skip=_DUE))
    weak = _distinct(labelled(doc, _DATE_WEAK, find, skip=_DUE))
    dues = _distinct(labelled(doc, _DUE, find))
    every = _distinct([f for line in doc.lines for c in line.cells for f in find(c.text)])
    rest = {v: f for v, f in every.items() if v not in dues}

    def put(name: str, values: dict, reason: str = "") -> None:
        value, found = next(iter(values.items()))
        out[name] = Field(value, found.raw)
        if found.unsure:
            out[name].flag("day and month could be swapped")
        if len(values) > 1:
            out[name].flag("several possible dates")
        elif reason:
            out[name].flag(reason)

    if strong or weak:
        put("invoice_date", strong or weak)
    elif rest:
        fine = len(rest) == 1 and out["doc_type"].value == "receipt"
        put("invoice_date", rest, "" if fine else "no label next to this date")

    issued = out["invoice_date"].value
    if dues:
        put("due_date", dues)
    elif issued:
        terms = [t for line in doc.lines if _TERM_LINE.search(fold(line.text)) and (t := find_term(line.text))]
        terms = terms or [f.value for f in labelled(doc, _TERM_LINE, _term)]
        if terms:
            days, month_end, raw = max(terms)
            out["due_date"] = Field(due_from_term(issued, days, month_end), raw)
            out["due_date"].flag("calculated")


# --- Amounts ---------------------------------------------------------------

def _term(text: str) -> list[Found]:
    term = find_term(text)
    return [Found(term, term[2], 0, len(text))] if term else []


def vat_mentioned(doc: Document) -> bool:
    """True if a VAT rate above 0, or an amount on a VAT row, is printed anywhere."""
    for line in doc.lines:
        folded = fold(line.text)
        if any(r > 0 for r in find_rates(line.text)):
            return True
        if _VAT_WORD.search(folded) and not _TOTAL_STRONG.search(folded) and not _TOTAL_EXCLUDED.search(folded) \
                and not find_vat(line.text) and any(f.value for f in find_money(line.text)):
            return True
    return False


def labelled_totals(doc: Document) -> list[int]:
    """Distinct totals, the clearest labels first."""
    def last(text: str) -> list[Found]:
        return find_money(text)[-1:]

    strong = labelled(doc, _TOTAL_STRONG, last, skip=_TOTAL_EXCLUDED)
    weak = labelled(doc, _TOTAL_WEAK, last, skip=_TOTAL_EXCLUDED)
    return list(dict.fromkeys(abs(f.value) for f in strong + weak))


def printed_amounts(doc: Document) -> dict[int, str]:
    """Every amount in the document, without its sign, with the words it came from."""
    raws: dict[int, str] = {}
    for line in doc.lines:
        for cell in line.cells:
            for f in find_money(cell.text):
                raws.setdefault(abs(f.value), f.raw)
    return raws


def _amounts(doc: Document, out: Extraction) -> None:
    raws = printed_amounts(doc)
    rows = [(line, list(dict.fromkeys(abs(f.value) for c in line.cells for f in find_money(c.text)))) for line in doc.lines]
    rates_in_doc = {r for line in doc.lines for r in find_rates(line.text) if r > 0}

    options: dict[int, set[VatLine]] = {}
    for line, amounts in rows:
        is_vat = _VAT_WORD.search(fold(line.text)) is not None
        rates = set(find_rates(line.text))
        if not rates:   # a "21" or "21,00" column, or a VAT row without its rate
            rates = {r * 100 for r in (6, 12, 21) if any(re.fullmatch(rf"{r}(?:[.,]00?)?", c.text) for c in line.cells)}
            rates = rates or (rates_in_doc if is_vat else set())
        for rate in rates:
            found = options.setdefault(rate, set())
            if rate == 0:
                found |= {VatLine(n, 0, 0) for n in amounts if n and (0 in amounts or is_vat)}
                continue
            same_row = {VatLine(n, rate, v) for n in amounts for v in amounts if n > v > 0 and line_ok(VatLine(n, rate, v))}
            found |= same_row
            if is_vat and not same_row:
                found |= {VatLine(n, rate, v) for v in amounts if v for n in raws if n > v and line_ok(VatLine(n, rate, v))}

    totals = labelled_totals(doc)
    groups = [[None, *sorted(v, key=lambda x: -x.net)[:10]] for v in list(options.values())[:4] if v]
    solutions: dict[tuple, tuple[int, list[VatLine]]] = {}
    for combo in product(*groups):
        lines = [x for x in combo if x]
        if not any(x.vat for x in lines):
            continue
        for total in totals or raws:
            if sums_to(lines, total):
                solutions.setdefault(tuple(sorted((x.rate, x.net, x.vat) for x in lines)), (total, lines))

    if solutions:
        total, lines = max(solutions.values(), key=lambda s: (s[0], len(s[1])))
        put_amounts(out, total, sorted(lines, key=lambda x: -x.rate), raws)
        if len(solutions) > 1:
            out["vat_lines"].flag("several combinations fit")
        if len({t for t, _ in solutions.values()}) > 1:
            out["total"].flag("several combinations fit")
        if not totals:
            out["total"].flag("no label next to this amount")
        return

    if not totals:
        return
    put_amounts(out, totals[0], [], raws)
    if vat_mentioned(doc):
        out["total"].flag("VAT is mentioned, but the amounts do not add up")
    elif len(totals) > 1:
        out["total"].flag("several possible totals")
    elif sum(totals[0] in amounts for _, amounts in rows) < 2:
        out["total"].flag("nothing to compare this amount with")
    zero = VatLine(totals[0], 0, 0)
    if zero in options.get(0, ()) and not out["total"].reasons:
        out["vat_lines"] = Field([zero])


def put_amounts(out: Extraction, total: int, lines: list[VatLine], raws: dict[int, str]) -> None:
    out["total"] = Field(total, raws.get(total, ""))
    if lines:
        words = [raws[a] for x in lines for a in (x.net, x.vat) if a in raws]
        out["vat_lines"] = Field(lines, "\n".join(dict.fromkeys(words)))


def _currency(doc: Document, out: Extraction) -> None:
    text = fold(doc.text)
    counts = {c: len(re.findall(p, text)) for c, p in _CURRENCIES.items()}
    used = [c for c in sorted(counts, key=lambda c: -counts[c]) if counts[c]]
    if used:
        out["currency"] = Field(used[0])
        if len(used) > 1:
            out["currency"].flag("several currencies in the document")
