"""Reads one invoice, credit note or receipt.

    document = read(data)
    result = extract(document, context)                     # A: rules only
    result, run = extract_with_model(document, context, m)  # B: rules and model
"""

from __future__ import annotations

import copy

from .llm import ModelRun, ModelSettings, ask, combine
from .readers import read
from .rules import extract_rules
from .types import Context, Document, Extraction, Field, OwnCompany, ReadError, VatLine
from .ubl import extract_ubl
from .validate import validate

__all__ = [
    "Context", "Document", "Extraction", "Field", "ModelRun", "ModelSettings", "OwnCompany",
    "ReadError", "VatLine", "ask", "extract", "extract_rules_first", "extract_with_answer", "extract_with_model", "needs_model",
    "read", "rules_first",
]


def extract(doc: Document, ctx: Context, side: str | None = None) -> Extraction:
    """With a side, "in" or "out", the other company is read as if that were the direction."""
    raw = extract_ubl(doc.xml, ctx, side) if doc.kind == "xml" else extract_rules(doc, ctx, side)
    return validate(raw, doc, ctx)


def extract_with_model(doc: Document, ctx: Context, model: ModelSettings) -> tuple[Extraction, ModelRun | None]:
    """XML never needs the model, so its run is None."""
    if doc.kind == "xml":
        return extract(doc, ctx), None
    answer, run = ask(doc, ctx, model)
    return extract_with_answer(doc, ctx, answer), run


REQUIRED = ("party_name", "doc_type", "invoice_date", "vat_lines", "total", "currency")


def needs_model(result: Extraction) -> bool:
    """C asks the model only when a required field is missing or flagged."""
    return any(result[name].status != "ok" for name in REQUIRED)


def rules_first(rules: Extraction, with_model: Extraction, doc: Document, ctx: Context) -> Extraction:
    """C: the model's result fills what the rules could not confirm. A field marked ok is never replaced."""
    merged = Extraction(fields={
        name: copy.deepcopy(rules[name] if rules[name].status == "ok" else with_model[name]) for name in rules.fields
    })
    merged.notes = list(with_model.notes)
    return validate(merged, doc, ctx)


def extract_rules_first(doc: Document, ctx: Context, model: ModelSettings) -> tuple[Extraction, ModelRun | None]:
    """C: rules first, the model only if needed. The run is None when the model was not asked."""
    result = extract(doc, ctx)
    if doc.kind == "xml" or not needs_model(result):
        return result, None
    answer, run = ask(doc, ctx, model)
    return rules_first(result, extract_with_answer(doc, ctx, answer), doc, ctx), run


def extract_with_answer(doc: Document, ctx: Context, answer: dict | None) -> Extraction:
    """The second half of B: the rules check an answer the model already gave."""
    return validate(combine(doc, ctx, answer), doc, ctx)
