"""Reads one document in a process of its own, so a hostile file can only harm that process.

    python -m kwart.job check <file>                 is this a file Kwart accepts?
    python -m kwart.job read <file>  < settings      page images, then the values
    python -m kwart.job draw <file>  < settings      one page again, sharp enough to zoom in

It answers with lines of JSON. The parent (jobs.py) stops it when it takes too long. Uses the rules only, never a model.
"""

import json
import resource
import sys
from datetime import date
from pathlib import Path

MEMORY = 2 << 30
MAX_PIXELS = 80_000_000
# The largest image of a page, in pixels: to look at, and to zoom in.
PAGE, LARGE = (1200, 2400), (2800, 5600)

# What ReadError says, and the key of the text the user sees.
_READ_ERRORS = {
    "not a PDF": "type", "file is larger": "size", "more than": "pages", "no text found in the image": "no_text",
    "the PDF has no text": "no_text", "the PDF is damaged": "damaged", "the image is damaged": "damaged",
    "Tesseract": "slow", "the XML contains": "entities", "the XML is damaged": "damaged", "the XML is not": "not_invoice",
}
_REASONS = {
    "calculated": "calculated",
    "several VAT numbers in the document": "several", "several possible numbers": "several", "several possible dates": "several",
    "several possible totals": "several", "several combinations fit": "several",
    "several currencies in the document": "several_currencies",
    "day and month could be swapped": "swapped",
    "no label next to this date": "no_label", "no label next to this amount": "no_label",
    "net + VAT is not the total": "sum", "no total to compare with": "alone", "no VAT lines to compare with": "alone",
    "nothing to compare this amount with": "alone", "VAT is mentioned, but the amounts do not add up": "vat_mentioned",
    "a VAT line is incomplete": "incomplete", "not a Belgian VAT rate": "rate",
    "invalid format": "vat_format", "check digits are wrong": "vat_digits",
    "read by OCR, without check digits to test": "hard_to_read", "hard to read": "hard_to_read",
    "in the future": "future", "over 2 years old": "old", "before the invoice date": "before",
    "not EUR": "currency",
}


class Refused(Exception):
    """The key of the reason, never text from the document."""


def read_error(error: Exception) -> str:
    return next((key for start, key in _READ_ERRORS.items() if str(error).startswith(start)), "damaged")


def reason(text: str) -> str:
    return "line" if "net x rate" in text else _REASONS.get(text, "unsure")


def limit_resources() -> None:
    """Tesseract inherits these. No core dump: it would hold the document."""
    resource.setrlimit(resource.RLIMIT_AS, (MEMORY, MEMORY))
    resource.setrlimit(resource.RLIMIT_FSIZE, (64 << 20, 64 << 20))
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))


def say(**message) -> None:
    print(json.dumps(message), flush=True)


# --- Before a file is accepted ---------------------------------------------

def check(data: bytes) -> str:
    """The kind of file, from its content only."""
    import io

    from .extraction.readers import MAX_PAGES, file_type

    kind = file_type(data)
    if kind == "xml":
        from .extraction.ubl import _parse
        _parse(data)
    elif kind == "pdf":
        import pypdfium2
        try:
            pages = len(pypdfium2.PdfDocument(data))
        except pypdfium2.PdfiumError:
            raise Refused("damaged") from None
        if pages > MAX_PAGES:
            raise Refused("pages")
    else:
        from PIL import Image
        Image.MAX_IMAGE_PIXELS = None   # only the header is read here, and the size is checked below
        try:
            width, height = Image.open(io.BytesIO(data), formats=("JPEG", "PNG")).size
        except Exception:
            raise Refused("damaged") from None
        if width * height > MAX_PIXELS:
            raise Refused("pixels")
        kind = "photo"
    return kind


# --- Pages as images --------------------------------------------------------

def _open_pdf(data: bytes):
    import pypdfium2

    pdf = pypdfium2.PdfDocument(data)
    pdf.init_forms()
    return pdf


def _draw_page(page, limits: tuple[int, int], target: str, most: float) -> None:
    width, height = page.get_size()
    scale = min(limits[0] / width, limits[1] / height, most)
    page.render(scale=scale).to_pil().convert("RGB").save(target, "JPEG", quality=82)


