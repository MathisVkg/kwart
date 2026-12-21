"""Turns printed words into values. Amounts are cents, rates are basis points."""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from datetime import date, timedelta


def fold(text: str) -> str:
    """Lower case without accents, keeping the length so positions still match."""
    return "".join(_fold_char(c) for c in text)


def _fold_char(char: str) -> str:
    if char == "\u2116":   # the numero sign, as in "№ de facture"
        return "n"
    base = unicodedata.normalize("NFKD", char)[0].lower()
    return base if len(base) == 1 else char


def half_up(numerator: int, denominator: int) -> int:
    sign = -1 if numerator < 0 else 1
    return sign * ((2 * abs(numerator) + denominator) // (2 * denominator))


def vat_of(net: int, rate: int) -> int:
    return half_up(net * rate, 10000)


# --- Amounts ---------------------------------------------------------------

_CURRENCY = r"(?:€|\$|£|\bEUR\b|\bUSD\b|\bGBP\b|\bCHF\b)"
_GROUPED = r"\d{1,3}(?:(?P<sep>[ .,'])\d{3})(?:(?P=sep)\d{3})*"
_MONEY = re.compile(
    rf"(?<![\w.,/])(?<!\d[-:])(?P<minus>-\s?)?(?:€\s?|\$\s?|£\s?)?(?P<minus2>-\s?)?"
    rf"(?P<num>(?:{_GROUPED}|\d+)[.,]\d{{2}})(?![\w]|[.,/:-]\d|\s?%)(?P<after>-(?!\w))?"
)
_WHOLE = re.compile(
    rf"(?:{_CURRENCY}\s?(?P<a>{_GROUPED.replace('sep', 's1')}|\d+)(?![\w]|[.,/:-]\d|\s?%)"
    rf"|(?<![\w.,/:-])(?P<b>{_GROUPED.replace('sep', 's2')}|\d+)\s?(?:€|EUR\b|\$|USD\b|£|GBP\b))"
)


@dataclass(frozen=True)
class Found:
    value: object
    raw: str
    start: int
    end: int
    unsure: bool = False


def to_cents(number: str) -> int | None:
    digits = re.sub(r"[^\d.,]", "", number).strip(".,")
    if not digits:
        return None
    decimals = re.search(r"[.,](\d{1,2})$", digits)
    whole = re.sub(r"\D", "", digits[: decimals.start()] if decimals else digits)
    cents = int(whole or 0) * 100 + (int(decimals.group(1).ljust(2, "0")) if decimals else 0)
    return -cents if "-" in number else cents


def find_money(text: str) -> list[Found]:
    found, taken = [], []
    for m in _MONEY.finditer(text):
        negative = m["minus"] or m["minus2"] or m["after"]
        cents = to_cents(m["num"])
        found.append(Found(-cents if negative else cents, m["num"], m.start(), m.end()))
        taken.append(m.span())
    for m in _WHOLE.finditer(text):
        if any(m.start() < e and s < m.end() for s, e in taken):
            continue
        raw = m["a"] or m["b"]
        found.append(Found(to_cents(raw), raw, m.start(), m.end()))
    return sorted(found, key=lambda f: f.start)


_RATE = re.compile(r"(?<![\d.,])(\d{1,2})(?:[.,](\d{1,2}))?\s?%")


def find_rates(text: str) -> list[int]:
    return [int(m[1]) * 100 + int((m[2] or "0").ljust(2, "0")) for m in _RATE.finditer(text)]


def to_rate(text: str) -> int | None:
    found = find_rates(text if "%" in text else text.strip() + "%")
    return found[0] if len(found) == 1 else None


# --- Dates -----------------------------------------------------------------

_MONTHS = {}
for _names in (
    "january february march april may june july august september october november december",
    "janvier fevrier mars avril mai juin juillet aout septembre octobre novembre decembre",
    "januari februari maart april mei juni juli augustus september oktober november december",
    "januar februar marz april mai juni juli august september oktober november dezember",
    "jan feb mar apr may jun jul aug sep oct nov dec",
    "janv fevr mrt avr mei juin juil aou sept okt nov dez",
):
    for _i, _name in enumerate(_names.split(), 1):
        _MONTHS[_name] = _i
_MONTH = "(" + "|".join(sorted(_MONTHS, key=len, reverse=True)) + r")\b\.?"

_ISO = re.compile(r"(?<![\w./-])(20\d\d)[-/.](\d{1,2})[-/.](\d{1,2})(?![\w]|[./-]\d)")
_NUMERIC = re.compile(r"(?<![\w./-])(\d{1,2})\s?([-/.])\s?(\d{1,2})\s?\2\s?(20\d\d|\d\d)(?![\w]|[./-]\d)")
_DAY_FIRST = re.compile(rf"(?<!\w)(\d{{1,2}})(?:er|st|nd|rd|th|e)?[.\s-]*(?:of )?{_MONTH}[\s,-]*(20\d\d)(?!\w)")
_MONTH_FIRST = re.compile(rf"(?<!\w){_MONTH}\s*(\d{{1,2}})(?:st|nd|rd|th)?,?\s+(20\d\d)(?!\w)")


def _date(y: int, m: int, d: int) -> date | None:
    try:
        return date(y, m, d)
    except ValueError:
        return None


def find_dates(text: str, month_first: bool | None = None) -> list[Found]:
    """month_first=None marks 03/04/2026 as unsure; day first is still the value."""
    folded, found = fold(text), []

    def add(value, m, unsure=False):
        if value and not any(m.start() < f.end and f.start < m.end() for f in found):
            found.append(Found(value, text[m.start():m.end()], m.start(), m.end(), unsure))

    for m in _ISO.finditer(folded):
        add(_date(int(m[1]), int(m[2]), int(m[3])), m)
    for m in _NUMERIC.finditer(folded):
        a, b, year = int(m[1]), int(m[3]), int(m[4])
        year += 2000 if year < 100 else 0
        day_first, us = _date(year, b, a), _date(year, a, b)
        if m[2] != "." and day_first and us and day_first != us:
            add(us if month_first else day_first, m, month_first is None)
        else:
            add(day_first or (us if m[2] != "." else None), m)
    for m in _DAY_FIRST.finditer(folded):
        add(_date(int(m[3]), _MONTHS[m[2]], int(m[1])), m)
    for m in _MONTH_FIRST.finditer(folded):
        add(_date(int(m[3]), _MONTHS[m[1]], int(m[2])), m)
    return sorted(found, key=lambda f: f.start)


_TERM = re.compile(
    r"(?<![\w.,])(\d{1,3})\s*(?:calendar |kalender)?(?:days?|jours?|dagen|dag|tagen?|tage|jrs?)\b"
    r"(?P<eom>[^.\n]{0,12}(?:end of (?:the )?month|fin de mois|einde maand|monatsende))?"
)


def find_term(text: str) -> tuple[int, bool, str] | None:
    """(days, then end of month, words). Several terms: the longest one."""
    terms = [(int(m[1]), bool(m["eom"]), text[m.start():m.end()]) for m in _TERM.finditer(fold(text))]
    return max(terms, default=None)


def due_from_term(start: date, days: int, end_of_month: bool) -> date:
    due = start + timedelta(days=days)
    if end_of_month:
        due = (due.replace(day=28) + timedelta(days=4)).replace(day=1) - timedelta(days=1)
    return due


# --- VAT numbers -----------------------------------------------------------

_VAT_BODY = {
    "AT": r"U\d{8}", "BE": r"[01]?\d{9}", "BG": r"\d{9,10}", "CY": r"\d{8}[A-Z]",
    "CZ": r"\d{8,10}", "DE": r"\d{9}", "DK": r"\d{8}", "EE": r"\d{9}", "EL": r"\d{9}",
    "ES": r"[A-Z0-9]\d{7}[A-Z0-9]", "FI": r"\d{8}", "FR": r"[A-Z0-9]{2}\d{9}", "HR": r"\d{11}",
    "HU": r"\d{8}", "IE": r"\d[A-Z0-9+*]\d{5}[A-Z]{1,2}", "IT": r"\d{11}", "LT": r"(?:\d{12}|\d{9})",
    "LU": r"\d{8}", "LV": r"\d{11}", "MT": r"\d{8}", "NL": r"\d{9}B\d{2}", "PL": r"\d{10}",
    "PT": r"\d{9}", "RO": r"\d{6,10}", "SE": r"\d{12}", "SI": r"\d{8}", "SK": r"\d{10}",
    "GB": r"(?:\d{12}|\d{9})", "XI": r"(?:\d{12}|\d{9})", "CHE": r"\d{9}", "NO": r"\d{9}",
}
EU = frozenset(_VAT_BODY) - {"GB", "XI", "CHE", "NO"} | {"GR"}


def _spaced(body: str) -> str:
    """Allow one separator between any two characters of a number."""
    parts = re.findall(r"(\\d|\[[^\]]+\]|[A-Z])(\{[\d,]+\}|\?)?|(\(\?:|\||\))", body)
    out = ""
    for unit, count, group in parts:
        if group:
            out += group
        else:
            out += f"(?:[ .-]?{unit}){count or ''}"
    return out


_VAT = {c: re.compile(rf"(?<![A-Za-z0-9]){c}{_spaced(b)}(?![A-Za-z0-9]|[ .-]?\d)") for c, b in _VAT_BODY.items()}
_BE_BARE = re.compile(r"(?<![\w.])[01]\d{3}[. ]?\d{3}[. ]?\d{3}(?![ .]?\d)")
_BE_LABEL = re.compile(r"\b(tva|btw|vat|rpm|rpr|kbo|bce|mwst|ondernemingsnummer|entreprise)\b")


def normalise_vat(text: str) -> str:
    vat = re.sub(r"[^A-Z0-9+*]", "", text.upper())
    if re.fullmatch(r"BE\d{9}", vat):
        vat = "BE0" + vat[2:]
    return vat


def find_vat(text: str) -> list[Found]:
    found: list[Found] = []
    for pattern in _VAT.values():
        for m in pattern.finditer(text):
            found.append(Found(normalise_vat(m[0]), m[0], m.start(), m.end()))
    if _BE_LABEL.search(fold(text)):
        for m in _BE_BARE.finditer(text):
            number = "BE" + re.sub(r"\D", "", m[0])
            if not any(m.start() < f.end and f.start < m.end() for f in found) and vat_check(number):
                found.append(Found(number, m[0], m.start(), m.end()))
    return sorted(found, key=lambda f: f.start)


def vat_country(vat: str) -> str | None:
    if vat.startswith("CHE"):
        return "CH"
    return {"EL": "GR", "XI": "GB"}.get(vat[:2], vat[:2]) if vat_format(vat) else None


def vat_format(vat: str) -> bool:
    prefix = "CHE" if vat.startswith("CHE") else vat[:2]
    return prefix in _VAT_BODY and re.fullmatch(_VAT_BODY[prefix], vat[len(prefix):]) is not None


def vat_check(vat: str) -> bool | None:
    """True or False when the check digits can be tested, otherwise None."""
    if not vat_format(vat):
        return False
    body = vat[2:]
    if vat.startswith("BE"):
        return len(body) == 10 and 97 - int(body[:8]) % 97 == int(body[8:])
    if vat.startswith("FR") and body[:2].isdigit():
        return (12 + 3 * (int(body[2:]) % 97)) % 97 == int(body[:2])
    if vat.startswith("LU"):
        return int(body[:6]) % 89 == int(body[6:])
    if vat.startswith("DE"):
        product = 10
        for digit in body[:8]:
            product = 2 * ((int(digit) + product) % 10 or 10) % 11
        return (11 - product) % 10 == int(body[8])
    if vat.startswith("NL"):
        total = sum(int(d) * w for d, w in zip(body[:8], range(9, 1, -1)))
        if total % 11 == int(body[8]):
            return True
        return int("".join(str(int(c, 36)) for c in vat)) % 97 == 1
    return None
