"""Command-line tool for task 00: extract, prepare and score.

`score` and `prepare` print document numbers, field names and counts only.
Never add a value, a name, document text or an exception message to them.
"""

from __future__ import annotations

import argparse
import os
import re
import sys
import time
from datetime import date
from pathlib import Path
from statistics import median

from kwart.extraction import (
    Context, Extraction, ModelSettings, OwnCompany, ReadError, VatLine, extract, extract_with_model, read,
)
from kwart.extraction.parse import find_dates, normalise_vat, to_cents, to_rate
from kwart.extraction.rules import plain_name
from kwart.extraction.types import FIELDS
from kwart.extraction.validate import CONFIRM

PRIVATE = Path("local/private")
SUFFIXES = {".pdf", ".xml", ".jpg", ".jpeg", ".png"}
# A wrong value here makes totals or VAT wrong.
CRITICAL = {"vat_number", "invoice_date", "due_date", "vat_lines", "total", "currency", "reverse_charge"}

SHEET = """\
# Answer sheet for {name}
# Open the document and fill in what it says. Leave a field empty if it isn't in the document.
# When everything is filled in, change "done: no" to "done: yes". Other sheets are skipped.
done: no

# The supplier, or the client if your own company sent the document
party_name:
vat_number:
# Two letters: BE, FR, DE, US...
country:
# invoice, credit_note or receipt
doc_type:
invoice_number:
# 31/12/2026
invoice_date:
# If only a term such as "30 days" is printed, write the date it works out to
due_date:
# One line per VAT rate: net | rate | VAT. For example: vat_line: 1.000,00 | 21 | 210,00
# Use amounts without a minus sign, also on a credit note. Leave empty if no VAT is shown.
vat_line:
vat_line:
vat_line:
# Including VAT
total:
# EUR, USD...
currency:
# yes or no
reverse_charge:
"""


class SheetError(Exception):
    """Messages name a line number or a field, never what was written there."""


# --- Answer sheets ---------------------------------------------------------

def load_sheet(path: Path) -> dict | None:
    """The answers, or None when the sheet isn't marked as done."""
    answers: dict = {name: None for name in FIELDS}
    answers["vat_lines"] = []
    done = False
    for number, row in enumerate(path.read_text("utf-8-sig", "replace").splitlines(), 1):
        row = row.strip()
        if not row or row.startswith("#"):
            continue
        key, colon, value = row.partition(":")
        key, value = key.strip().lower(), value.strip()
        if not colon or key not in (*FIELDS, "vat_line", "done"):
            raise SheetError(f"line {number} is not a known field")
        if key == "done":
            done = value.lower() == "yes"
        elif value:
            try:
                parsed = _answer(key, value)
            except ValueError:
                raise SheetError(f"line {number} ({key}) can't be understood") from None
            if key == "vat_line":
                answers["vat_lines"].append(parsed)
            else:
                answers[key] = parsed
    if not done:
        return None
    answers["reverse_charge"] = bool(answers["reverse_charge"])
    for needed in ("doc_type", "total"):
        if answers[needed] is None:
            raise SheetError(f"{needed} is empty")
    return answers


def _answer(key: str, value: str):
    if key in ("invoice_date", "due_date"):
        dates = find_dates(value, month_first=False)
        if len(dates) != 1:
            raise ValueError
        return dates[0].value
    if key == "total":
        return _amount(value)
    if key == "vat_line":
        net, rate, vat = value.split("|")
        basis_points = to_rate(rate)
        if basis_points is None:
            raise ValueError
        return VatLine(_amount(net), basis_points, _amount(vat))
    if key == "reverse_charge":
        if value.lower() not in ("yes", "no"):
            raise ValueError
        return value.lower() == "yes"
    if key == "doc_type":
        kind = value.lower().replace(" ", "_")
        if kind not in ("invoice", "credit_note", "receipt"):
            raise ValueError
        return kind
    if key in ("country", "currency"):
        if not re.fullmatch(r"[A-Za-z]{2,3}", value):
            raise ValueError
        return value.upper()
    return value


def _amount(text: str) -> int:
    cents = to_cents(text)
    if cents is None or re.search(r"[A-DF-TV-Za-df-tv-z]", text.upper().replace("EUR", "")):
        raise ValueError
    return abs(cents)


# --- Comparing -------------------------------------------------------------

