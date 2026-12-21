"""Command-line tool for the extraction test: extract, prepare, score and compare.

Everything except `extract` prints document numbers, field names and counts only.
Never add a value, a name, document text or an exception message to them.
"""

from __future__ import annotations

import argparse
import os
import re
import sys
import time
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from statistics import median

from kwart.extraction import (
    Context, Extraction, ModelRun, ModelSettings, OwnCompany, ReadError, extract, extract_with_answer, needs_model, read,
    rules_first,
)
from kwart.extraction.types import FIELDS

from . import page
from .cache import AnswerCache
from .comparing import Score, verdict
from .sheets import SHEET, SheetError, load_sheet

PRIVATE = Path("local/private")
SUFFIXES = {".pdf", ".xml", ".jpg", ".jpeg", ".png"}


def documents(folder: Path) -> list[Path]:
    return sorted(p for p in folder.iterdir() if p.suffix.lower() in SUFFIXES) if folder.is_dir() else []


def label(path: Path, position: int) -> str:
    """A file that wasn't renamed could show a name, so only its position is printed."""
    return path.stem if re.fullmatch(r"(?:doc|sample)-\d+", path.stem) else f"file {position} (not renamed)"


@dataclass
class Job:
    name: str
    path: Path
    wanted: dict


def ready_documents(args) -> tuple[list[Job], int]:
    """Documents with a finished sheet. Reports unfinished and broken sheets first."""
    jobs, not_done, absent, broken = [], [], [], []
    for position, path in enumerate(documents(args.docs), 1):
        name, sheet = label(path, position), args.expected / f"{path.stem}.txt"
        if not sheet.exists():
            absent.append(name)
            continue
        try:
            wanted = load_sheet(sheet)
        except SheetError as error:
            broken.append((name, error.problems))
        except OSError:
            broken.append((name, ["the sheet can't be opened"]))
        else:
            if wanted is None:
                not_done.append(name)
            else:
                jobs.append(Job(name, path, wanted))
    if not_done:
        print(f'Skipped, still marked "done: no": {", ".join(not_done)}')
    if absent:
        print(f"Skipped, no answer sheet (run prepare): {', '.join(absent)}")
    for name, problems in broken:
        print(f"{name}, answer sheet to correct:")
        for problem in problems:
            print(f"  {problem}")
    if not_done or absent or broken:
        print()
    if not jobs:
        print("Nothing to compare: no document has a finished answer sheet.")
    return jobs, len(broken)


@dataclass
class Outcome:
    kind: str
    results: dict[str, Extraction]
    reading: float
    run: ModelRun | None = None
    cached: bool = False
    c_asked: bool = False   # whether C needed the model

    def seconds(self, method: str) -> float | None:
        """Real time per method, or None when it can't be measured (saved answer)."""
        uses_model = self.run and (method == "B" or (method == "C" and self.c_asked))
        if not uses_model:
            return self.reading
        return None if self.cached or self.run.error else self.reading + self.run.seconds


def evaluate(path: Path, ctx: Context, model: ModelSettings | None, cache: AnswerCache, reuse: bool) -> Outcome:
    started = time.monotonic()
    doc = read(path.read_bytes())
    result = extract(doc, ctx)
    outcome = Outcome(doc.kind, {"A": result}, time.monotonic() - started)
    if model and doc.kind == "xml":   # read directly, so the model is never asked
        outcome.results["B"] = outcome.results["C"] = result
    elif model:
        # C asks exactly what B asks, so both use the same answer and the same call.
        answer, outcome.run, outcome.cached = cache.ask(path, doc, ctx, model, reuse)
        outcome.results["B"] = extract_with_answer(doc, ctx, answer)
        outcome.c_asked = needs_model(result)
        outcome.results["C"] = rules_first(result, outcome.results["B"], doc, ctx) if outcome.c_asked else result
    return outcome


# --- Commands --------------------------------------------------------------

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
    print(f"Read as: {doc.kind}")
    _print_result("A, rules only", extract(doc, ctx))
    if model and doc.kind != "xml":
        from kwart.extraction import extract_with_model
        out, run = extract_with_model(doc, ctx, model)
        _print_result("B, rules and model", out)
        print(f"  model: {run.seconds:.1f} s, {run.tokens_in} tokens in, {run.tokens_out} out"
              + (f", {run.error}" if run.error else ""))
    print(f"\n{time.monotonic() - started:.1f} s in all")
    return 0


def _print_result(title: str, out: Extraction) -> None:
    print(f"\n{title}")
    for name in FIELDS:
        found = out[name]
        print(f"  {name:15} {found.status:8} {page.show(found.value)}".replace("\n", "; ")
              + (f"   [{'; '.join(found.reasons)}]" if found.reasons else ""))
    for note in out.notes:
        print(f"  note: {note}")


