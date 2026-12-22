"""Rebuilds lines and columns from positioned words (PDF text or OCR)."""

from __future__ import annotations

import re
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
    return [_line(_join_letters(sorted(row, key=lambda w: w.x0))) for row in rows]


def _join_letters(row: list[Word]) -> list[Word]:
    """Words printed with space between their letters: "B I L L   T O :" becomes "BILL TO:" again."""
    out: list[Word] = []
    i = 0
    while i < len(row):
        end = i
        while end < len(row) and len(row[end].text) == 1 and not row[end].text.isdigit():
            end += 1
        run = row[i:end]
        i = max(end, i + 1)
        gaps = [b.x0 - a.x1 for a, b in zip(run, run[1:])]
        height = max((w.bottom - w.top for w in run), default=0)
        usual = sorted(gaps)[len(gaps) // 4] if gaps else 0
        if sum(w.text.isalpha() for w in run) < 3 or not 0 < usual <= height:
            out += run or [row[i - 1]]
            continue
        # Between words there is a space on top of the usual distance on both sides. Anything wider is another column.
        text, first = run[0].text, 0
        for k, gap in enumerate(gaps, 1):
            if gap > 2 * usual + 0.6 * height:
                out.append(_joined(text, run[first:k]))
                text, first = "", k
            elif gap > usual + 0.2 * height:
                text += " "
            text += run[k].text
        out.append(_joined(text, run[first:]))
    return out


def _joined(text: str, words: list[Word]) -> Word:
    return Word(text, words[0].x0, words[-1].x1, min(w.top for w in words), max(w.bottom for w in words), min(w.conf for w in words))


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
    return Line(tuple(cells), min(w.top for w in row), max(w.bottom for w in row))


# Some till systems space out the characters of an amount: "1 2 . 5 0".
_SPACED_AMOUNT = re.compile(r"(?<!\S)\d(?: \d)* [.,] \d \d(?!\S)")


def _cell(run: list[Word]) -> Cell:
    text = _SPACED_AMOUNT.sub(lambda m: m[0].replace(" ", ""), clean(" ".join(w.text for w in run)))
    return Cell(text, run[0].x0, run[-1].x1)