def _same(name: str, value, wanted, wanted_total) -> bool:
    if name == "vat_lines":
        def plain(lines):   # no VAT line, or one line at 0% for the whole amount, mean the same
            lines = sorted(((x.rate, x.net, x.vat) for x in lines or []))
            return [] if lines == [(0, wanted_total, 0)] else lines
        return plain(value) == plain(wanted)
    if value is None or wanted is None:
        return value is wanted
    if name == "party_name":
        return plain_name(value) == plain_name(wanted) or value.lower() == wanted.lower()
    if name == "vat_number":
        return normalise_vat(value) == normalise_vat(wanted)
    if name == "invoice_number":
        return re.sub(r"\s", "", value).upper() == re.sub(r"\s", "", wanted).upper()
    return value == wanted


class Score:
    def __init__(self) -> None:
        self.right = self.fields = self.docs = 0
        self.silent = self.silent_minor = self.flags = self.confirm = 0

    def add(self, out: Extraction, wanted: dict) -> dict[str, list[str]]:
        self.docs += 1
        detail: dict[str, list[str]] = {"SILENT": [], "silent (minor)": [], "missed": [], "flagged though right": []}
        for name in FIELDS:
            found = out[name]
            right = _same(name, found.value, wanted[name], wanted["total"])
            self.fields += 1
            self.right += right
            if not right and found.status == "ok":
                critical = name in CRITICAL
                self.silent += critical
                self.silent_minor += not critical
                detail["SILENT" if critical else "silent (minor)"].append(name)
            elif not right:
                detail["missed"].append(name)
            elif found.reasons and set(found.reasons) <= CONFIRM:
                self.confirm += 1
            elif found.reasons:
                self.flags += 1
                detail["flagged though right"].append(name)
        return detail


# --- Commands --------------------------------------------------------------

def documents(folder: Path) -> list[Path]:
    return sorted(p for p in folder.iterdir() if p.suffix.lower() in SUFFIXES) if folder.is_dir() else []


def label(path: Path, position: int) -> str:
    """A file that wasn't renamed could show a name, so only its position is printed."""
    return path.stem if re.fullmatch(r"(?:doc|sample)-\d+", path.stem) else f"file {position} (not renamed)"


def command_prepare(args) -> int:
    files = documents(args.docs)
    if not files:
        print("No documents found.")
        return 1
    args.expected.mkdir(parents=True, exist_ok=True)
    made = kept = 0
    for position, path in enumerate(files, 1):
        sheet = args.expected / f"{path.stem}.txt"
        if sheet.exists():
            kept += 1
            continue
        sheet.write_text(SHEET.format(name=label(path, position)), "utf-8", newline="\r\n")
        made += 1
    print(f"{made} answer sheets created, {kept} already there and left unchanged.")
    stems = [p.stem for p in files]
    if len(set(stems)) < len(stems):
        print("Warning: some documents share a number, so they share an answer sheet. Give each its own number.")
    return 0


def command_extract(args, ctx: Context, model: ModelSettings | None) -> int:
    started = time.monotonic()
    doc = read(args.file.read_bytes())
    results = [("A, rules only", extract(doc, ctx), None)]
    if model and doc.kind != "xml":
        results.append(("B, rules and model", *extract_with_model(doc, ctx, model)))
    print(f"Read as: {doc.kind}")
    for title, out, run in results:
        print(f"\n{title}")
        for name in FIELDS:
            found = out[name]
            print(f"  {name:15} {found.status:8} {_show(name, found.value)}"
                  + (f"   [{'; '.join(found.reasons)}]" if found.reasons else ""))
        for note in out.notes:
            print(f"  note: {note}")
        if run:
            print(f"  model: {run.seconds:.1f} s, {run.tokens_in} tokens in, {run.tokens_out} out"
                  + (f", {run.error}" if run.error else ""))
    print(f"\n{time.monotonic() - started:.1f} s in all")
    return 0


def _cents(value: int) -> str:
    sign, value = "-" if value < 0 else "", abs(value)
    return f"{sign}{value // 100}.{value % 100:02}"


def _show(name: str, value) -> str:
    if value is None:
        return ""
    if name == "total":
        return _cents(value)
    if name == "vat_lines":
        return "; ".join(f"{_cents(x.net)} at {_cents(x.rate)}% = {_cents(x.vat)}" for x in value)
    return str(value)


