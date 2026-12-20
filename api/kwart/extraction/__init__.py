"""Reads one invoice, credit note or receipt.

    document = read(data)
    result = extract(document, context)                     # A: rules only
    result, run = extract_with_model(document, context, m)  # B: rules and model
"""

from __future__ import annotations

from .llm import ModelRun, ModelSettings, ask, combine
from .readers import read
from .rules import extract_rules
from .types import Context, Document, Extraction, Field, OwnCompany, ReadError, VatLine
from .ubl import extract_ubl
from .validate import validate

__all__ = [
    "Context", "Document", "Extraction", "Field", "ModelRun", "ModelSettings", "OwnCompany",
    "ReadError", "VatLine", "extract", "extract_with_model", "read",
]


def extract(doc: Document, ctx: Context) -> Extraction:
    raw = extract_ubl(doc.xml, ctx) if doc.kind == "xml" else extract_rules(doc, ctx)
    return validate(raw, doc, ctx)


def extract_with_model(doc: Document, ctx: Context, model: ModelSettings) -> tuple[Extraction, ModelRun | None]:
    """XML never needs the model, so its run is None."""
    if doc.kind == "xml":
        return extract(doc, ctx), None
    answer, run = ask(doc, ctx, model)
    return validate(combine(doc, ctx, answer), doc, ctx), run
