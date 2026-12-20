"""OCR with Tesseract, after straightening and cleaning the image."""

from __future__ import annotations

import io
import re
import subprocess

import numpy as np
from PIL import Image, ImageFilter, ImageOps

from .layout import build_lines, clean
from .types import Line, ReadError, Word

LANGUAGES = "fra+nld+eng+deu"
SURE = 70   # below this Tesseract confidence, a word is treated as unsure
Image.MAX_IMAGE_PIXELS = 80_000_000


def open_image(data: bytes) -> Image.Image:
    try:
        image = Image.open(io.BytesIO(data))
        image.load()
        return ImageOps.exif_transpose(image)
    except Exception:
        raise ReadError("the image is damaged or too large") from None


def read_image(image: Image.Image) -> tuple[list[Line], set[str]]:
    page = _straighten(_turn_upright(_clean(image)))
    # 6 keeps rows together, 4 copes better with mixed sizes. Keep the one that reads best.
    words = max((_tesseract(page, mode) for mode in ("6", "4")), key=_sure_letters)
    unsure = {w for word in words if word.conf < SURE for w in clean(word.text).split()}
    return build_lines(words), unsure


def _sure_letters(words: list[Word]) -> int:
    return sum(len(w.text) for w in words if w.conf >= SURE)


def _outside_paper(small: Image.Image) -> np.ndarray | None:
    """Where a photo shows the table instead of the paper, or None if it is all paper."""
    light = np.asarray(small.filter(ImageFilter.MaxFilter(9)).filter(ImageFilter.GaussianBlur(3)))
    counts = np.bincount(light.ravel(), minlength=256).astype(np.float64)
    levels = np.arange(256)
    below = counts.cumsum()
    above = below[-1] - below
    sums = (counts * levels).cumsum()
    with np.errstate(divide="ignore", invalid="ignore"):   # Otsu: the split with the clearest difference
        gap = (sums[-1] - sums) / above - sums / below
        split = int(np.nanargmax(np.where((below > 0) & (above > 0), below * above * gap ** 2, np.nan))) \
            if (counts > 0).sum() > 1 else 0
    paper = light > split
    if not 0.1 < paper.mean() < 0.97 or light[paper].mean() - light[~paper].mean() < 40:
        return None
    # Fill to straight rows and columns, so a shadow inside the paper is never removed.
    rows = np.maximum.accumulate(paper, 1) & np.maximum.accumulate(paper[:, ::-1], 1)[:, ::-1]
    cols = np.maximum.accumulate(paper, 0) & np.maximum.accumulate(paper[::-1], 0)[::-1]
    return ~(rows | cols)


def _clean(image: Image.Image) -> Image.Image:
    grey = image.convert("L")
    longest = max(grey.size)
    scale = 3500 / longest if longest > 3500 else max(1.0, min(3.0, 1800 / longest))
    if scale != 1:
        grey = grey.resize((round(grey.width * scale), round(grey.height * scale)), Image.LANCZOS)
    # Divide by the blurred background to remove shadows and uneven light.
    small = grey.resize((max(1, grey.width // 8), max(1, grey.height // 8)))
    light = small.filter(ImageFilter.MaxFilter(9)).filter(ImageFilter.GaussianBlur(12)).resize(grey.size)
    flat = np.asarray(grey, np.float32) / np.maximum(np.asarray(light, np.float32), 1) * 255
    outside = _outside_paper(small)
    if outside is not None:
        mask = Image.fromarray((outside * 255).astype(np.uint8)).filter(ImageFilter.MaxFilter(5)).resize(grey.size)
        flat = np.where(np.asarray(mask) > 127, 255, flat)
    return ImageOps.autocontrast(Image.fromarray(np.clip(flat, 0, 255).astype(np.uint8)), cutoff=1)


def _turn_upright(image: Image.Image) -> Image.Image:
    """Undo a quarter or half turn, when Tesseract is confident about it."""
    result = _run(image, ["--psm", "0", "-l", "osd"], check=False)
    turn = re.search(r"Rotate: (\d+)", result)
    sure = re.search(r"Orientation confidence: ([\d.]+)", result)
    if turn and sure and int(turn[1]) and float(sure[1]) > 2:
        return image.rotate(-int(turn[1]), expand=True, fillcolor=255)
    return image


def _straighten(image: Image.Image) -> Image.Image:
    """Find the angle at which the text rows are sharpest."""
    small = image.copy()
    small.thumbnail((900, 900))
    ink = Image.fromarray(((np.asarray(small) < 150) * 255).astype(np.uint8))

    def sharpness(angle: float) -> float:
        rows = np.asarray(ink.rotate(float(angle)), np.float32).sum(axis=1)
        return float(((rows[1:] - rows[:-1]) ** 2).sum())

    best = max(np.arange(-12, 12.1, 1.0), key=sharpness)
    best = max(np.arange(best - 1, best + 1.01, 0.1), key=sharpness)
    if abs(best) < 0.15:
        return image
    return image.rotate(float(best), resample=Image.BICUBIC, expand=True, fillcolor=255)


def _run(image: Image.Image, options: list[str], check: bool = True) -> str:
    buffer = io.BytesIO()
    image.save(buffer, "PNG", compress_level=1)
    try:   # piped, so the page is never written to a project folder
        done = subprocess.run(
            ["tesseract", "stdin", "stdout", "--dpi", "300", *options],
            input=buffer.getvalue(), capture_output=True, timeout=180,
        )
    except (OSError, subprocess.TimeoutExpired):
        raise ReadError("Tesseract is missing or took too long") from None
    if check and done.returncode:
        raise ReadError("Tesseract failed")
    return done.stdout.decode("utf-8", "replace")


def _tesseract(image: Image.Image, mode: str) -> list[Word]:
    words = []
    for row in _run(image, ["-l", LANGUAGES, "--psm", mode, "tsv"]).splitlines()[1:]:
        cols = row.split("\t")
        if len(cols) < 12 or cols[0] != "5" or not cols[11].strip():
            continue
        x, y, w, h = map(float, cols[6:10])
        words.append(Word(cols[11].strip(), x, x + w, y, y + h, float(cols[10])))
    return words
