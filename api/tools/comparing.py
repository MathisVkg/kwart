"""Decides whether a value that was read equals the answer sheet, and counts the results."""

from __future__ import annotations

import html
import re

from kwart.extraction import Extraction, Field
from kwart.extraction.parse import fold, normalise_vat
from kwart.extraction.types import FIELDS
from kwart.extraction.validate import CONFIRM

# A wrong value here makes totals or VAT wrong.
CRITICAL = {"vat_number", "invoice_date", "due_date", "vat_lines", "total", "currency", "reverse_charge"}

# Legal forms, as they look without dots and accents. Those in _ALWAYS are also removed at the
# start of a name; the others could be part of a real name there ("AB Services").
_ALWAYS = {"srl", "sprl", "bvba", "nv", "sa", "bv", "asbl", "vzw", "sarl", "sas", "gmbh", "scrl", "cvba"}
_AT_END = _ALWAYS | {
    "eurl", "ag", "ug", "kg", "ohg", "ltd", "limited", "llc", "llp", "inc", "corp", "plc", "sc", "cv", "commv", "snc",
    "vof", "oy", "ab", "aps", "as", "sl", "spa", "spzoo", "pty", "pte", "lda",
}


def _words(name: str, gap: str) -> list[str]:
    text = fold(html.unescape(html.unescape(name))).replace("ß", "ss")
    text = re.sub(r"(?<!\w)\w(?:\.\w)+\.?(?!\w)", lambda m: m[0].replace(".", ""), text)   # s.r.l. -> srl
    text = re.sub(r"\bcomm\.? ?v\b", "commv", text)
    text = re.sub(r"\bsp\.? z ?oo\b", "spzoo", text)
    words = re.sub(r"[\W_]+", lambda m: " " if re.search(r"\s", m[0]) else gap, text).split()
    while len(words) > 1 and words[-1] in _AT_END:
        removed = words.pop()
        if removed == "kg" and len(words) > 1 and words[-1] == "co":   # GmbH & Co. KG
            words.pop()
    if len(words) > 1 and words[0] in _ALWAYS:
        words.pop(0)
    return words


def same_name(a: str, b: str) -> bool:
    """Ignores case, accents, punctuation, repeated spaces, &amp; and the legal form.

    Punctuation inside a word may stand for a space or for nothing: "L'Or" equals "L Or" and "LOr".
    """
    readings = [{tuple(_words(x, gap)) for gap in (" ", "")} for x in (a, b)]
    return bool(readings[0] & readings[1] - {()})


def same_number(a: str, b: str) -> bool:
    """Invoice numbers: ignores spaces, dots, dashes, slashes and case. Every digit and letter counts."""
    plain = [re.sub(r"[\s./\\\-\u2010-\u2015\u2212]", "", x).upper() for x in (a, b)]
    return plain[0] == plain[1] != ""


def same(name: str, value, wanted) -> bool:
    if name == "vat_lines":   # the order on the page doesn't matter, the figures do
        def key(lines):
            return sorted((x.rate, x.net, x.vat) for x in lines or [])
        return key(value) == key(wanted)
    if value is None or wanted is None:
        return value is wanted
    if name == "party_name":
        return same_name(value, wanted)
    if name == "invoice_number":
        return same_number(value, wanted)
    if name == "vat_number":
        return normalise_vat(value) == normalise_vat(wanted)
    return value == wanted


def verdict(name: str, found: Field, wanted) -> str:
    """right, SILENT, silent (minor) or missed."""
    if same(name, found.value, wanted):
        return "right"
    if found.status != "ok":
        return "missed"
    return "SILENT" if name in CRITICAL else "silent (minor)"


class Score:
    def __init__(self) -> None:
        self.right = self.fields = self.docs = 0
        self.silent = self.silent_minor = self.flags = self.confirm = 0

    def add(self, out: Extraction, wanted: dict) -> dict[str, list[str]]:
        self.docs += 1
        detail: dict[str, list[str]] = {"SILENT": [], "silent (minor)": [], "missed": [], "flagged though right": []}
        for name in FIELDS:
            result = verdict(name, out[name], wanted[name])
            reasons = set(out[name].reasons)
            self.fields += 1
            self.right += result == "right"
            self.silent += result == "SILENT"
            self.silent_minor += result == "silent (minor)"
            if result != "right":
                detail[result].append(name)
            elif reasons and reasons <= CONFIRM:
                self.confirm += 1
            elif reasons:
                self.flags += 1
                detail["flagged though right"].append(name)
        return detail
