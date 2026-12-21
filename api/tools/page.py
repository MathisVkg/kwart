"""The comparison page. It holds private values: only Mathis opens it."""

from __future__ import annotations

from datetime import date
from html import escape
from urllib.parse import quote

from kwart.extraction import Field

STYLE = """
body { font: 15px/1.45 system-ui, sans-serif; margin: 2rem; color: CanvasText; background: Canvas; color-scheme: light dark }
h2 { margin: 2rem 0 .5rem; font-size: 1.15rem }
table { border-collapse: collapse; width: 100% }
th, td { border: 1px solid GrayText; padding: .4rem .6rem; text-align: left; vertical-align: top; overflow-wrap: anywhere }
th, td:nth-child(-n+2) { white-space: nowrap }
td:nth-child(n+3):nth-child(-n+6) { min-width: 9rem }
tr.silent td:first-child { border-left: .4rem solid CanvasText }
tr.silent td:last-child { font-weight: 700 }
.none { opacity: .65; font-style: italic }
"""


def _cents(value: int) -> str:
    sign, value = "-" if value < 0 else "", abs(value)
    return f"{sign}{value // 100:,}".replace(",", ".") + f",{value % 100:02}"


def show(value) -> str:
    """A value the way it is written in an answer sheet."""
    if isinstance(value, bool):
        return "yes" if value else "no"
    if isinstance(value, date):
        return f"{value:%d/%m/%Y}"
    if isinstance(value, int):
        return _cents(value)
    if isinstance(value, list):
        return "\n".join(f"{_cents(x.net)} | {_cents(x.rate).removesuffix(',00')} | {_cents(x.vat)}" for x in value)
    return value or ""


def _cell(text: str, empty: str = "empty") -> str:
    return "<td>" + ("<br>".join(escape(text).split("\n")) if text else f'<span class="none">{empty}</span>') + "</td>"


def _both(per_method: dict[str, str]) -> str:
    """One text when A and B agree, otherwise one line each."""
    if len(set(per_method.values())) == 1:
        return next(iter(per_method.values()))
    return "\n".join(f"{method}: {text or 'nothing'}" for method, text in per_method.items())


def _row(doc: str, name: str, wanted, found: dict[str, Field], verdicts: dict[str, str], xml: bool) -> str:
    words = _both({m: " … ".join(f.raw.split("\n")) if f.raw else "" for m, f in found.items()})
    status = _both({m: ("SILENT ERROR, marked ok" if verdicts[m] in ("SILENT", "silent (minor)")
                        else "right" if verdicts[m] == "right" else f.status)
                    + (" (minor field)" if verdicts[m] == "silent (minor)" else "")
                    + (f": {'; '.join(f.reasons)}" if f.reasons else "") for m, f in found.items()})
    silent = any(v.lower().startswith("silent") for v in verdicts.values())
    cells = [_cell(doc), _cell(name), _cell(show(wanted))]
    cells += [_cell(show(found[m].value), "nothing") if m in found else _cell("", "not run") for m in ("A", "B", "C")]
    cells += [_cell(words, "read from the XML field" if xml else "no words kept"), _cell(status)]
    return f'<tr{" class=silent" if silent else ""}>{"".join(cells)}</tr>'


def _rank(verdicts: dict[str, str]) -> int:
    values = verdicts.values()
    return 0 if "SILENT" in values else 1 if "silent (minor)" in values else 2


def build(results: list[dict], unread: list[str]) -> tuple[str, int]:
    """results: name, file, kind, rows of (field, wanted, {method: Field}, {method: verdict})."""
    parts, count = [], 0
    for result in sorted(results, key=lambda r: (min((_rank(v) for *_, v in r["rows"]), default=3), r["name"])):
        rows = sorted(result["rows"], key=lambda r: _rank(r[3]))
        if not rows:
            continue
        count += len(rows)
        body = "".join(_row(result["name"], *row, result["kind"] == "xml") for row in rows)
        parts.append(
            f'<h2>{escape(result["name"])} <a href="docs/{quote(result["file"])}" target="_blank">open the document</a></h2>'
            "<table><thead><tr><th>Document<th>Field<th>In the answer sheet<th>Read by A<th>Read by B<th>Read by C"
            f"<th>Words it was read from<th>Status</tr></thead><tbody>{body}</tbody></table>")
    if unread:
        parts.append("<h2>Not compared</h2><ul>" + "".join(f"<li>{escape(x)}</li>" for x in unread) + "</ul>")
    page = (
        '<!DOCTYPE html><html lang="en"><head><meta charset="utf-8">'
        "<meta http-equiv=\"Content-Security-Policy\" content=\"default-src 'none'; style-src 'unsafe-inline'\">"
        f"<title>Kwart: differences</title><style>{STYLE}</style></head><body><h1>{count} differences</h1>"
        "<p>Private: keep this page on this PC. Compare each line with the real document. Correct the answer sheet only "
        "if the document agrees with the tool. Silent errors come first, with a thick left border.</p>"
        + "".join(parts) + "</body></html>")
    return page, count