def _draw_pdf(data: bytes, target: Path) -> int:
    pdf = _open_pdf(data)
    for number, page in enumerate(pdf, 1):
        _draw_page(page, PAGE, f"{target}.{number}", 4)
    return len(pdf)


def _draw_photo(data: bytes, target: Path, size: tuple[int, int] = (1600, 2400), end: str = ".1") -> int:
    from .extraction.ocr import open_image

    image = open_image(data)
    image.thumbnail(size)
    image.convert("RGB").save(f"{target}{end}", "JPEG", quality=82)
    return 1


def draw_large(path: Path, settings: dict) -> None:
    """Under another name until it is complete, so half an image is never shown."""
    number, data = int(settings["page"]), path.read_bytes()
    part = Path(f"{path}.{number}x.part")
    if settings["source"] == "pdf":
        _draw_page(_open_pdf(data)[number - 1], LARGE, str(part), 9)
    else:
        _draw_photo(data, path, (3200, 4800), f".{number}x.part")
    part.rename(f"{path}.{number}x")
    say(kind="drawn")


def _printed(text, words: str) -> list[tuple[int, int]]:
    """Where these words are printed on a page, but not inside a longer word or number: 6,10 isn't in 496,10."""
    hits, search = [], text.search(words)
    while hit := search.get_next():
        start, count = hit
        around = (text.get_text_range(start - 1, 1) if start else "") + text.get_text_range(start + count, 1)
        if not any(c.isalnum() for c in around):
            hits.append(hit)
    return hits


def _places(data: bytes, raws: dict[str, str]) -> dict[str, list[int]]:
    """Where the words of each field stand: page, then left, top, width and height in thousandths of the page."""
    import pypdfium2

    found: dict[str, list[int]] = {}
    for number, page in enumerate(pypdfium2.PdfDocument(data), 1):
        if page.get_rotation():
            continue
        left, bottom, right, top = page.get_bbox()
        text = page.get_textpage()
        for name, raw in raws.items():
            words = raw.split("\n")[0]
            # The total stands last, after the lines that can show the same amount. Everything else stands first.
            hits = _printed(text, words) if words and (name == "total" or name not in found) else []
            if not hits or not text.count_rects(*(hit := hits[-1 if name == "total" else 0])):
                continue
            x0, y0, x1, y1 = text.get_rect(0)
            place = [round(1000 * v) for v in (
                (x0 - left) / (right - left), (top - y1) / (top - bottom), (x1 - x0) / (right - left), (y1 - y0) / (top - bottom))]
            if all(0 <= v <= 1000 for v in place):
                found[name] = [number, *place]
    return found


# --- Values -----------------------------------------------------------------

def _xml_details(data: bytes, ctx) -> tuple[str, dict]:
    """Who sent it, and a summary to look at, since an XML file has no pages."""
    from .extraction.rules import is_own_name, is_own_vat
    from .extraction.ubl import _parse, _scaled, _text, _vat

    root = _parse(data)
    parties = [root.find(f"Accounting{side}Party/Party") for side in ("Supplier", "Customer")]
    names = [_text(p, "PartyName/Name", "PartyLegalEntity/RegistrationName") for p in parties]
    vat = _vat(parties[0])
    own = is_own_vat(vat, ctx) if vat else is_own_name(names[0] or "", ctx)
    items = [
        {"name": (_text(line, "Item/Name", "Item/Description") or "")[:120], "net": _scaled(_text(line, "LineExtensionAmount"))}
        for line in [*root.findall("InvoiceLine"), *root.findall("CreditNoteLine")][:50]
    ]
    return ("in" if own else "out"), {"supplier": (names[0] or "")[:200], "customer": (names[1] or "")[:200], "items": items}


def _is_insurance(doc, fields: dict) -> bool:
    """A premium that shows no VAT, so probably exempt."""
    from .extraction.rules import is_premium, mentions_premium
    from .extraction.ubl import _parse

    if any(vat for _, _, vat in fields["vat_lines"]["value"] or []):
        return False
    return mentions_premium(" ".join(_parse(doc.xml).itertext())) if doc.kind == "xml" else is_premium(doc)


def _is_paid(doc, doc_type: str | None) -> bool:
    """The document says it was paid by card or in cash. A direct debit still has to go through, so never for that."""
    from .extraction.rules import paid_on_the_spot
    from .extraction.ubl import paid_at_once

    return paid_at_once(doc.xml) if doc.kind == "xml" else paid_on_the_spot(doc, doc_type == "receipt")


