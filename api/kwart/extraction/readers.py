"""Recognises a file by its content and turns it into a Document."""

from __future__ import annotations

import io
import logging

from .layout import build_lines
from .types import Document, Line, ReadError, Word

MAX_BYTES = 20 * 1024 * 1024
MAX_PAGES = 20
MIN_LETTERS = 30   # a page with less text than this is treated as a scan

# These libraries can log pieces of a document.
for _name in ("pdfminer", "pdfplumber", "PIL"):
    logging.getLogger(_name).setLevel(logging.CRITICAL + 1)


def file_type(data: bytes) -> str:
    if data.startswith(b"%PDF-"):
        return "pdf"
    if data.startswith((b"\xff\xd8\xff", b"\x89PNG\r\n\x1a\n")):
        return "image"
    if data[:200].lstrip(b"\xef\xbb\xbf\xff\xfe \t\r\n\0").startswith(b"<"):
        return "xml"
    raise ReadError("not a PDF, XML, JPG or PNG file")


def read(data: bytes) -> Document:
    if len(data) > MAX_BYTES:
        raise ReadError("file is larger than 20 MB")
    kind = file_type(data)
    if kind == "xml":
        return Document("xml", xml=data)
    if kind == "pdf":
        return _read_pdf(data)
    from . import ocr
    return _scan(*ocr.read_image(ocr.open_image(data)))


def _scan(lines: list[Line], unsure: set[str]) -> Document:
    if not lines:
        raise ReadError("no text found in the image")
    return Document("scan", lines, unsure_words=frozenset(unsure))


def _read_pdf(data: bytes) -> Document:
    import pdfplumber

    lines: list[Line] = []
    unsure: set[str] = set()
    kind = "pdf"
    try:
        with pdfplumber.open(io.BytesIO(data)) as pdf:
            if len(pdf.pages) > MAX_PAGES:
                raise ReadError(f"more than {MAX_PAGES} pages")
            for page in pdf.pages:
                words = [
                    Word(w["text"], w["x0"], w["x1"], w["top"], w["bottom"])
                    for w in page.extract_words(x_tolerance_ratio=0.15)
                ]
                text = "".join(w.text for w in words)
                if sum(c.isalnum() for c in text) >= MIN_LETTERS and "(cid:" not in text:
                    lines += build_lines(words)
                elif page.images or text or page.curves:
                    from . import ocr
                    page_lines, page_unsure = ocr.read_image(page.to_image(resolution=300).original)
                    lines += page_lines
                    unsure |= page_unsure
                    kind = "scan"
    except ReadError:
        raise
    except Exception:
        raise ReadError("the PDF is damaged or protected") from None
    if kind == "scan":
        return _scan(lines, unsure)
    if not lines:
        raise ReadError("the PDF has no text and no image")
    return Document(kind, lines)