def command_score(args, ctx: Context, model: ModelSettings | None) -> int:
    files = documents(args.docs)
    methods = ["A", "B"] if model else ["A"]
    scores: dict[tuple[str, str], Score] = {}
    reading: dict[str, list[float]] = {}
    first, later, problems = [], [], 0
    skipped = 0

    for position, path in enumerate(files, 1):
        name = label(path, position)
        try:
            sheet = args.expected / f"{path.stem}.txt"
            wanted = load_sheet(sheet) if sheet.exists() else None
            if wanted is None:
                skipped += 1
                continue
            started = time.monotonic()
            doc = read(path.read_bytes())
            result_a = extract(doc, ctx)
            seconds = time.monotonic() - started
            reading.setdefault(doc.kind, []).append(seconds)
            for method in methods:
                out, run = (result_a, None) if method == "A" else extract_with_model(doc, ctx, model)
                score = scores.setdefault((doc.kind, method), Score())
                detail = score.add(out, wanted)
                right = len(FIELDS) - sum(len(v) for k, v in detail.items() if k != "flagged though right")
                parts = [f"{name} {method} {doc.kind:4} {right}/{len(FIELDS)} fields"]
                parts += [f"{k}: {', '.join(v)}" for k, v in detail.items() if v]
                if run:
                    parts.append(f"{run.seconds:.0f} s")
                    if run.error:
                        parts.append(run.error)
                        problems += 1
                    else:
                        (first if run.load_seconds > 1 else later).append((doc.kind, seconds + run.seconds))
                print(" | ".join(parts), flush=True)
        except SheetError as error:
            problems += 1
            print(f"{name} | answer sheet: {error}")
        except ReadError as error:
            problems += 1
            print(f"{name} | not read: {error}")
        except Exception as error:   # the message could hold document text, so only its type is shown
            problems += 1
            print(f"{name} | failed: {type(error).__name__}")

    print(f"\n{'':10} {'docs':>4} {'fields right':>13} {'SILENT':>7} {'minor':>6} {'extra flags/doc':>16} {'to confirm':>11}")
    for kind in ("xml", "pdf", "scan"):
        for method in methods:
            s = scores.get((kind, method))
            if s:
                tenths = (s.right * 1000 + s.fields // 2) // s.fields
                print(f"{kind:5} {method:4} {s.docs:>4} {tenths // 10:>10}.{tenths % 10}% {s.silent:>7} {s.silent_minor:>6} "
                      f"{s.flags / s.docs:>16.1f} {s.confirm:>11}")
    print("\nSILENT: wrong amount, VAT, date, currency or reverse charge, marked ok. Minor: wrong name, number, type or country.")
    for kind, times in reading.items():
        print(f"Reading and rules on this machine, {kind}: median {median(times):.1f} s, longest {max(times):.1f} s")
    for title, runs in (("first call, loading the model", first), ("following calls", later)):
        for kind in ("pdf", "scan"):
            times = [t for k, t in runs if k == kind]
            if times:
                print(f"Reading and model, {kind}, {title}: median {median(times):.1f} s, longest {max(times):.1f} s")
    if skipped:
        print(f"{skipped} documents skipped: their answer sheet is missing or not marked as done.")
    if problems:
        print(f"{problems} problems, listed above.")
    if not files:
        print("No documents found.")
    return 0 if scores else 1


def main() -> int:
    parser = argparse.ArgumentParser(prog="extraction_test", description="Kwart extraction test")
    commands = parser.add_subparsers(dest="command", required=True)
    one = commands.add_parser("extract", help="show the result for one document")
    one.add_argument("file", type=Path)
    sheets = commands.add_parser("prepare", help="create an empty answer sheet per document")
    score = commands.add_parser("score", help="compare A and B with the answer sheets, scores only")
    for command in (sheets, score):
        command.add_argument("--docs", type=Path, default=PRIVATE / "docs")
        command.add_argument("--expected", type=Path, default=PRIVATE / "expected")
    for command in (one, score):
        command.add_argument("--rules-only", action="store_true", help="skip the model")
        command.add_argument("--own-vat", default=os.environ.get("KWART_OWN_VAT", ""))
        command.add_argument("--own-name", default=os.environ.get("KWART_OWN_NAME", ""))
    args = parser.parse_args()

    if args.command == "prepare":
        return command_prepare(args)
    url, model = os.environ.get("KWART_OLLAMA_URL", ""), None
    if not args.rules_only:
        if not url:
            print("KWART_OLLAMA_URL is not set. Fill in .env, or use --rules-only.")
            return 2
        model = ModelSettings(url, os.environ.get("KWART_MODEL") or "qwen3:4b-instruct-2507-q4_K_M")
    ctx = Context(date.today(), OwnCompany(args.own_vat, args.own_name))
    if args.command == "score":
        if not args.own_vat:
            print("KWART_OWN_VAT is not set: every VAT number will be flagged, because it could be your own.\n")
        return command_score(args, ctx, model)
    try:
        return command_extract(args, ctx, model)
    except (ReadError, OSError) as error:
        print(f"Not read: {error if isinstance(error, ReadError) else type(error).__name__}")
        return 1


if __name__ == "__main__":
    sys.exit(main())
