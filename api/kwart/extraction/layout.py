"""Rebuilds lines and columns from positioned words (PDF text or OCR)."""

from __future__ import annotations

from statistics import median

from .types import Cell, Line, Word

_SPACES = str.maketrans({"\u00a0": " ", "\u202f": " ", "\u2009": " ", "\u2212": "-", "\u2013": "-", "\u2019": "'"})


def clean(text: str) -> str:
    return text.translate(_SPACES)


def build_lines(words: list[Word]) -> list[Line]:
    rows: list[list[Word]] = []
    for word in sorted(words, key=lambda w: (w.top + w.bottom) / 2):
        centre = (word.top + word.bottom) / 2
        if rows:
            last = rows[-1]
            row_centre = sum((w.top + w.bottom) / 2 for w in last) / len(last)
            height = min(median(w.bottom - w.top for w in last), word.bottom - word.top)
            if abs(centre - row_centre) <= max(height, 1) * 0.5:
                last.append(word)
                continue
        rows.append([word])
    return [_line(sorted(row, key=lambda w: w.x0)) for row in rows]


def _line(row: list[Word]) -> Line:
    cells: list[Cell] = []
    run: list[Word] = []
    for word in row:
        # A normal space is about a third of the letter height; columns are further apart.
        if run and word.x0 - run[-1].x1 > 0.75 * (word.bottom - word.top):
            cells.append(_cell(run))
            run = []
        run.append(word)
    cells.append(_cell(run))
    return Line(tuple(cells))


def _cell(run: list[Word]) -> Cell:
    return Cell(clean(" ".join(w.text for w in run)), run[0].x0, run[-1].x1)