def command_compare(args, ctx: Context, model: ModelSettings | None) -> int:
    jobs, _ = ready_documents(args)
    results, unread = [], []
    cache = AnswerCache(args.cache)
    for job in jobs:
        try:
            outcome = evaluate(job.path, ctx, model, cache, reuse=True)
        except Exception as error:   # shown on the page by type only, like everywhere else
            unread.append(f"{job.name}: {error if isinstance(error, ReadError) else type(error).__name__}")
            continue
        if outcome.run and outcome.run.error:
            unread.append(f"{job.name}: B shows the rules alone, because of the model ({outcome.run.error})")
        rows = []
        for name in FIELDS:
            found = {method: out[name] for method, out in outcome.results.items()}
            verdicts = {method: verdict(name, f, job.wanted[name]) for method, f in found.items()}
            if set(verdicts.values()) != {"right"}:
                rows.append((name, job.wanted[name], found, verdicts))
        results.append({"name": job.name, "file": job.path.name, "kind": outcome.kind, "rows": rows})
    if not jobs:
        return 1
    html, count = page.build(results, unread)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(html, "utf-8")
    print(args.out.as_posix())
    print(f"{count} differences" + (f", and {len(unread)} remarks under \"Not compared\"" if unread else ""))
    return 0


def command_score(args, ctx: Context, model: ModelSettings | None) -> int:
    jobs, problems = ready_documents(args)
    if not jobs:
        return 1
    methods = ["A", "B", "C"] if model else ["A"]
    scores: dict[tuple[str, str], Score] = {}
    reading: dict[str, list[float]] = {}
    timed: dict[str, list[tuple[str, float, bool]]] = {}   # method: (kind, seconds, first call)
    from_cache = c_asked = c_docs = 0
    cache = AnswerCache(args.cache)

    for job in jobs:
        try:
            outcome = evaluate(job.path, ctx, model, cache, args.cached)
        except ReadError as error:
            problems += 1
            print(f"{job.name} | not read: {error}")
            continue
        except Exception as error:   # the message could hold document text, so only its type is shown
            problems += 1
            print(f"{job.name} | failed: {type(error).__name__}")
            continue
        kind, run = outcome.kind, outcome.run
        reading.setdefault(kind, []).append(outcome.reading)
        for method, out in outcome.results.items():
            detail = scores.setdefault((kind, method), Score()).add(out, job.wanted)
            right = len(FIELDS) - sum(len(v) for k, v in detail.items() if k != "flagged though right")
            parts = [f"{job.name} {method} {kind:4} {right}/{len(FIELDS)} fields"]
            parts += [f"{k}: {', '.join(v)}" for k, v in detail.items() if v]
            if run and method == "B":
                parts.append("saved answer" if outcome.cached else f"{run.seconds:.0f} s")
                parts.append(f"{run.tokens_in} tokens in, {run.tokens_out} out, {run.attempts} {'try' if run.attempts == 1 else 'tries'}")
                if run.error:
                    parts.append(run.error)
                    problems += 1
            if run and method == "C":
                parts.append("asked the model" if outcome.c_asked else "rules were enough")
            print(" | ".join(parts), flush=True)
            seconds = outcome.seconds(method)
            if seconds is not None and method != "A":
                asked = method == "B" or outcome.c_asked
                timed.setdefault(method, []).append((kind, seconds, bool(asked and run and run.load_seconds > 1)))
        if outcome.cached:
            from_cache += 1
        if run:
            c_docs += 1
            c_asked += outcome.c_asked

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
    for method, runs in timed.items():
        for title, loading in (("first call, loading the model", True), ("following calls", False)):
            for kind in ("pdf", "scan"):
                times = [t for k, t, first in runs if k == kind and first == loading]
                if times:
                    print(f"{method}, {kind}, {title}: {len(times)} timed, median {median(times):.1f} s, longest {max(times):.1f} s"
                          + (" (includes documents where the rules were enough)" if method == "C" and not loading else ""))
    if c_docs:
        print(f"C asked the model for {c_asked} of {c_docs} PDF and scan documents.")
    if from_cache:
        print(f"{from_cache} answers came from the cache and are not timed.")
    if problems:
        print(f"{problems} problems, listed above.")
    return 0 if scores else 1


def main() -> int:
    parser = argparse.ArgumentParser(prog="extraction_test", description="Kwart extraction test")
    commands = parser.add_subparsers(dest="command", required=True)
    one = commands.add_parser("extract", help="show the result for one document")
    one.add_argument("file", type=Path)
    sheets = commands.add_parser("prepare", help="create an empty answer sheet per document")
    score = commands.add_parser("score", help="compare A, B and C with the answer sheets, scores only")
    score.add_argument("--cached", action="store_true", help="use the model's saved answers where nothing changed")
    compare = commands.add_parser("compare", help="write a private page with every difference")
    compare.add_argument("--out", type=Path, default=PRIVATE / "compare.html")
    for command in (sheets, score, compare):
        command.add_argument("--docs", type=Path, default=PRIVATE / "docs")
        command.add_argument("--expected", type=Path, default=PRIVATE / "expected")
    for command in (score, compare):
        command.add_argument("--cache", type=Path, default=PRIVATE / "cache")
    for command in (one, score, compare):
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
    if args.command in ("score", "compare") and not (args.own_vat and args.own_name):
        print("KWART_OWN_VAT or KWART_OWN_NAME is not set in .env, so your own company can be taken for the other one.\n")
    if args.command == "score":
        return command_score(args, ctx, model)
    if args.command == "compare":
        return command_compare(args, ctx, model)
    try:
        return command_extract(args, ctx, model)
    except (ReadError, OSError) as error:
        print(f"Not read: {error if isinstance(error, ReadError) else type(error).__name__}")
        return 1


if __name__ == "__main__":
    sys.exit(main())