def _printed_direction(doc, ctx, out) -> tuple[str, list[str]]:
    """The one who sends an invoice stands first on it. Money in is only a guess, so it is asked."""
    from .extraction.parse import find_vat, fold
    from .extraction.rules import is_own_name, is_own_vat, plain_name
    import re

    customer = re.compile(r"\b(?:bill(?:ed)? to|client|customer|klant|kunde|facture a|factuur aan|destinataire|rechnung an|sold to)\b")
    party, party_vat = plain_name(out["party_name"].value or ""), out["vat_number"].value
    own_at = party_at = None
    labelled = False
    for number, line in enumerate(doc.lines):
        for cell in line.cells:
            if own_at is None and (is_own_name(cell.text, ctx) or any(is_own_vat(f.value, ctx) for f in find_vat(cell.text))):
                own_at = number
                labelled = any(customer.search(fold(x.text)) for x in doc.lines[max(0, number - 2):number + 1])
            if party_at is None and ((party and party in plain_name(cell.text)) or any(f.value == party_vat for f in find_vat(cell.text))):
                party_at = number
    if own_at is not None and not labelled and party_at is not None and own_at < party_at:
        return "in", ["own_first"]
    return "out", []


def _plain(value):
    from .extraction import VatLine

    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, list):
        return [[x.net, x.rate, x.vat] if isinstance(x, VatLine) else x for x in value]
    return value[:200] if isinstance(value, str) else value


def values(data: bytes, ctx) -> dict:
    from .extraction import extract, read

    doc = read(data)
    out = extract(doc, ctx)
    fields = {
        name: {"value": _plain(f.value), "raw": f.raw[:200], "reasons": sorted({reason(r) for r in f.reasons})}
        for name, f in out.fields.items()
    }
    summary = None
    if doc.kind == "xml":
        side, summary = _xml_details(data, ctx)
        fields["direction"] = {"value": side, "raw": "", "reasons": []}
    else:
        side, reasons = _printed_direction(doc, ctx, out)
        fields["direction"] = {"value": side, "raw": "", "reasons": reasons}

    # No VAT anywhere: the whole amount is one line without VAT, if the user agrees.
    total, lines = fields["total"], fields["vat_lines"]
    if lines["value"] is None and not lines["reasons"] and total["value"] is not None and "vat_mentioned" not in total["reasons"]:
        fields["vat_lines"] = {"value": [[total["value"], 0, 0]], "raw": "", "reasons": ["calculated", "no_vat"]}
    for field in fields.values():
        field["status"] = ("missing" if field["value"] is None else "calculated" if "calculated" in field["reasons"]
                           else "flagged" if field["reasons"] else "ok")
    places = _places(data, {n: f["raw"] for n, f in fields.items()}) if doc.kind == "pdf" else {}
    return {"kind": doc.kind, "fields": fields, "summary": summary, "places": places, "insurance": _is_insurance(doc, fields),
            "paid": _is_paid(doc, fields["doc_type"]["value"])}


def read_document(path: Path, settings: dict) -> None:
    from .extraction import Context, OwnCompany, ReadError, ocr

    data = path.read_bytes()
    if settings["source"] != "xml":
        say(pages=(_draw_pdf if settings["source"] == "pdf" else _draw_photo)(data, path))

    recognise = ocr.read_image

    def announced(image):
        say(state="recognising")
        return recognise(image)

    ocr.read_image = announced
    ctx = Context(date.fromisoformat(settings["today"]), OwnCompany(settings["vat"], settings["name"]))
    try:
        result = values(data, ctx)
    except ReadError as error:
        say(problem=read_error(error))
        return
    found = result["fields"]
    if result["kind"] == "scan" and all(found[n]["value"] is None for n in ("total", "invoice_date", "vat_number")):
        say(problem="no_text")
        return
    say(result=result)


def main() -> None:
    limit_resources()
    from .extraction import ReadError

    command, path = sys.argv[1], Path(sys.argv[2])
    try:
        if command == "check":
            say(kind=check(path.read_bytes()))
        elif command == "draw":
            draw_large(path, json.load(sys.stdin))
        else:
            read_document(path, json.load(sys.stdin))
    except Refused as refused:
        say(problem=str(refused))
    except ReadError as error:
        say(problem=read_error(error))


if __name__ == "__main__":
    main()
