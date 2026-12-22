"""Data passed between readers, extractors and validation."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date
from typing import Any

OK, FLAGGED, MISSING = "ok", "flagged", "missing"

FIELDS = (
    "party_name", "vat_number", "country", "doc_type", "invoice_number",
    "invoice_date", "due_date", "vat_lines", "total", "currency", "reverse_charge",
)


class ReadError(Exception):
    """The document cannot be read. Messages never contain document text."""


@dataclass(frozen=True)
class VatLine:
    net: int   # cents
    rate: int  # basis points
    vat: int   # cents


@dataclass
class Field:
    value: Any = None
    raw: str = ""                       # the exact words the value came from
    reasons: list[str] = field(default_factory=list)

    @property
    def status(self) -> str:
        if self.reasons:
            return FLAGGED
        return MISSING if self.value is None else OK

    def flag(self, reason: str) -> None:
        if reason not in self.reasons:
            self.reasons.append(reason)


@dataclass
class Extraction:
    fields: dict[str, Field] = field(default_factory=lambda: {n: Field() for n in FIELDS})
    notes: list[str] = field(default_factory=list)
    direction: Field = field(default_factory=Field)   # "in" or "out", with reasons when it is only a guess
    hints: set[str] = field(default_factory=set)       # sides that something in the document points to, without being enough

    def __getitem__(self, name: str) -> Field:
        return self.fields[name]

    def __setitem__(self, name: str, value: Field) -> None:
        self.fields[name] = value


@dataclass(frozen=True)
class Word:
    text: str
    x0: float
    x1: float
    top: float
    bottom: float
    conf: float = 100.0


@dataclass(frozen=True)
class Cell:
    """Words that sit close together on one line."""
    text: str
    x0: float
    x1: float


@dataclass(frozen=True)
class Line:
    cells: tuple[Cell, ...]
    top: float = 0
    bottom: float = 0

    @property
    def text(self) -> str:
        return "   ".join(c.text for c in self.cells)


@dataclass
class Document:
    kind: str                           # "xml", "pdf" or "scan"
    lines: list[Line] = field(default_factory=list)
    xml: bytes = b""
    unsure_words: frozenset[str] = frozenset()   # OCR words with low confidence

    @property
    def text(self) -> str:
        return "\n".join(line.text for line in self.lines)

    def contains(self, words: str) -> bool:
        """True if the words stand in the document as whole words."""
        wanted = " ".join(words.split())
        if not wanted:
            return False
        before = r"(?<!\w)" if wanted[0].isalnum() else ""
        after = r"(?!\w)" if wanted[-1].isalnum() else ""
        return re.search(before + re.escape(wanted) + after, " ".join(self.text.split()), re.I) is not None

    def unsure(self, words: str) -> bool:
        return any(w in self.unsure_words for w in words.split())


@dataclass(frozen=True)
class OwnCompany:
    vat: str = ""
    name: str = ""


@dataclass(frozen=True)
class Context:
    today: date
    own: OwnCompany = OwnCompany()
