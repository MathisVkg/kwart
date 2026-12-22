"""Who sent the document and who received it (spec 3.7). Certain only with a sign that says so, never from the layout alone."""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from .parse import _VAT_BODY, _spaced, find_dates, find_money, find_vat, fold, normalise_vat, vat_country
from .rules import (
    _BILL, _CREDIT, _DATE_STRONG, _DUE, _LEGAL, _NUMBER_LABEL, _VAT_WORD, TABLE, choose_name, is_own_vat, is_stamp, name_confirmed,
    named_countries, other_vat_numbers, own_block, plain_name,
)
from .types import Cell, Context, Document, Extraction, Field

SENDER, RECIPIENT = "sender", "recipient"
OTHER = {SENDER: RECIPIENT, RECIPIENT: SENDER}
SIDE = {SENDER: "in", RECIPIENT: "out"}   # what it means when the own company is the one
ROLE = {"in": RECIPIENT, "out": SENDER}   # what the other company then is

# Without accents. The clear labels, the nouns that are also used for other things, and words too short to mean much by themselves.
_CLEAR = {
    SENDER: "bill from|billed by|issued by|facture par|gefactureerd door|rechnungssteller",
    RECIPIENT: "bill to|billed to|invoice to|facture a|factuur aan|gefactureerd aan|rechnung an|rechnungsempfanger",
}
_NOUN = {
    SENDER: "seller|emetteur|vendeur|verkoper|verkaufer",
    RECIPIENT: "customer|client|buyer|destinataire|acheteur|klant|koper|kunde|kaufer",
}
_SHORT = {SENDER: "from|de|van|von", RECIPIENT: "to|a|aan|an"}
_NAMES_START_SO = {"de", "van", "von", "an"}   # "De Smet SRL", "Van Damme BV", "An Post": only a label before the own name

_LABELS = {(kind, role): re.compile(rf"^\W*(?P<word>{words})(?:\s*/\s*(?:{'|'.join(x[role] for x in (_CLEAR, _NOUN, _SHORT))}))*(?!\w)\s*(?P<colon>[:：])?\s*")
           for kind, group in (("clear", _CLEAR), ("noun", _NOUN), ("short", _SHORT)) for role, words in group.items()}

# The same labels when the spaces in them can't be trusted: "BILL F ROM:".
_CLOSED = {re.sub(r"[ ]", "", word): role for role, words in _CLEAR.items() for word in words.split("|")}

# Whose VAT number it is, in the words next to it: "N° TVA du client", "Uw btw-nummer", "Our VAT number".
_VAT = r"(?:tva|vat|btw|ust|mwst)"
_THEIR_VAT = re.compile(rf"\b{_VAT}\b[^:]{{0,20}}\b(?:client|customer|buyer|acheteur|klant|koper|kunden?|kaufer)\b"
                        rf"|\b(?:client|customer|buyer|klant|kunden?|votre|your|uw|ihre?)\b[^:.]{{0,15}}{_VAT}\b")
_OUR_VAT = re.compile(rf"\b(?:notre|our|ons|onze|unsere?)\b[^:.]{{0,15}}{_VAT}\b")

_ATTENTION = re.compile(r"^\W*(?:attn|attention|t\.?a\.?v|z\. ?hd|c/o|a l'attention)\b")
_UK = re.compile(r"^\W*(?:u\.?k\.?|great britain)\W*$")
_LONGEST = 12   # lines in a block


def _own_digits(ctx: Context) -> str:
    return re.sub(r"\D", "", ctx.own.vat).lstrip("0")


def has_own_vat(text: str, ctx: Context) -> bool:
    """The own VAT number, with or without BE, a leading zero, dots or spaces, but not as a part of a longer number."""
    digits = _own_digits(ctx)
    if len(digits) < 8:
        return False
    spaced = r"[ ./-]?".join(digits)
    return re.search(rf"(?<!\d)(?<!\d[ ./-])(?:0[ ./-]?)?{spaced}(?![ ./-]?\d)", text) is not None and not re.search(r"\b(?!BE)[A-Z]{2}\s?0?" + spaced, text)


def is_own_line(text: str, ctx: Context) -> bool:
    """The own name standing by itself, perhaps with an address behind it. Not a sentence that mentions it."""
    own = plain_name(ctx.own.name)
    if not own or len(text) > 90:
        return False
    return plain_name(_head(text)) == own


def _head(text: str) -> str:
    """What stands before an address."""
    return re.split(r"\s[-–|•]\s|[,;|•(]|\s{2,}", text.strip())[0]


@dataclass
class Block:
    """The lines under or behind a label: one company."""
    role: str
    kind: str
    cells: list[tuple[int, int]] = field(default_factory=list)   # line and cell, the label's own cell included when the name is in it
    lines: list[str] = field(default_factory=list)

    @property
    def text(self) -> str:
        return "\n".join(self.lines)

    def is_own(self, ctx: Context) -> bool:
        return (any(has_own_vat(x, ctx) or is_own_line(x, ctx) for x in self.lines)
                or any(is_own_line(f"{a} {b}", ctx) for a, b in zip(self.lines[:2], self.lines[1:3])))   # a name over two lines

    def country(self) -> str | None:
        """The last one named: it stands at the end of an address."""
        for line in reversed(self.lines[1:]):
            if _UK.match(fold(line)):
                return "GB"
            if named := named_countries(line):
                return named[-1]
        return None

    def vat(self, ctx: Context) -> tuple[str, str] | None:
        """(number, printed words). Without country letters, the country of the address gives them."""
        for line in self.lines:
            if found := [f for f in find_vat(line) if not is_own_vat(f.value, ctx)]:
                return found[0].value, found[0].raw
        code = {"GR": "EL", "CH": "CHE"}.get(country := self.country(), country)
        if code not in _VAT_BODY:
            return None
        for line in self.lines:
            if label := _VAT_WORD.search(fold(line)):
                if m := re.search(rf"(?<![\w.]){_spaced(_VAT_BODY[code]).replace('[ .-]?', '', 1)}(?![A-Za-z0-9]|[ .-]?\d)", line[label.end():]):
                    return normalise_vat(code + m[0]), m[0]
        return None

    def name(self) -> tuple[list[str], bool] | None:
        """(its lines, whether that is all of it). A name can run over two lines, up to its legal form."""
        lines = [x for x in self.lines if not _ATTENTION.match(fold(x)) and not is_stamp(x)]
        if not lines or sum(c.isalpha() for c in lines[0]) < 2 or len(lines[0]) > 90 or not plain_name(lines[0]):
            return None
        first = lines[0]
        if _LEGAL.search(fold(first)):
            return [first], True
        for count, line in enumerate(lines[1:3], 2):
            if re.search(r"[\d@:]", line) or named_countries(line) or len(line) > 60:
                break
            if _LEGAL.search(fold(line)):
                return lines[:count], True
        # The next line is only letters: the rest of the name, or the name of a building or a person.
        unsure = len(lines) > 1 and not re.search(r"[\d@:,]", lines[1]) and not named_countries(lines[1]) and len(lines[1].split()) > 1
        return [first], not unsure

    def is_named(self, ctx: Context) -> bool:
        """Surely a company: with its legal form or its VAT number, not only some words behind "Client:" or "From:"."""
        name = self.name()
        return name is not None and (_LEGAL.search(fold(" ".join(name[0]))) is not None or self.vat(ctx) is not None)

    def is_company(self) -> bool:
        """Enough to be a company, and not a period, a route or a page number behind a short word."""
        if not self.name() or find_dates(self.lines[0]) or find_money(self.lines[0]):
            return False
        return (self.kind == "clear" or _LEGAL.search(fold(self.text)) is not None or bool(find_vat(self.text))
                or _VAT_WORD.search(fold(self.text)) is not None or (len(self.lines) > 1 and any(c.isdigit() for c in "".join(self.lines[1:]))))


def _label(text: str, ctx: Context) -> tuple[str, str, str] | None:
    """(kind, role, what stands behind it in the same cell), when a cell is or starts with a label."""
    folded = fold(text)
    for (kind, role), pattern in _LABELS.items():
        if not (m := pattern.match(folded)):
            continue
        rest = text[m.end():].strip()
        if not rest:
            return kind, role, ""
        if m["colon"]:
            return (kind, role, rest) if sum(c.isalpha() for c in rest) >= 3 else None
        # No colon: only when what follows is a company, not the rest of a sentence.
        if len(rest) > 60 or rest.endswith("."):
            company = False
        elif is_own_line(rest, ctx):
            company = True
        elif kind == "clear":
            company = rest[0].isupper() and len(rest.split()) <= 6
        else:
            company = m["word"] not in _NAMES_START_SO and rest[0].isupper() and re.search(rf"{_LEGAL.pattern}\W*$", fold(rest)) is not None
        return (kind, role, rest) if company else None
    closed = re.sub(r"[\s:：]", "", folded)
    return ("clear", _CLOSED[closed], "") if closed in _CLOSED else None


def _ends_block(text: str) -> bool:
    folded = fold(text)
    return any(p.search(folded) for p in (_NUMBER_LABEL, _DATE_STRONG, TABLE)) or bool(_BILL.match(folded) or _CREDIT.match(folded) or _DUE.match(folded.strip()))


def find_blocks(doc: Document, ctx: Context) -> list[Block]:
    labels = {(i, j): found for i, line in enumerate(doc.lines) for j, cell in enumerate(line.cells) if (found := _label(cell.text, ctx))}
    return [block for at, (kind, role, rest) in labels.items() if (block := _block(doc, labels, at, kind, role, rest)).lines]


def _block(doc: Document, labels: dict, at: tuple[int, int], kind: str, role: str, rest: str) -> Block:
    i, j = at
    row, label = doc.lines[i].cells, doc.lines[i].cells[j]
    letter = max((label.x1 - label.x0) / max(len(label.text), 1), 1)
    block = Block(role, kind)
    if rest:
        if _label_again(rest):
            return block   # "Bill from: Bill to:" run together: nothing can be told apart
        block.cells, block.lines = [at], [rest]
    # Where the next column starts: at the cell beside the label, or at another label a little higher or lower.
    limit = min([c.x0 for c in row[j + 1:]] + [doc.lines[k].cells[m].x0 for k, m in labels if abs(k - i) <= 4 and doc.lines[k].cells[m].x0 > label.x1],
                default=float("inf"))
    beside = row[j + 1] if len(row) > j + 1 else None
    start = label
    below = _below(doc, labels, i, label, letter, limit, None)
    if not rest and beside and (i, j + 1) not in labels and not _ends_block(beside.text) and sum(c.isalpha() for c in beside.text) >= 3 \
            and (not below or below[0][1][0][1].text.rstrip().endswith(":")):
        # A table: "Client:   Meridian Ltd", with "Address:" under the label and the address under the name.
        block.cells, block.lines = [(i, j + 1)], [beside.text]
        start, limit = beside, min((c.x0 for c in row[j + 2:]), default=float("inf"))
        below = _below(doc, labels, i, start, letter, limit, label)
    for number, cells in below:
        block.cells += [(number, k) for k, _ in cells]
        block.lines.append(" ".join(c.text for _, c in cells))
        if find_vat(block.lines[-1]) or _VAT_WORD.search(fold(block.lines[-1])) and sum(c.isdigit() for c in block.lines[-1]) >= 8:
            break   # the VAT number closes a block, so the next company never gets in
    return block


def _label_again(rest: str) -> bool:
    return any(p.fullmatch(fold(rest)) for p in _LABELS.values())


def _below(doc: Document, labels: dict, i: int, start: Cell, letter: float, limit: float, beside: Cell | None) -> list[tuple[int, list[tuple[int, Cell]]]]:
    """The cells of the same column on the next lines, until something else begins."""
    found, reach, misses = [], start.x1, 0
    bottom, height = doc.lines[i].bottom, doc.lines[i].bottom - doc.lines[i].top
    for number in range(i + 1, min(i + 1 + 2 * _LONGEST, len(doc.lines))):
        line = doc.lines[number]
        if line.top < doc.lines[i].top:
            break   # the next page
        if height and line.top - bottom > 3.2 * max(height, line.bottom - line.top):
            break
        cells = []
        for k, cell in enumerate(line.cells):
            aligned = start.x0 - 3 * letter <= cell.x0 <= reach or abs(cell.x1 - start.x1) <= letter
            behind = bool(cells) and cells[-1][1].text.rstrip().endswith(":")   # "VAT ID:   123"
            in_front = beside is not None and cell.x0 >= beside.x0 - letter and cell.x1 <= start.x0
            if cell.x0 < limit - letter and (aligned or behind or in_front):
                cells.append((k, cell))
        if not cells:
            misses += 1
            if misses > 3:
                break
            continue
        if any((number, k) in labels or _ends_block(cell.text) for k, cell in cells):
            break
        misses = 0
        bottom = line.bottom
        reach = min(max(reach, *(c.x1 for _, c in cells)), limit)
        found.append((number, cells))
        if len(found) == _LONGEST:
            break
    return found


def _vat_owner(doc: Document, i: int, j: int) -> str | None:
    """What the words next to a VAT number say about whose it is: in its cell, left of it, or above it."""
    line = doc.lines[i]
    cell = line.cells[j]
    texts = [cell.text, *(c.text for c in line.cells[max(0, j - 1):j])]
    if i:
        texts += [c.text for c in doc.lines[i - 1].cells if c.x0 <= cell.x1 and c.x1 >= cell.x0 and len(c.text) <= 40]
    for text in map(fold, texts):
        if _OUR_VAT.search(text):
            return SENDER
        if _THEIR_VAT.search(text):
            return RECIPIENT
    return None


@dataclass
class Parties:
    side: str                # "in" or "out": a guess when there are reasons
    reasons: list[str]
    blocks: list[Block]
    hints: set[str]          # every side that something points to


def find_parties(doc: Document, ctx: Context) -> Parties:
    blocks = [b for b in find_blocks(doc, ctx) if b.is_own(ctx) or b.is_company()]
    own, others = [b for b in blocks if b.is_own(ctx)], [b for b in blocks if not b.is_own(ctx)]
    in_blocks = {at for b in others for at in b.cells}
    places = [(i, j) for i, line in enumerate(doc.lines) for j, c in enumerate(line.cells)
              if (i, j) not in in_blocks and (has_own_vat(c.text, ctx) or is_own_line(c.text, ctx))]

    # What says it, and what only points to it. "Client: website renewal" or "From: Brussels" can stand on any invoice, so a vague label
    # counts for another company only with its VAT number in the block, and a short word only when both companies have a label.
    signs, hints = set(), {SIDE[OTHER[b.role]] for b in others if b.kind == "clear" or b.is_named(ctx)}
    for b in own:
        paired = any(o.role == OTHER[b.role] and (o.kind == "clear" or o.is_named(ctx)) for o in others)
        (signs if b.kind != "short" or paired or any(has_own_vat(x, ctx) for x in b.lines) else hints).add(SIDE[b.role])
    for i, line in enumerate(doc.lines):
        for j, cell in enumerate(line.cells):
            mine = has_own_vat(cell.text, ctx)
            if (mine or any(not is_own_vat(f.value, ctx) for f in find_vat(cell.text))) and (role := _vat_owner(doc, i, j)):
                if mine:
                    signs.add(SIDE[role])
                elif own or places:
                    signs.add(SIDE[OTHER[role]])
    if own or places:
        signs |= {SIDE[OTHER[b.role]] for b in others if b.kind == "clear" or b.kind == "noun" and b.vat(ctx)}
    if len(signs) == 1 and hints <= signs:
        return Parties(*signs, [], blocks, signs | hints)

    numbers = other_vat_numbers(doc, ctx)
    first_other = min((i for i, line in enumerate(doc.lines) for c in line.cells if any(f.value in numbers for f in find_vat(c.text))), default=None)
    own_first = bool(places) and first_other is not None and places[0][0] < first_other
    if signs and len(signs | hints) > 1:
        reason = "signs contradict each other"
    elif not own and not places:
        reason = "own company not found"
    else:
        reason = "own company stands first" if own_first else "nothing says who sent it"
    # Coming first says little: on the documents of the test it was wrong each time. Money out is by far the most common.
    guess = next(iter(hints)) if len(hints) == 1 and (own or places) else "out"
    return Parties(guess, [reason], blocks, signs | hints)


def named_companies(doc: Document, ctx: Context) -> tuple[set[str], set[str]]:
    """Every VAT number, and every text that could be a company's name, to look for contacts that are already known."""
    numbers, names = set(), set()
    for line in doc.lines:
        for cell in line.cells:
            numbers |= {f.value for f in find_vat(cell.text) if not is_own_vat(f.value, ctx)}
            for text in {cell.text, _head(cell.text)}:
                if len(text) <= 90 and sum(c.isalpha() for c in text) >= 2 and not is_own_line(text, ctx) and plain_name(text) != "total":
                    names.add(text)
    return numbers, names


def put_parties(doc: Document, ctx: Context, out: Extraction, wanted: str | None = None) -> None:
    """The direction, and the other company: its name, VAT number and country, all from the same block."""
    found = find_parties(doc, ctx)
    side = wanted or found.side
    out.direction = Field(side, "", list(found.reasons))
    out.hints = found.hints
    # The same company can be named in several places: the most complete one says the most.
    block = max((b for b in found.blocks if b.role == ROLE[side] and not b.is_own(ctx)), key=lambda b: b.vat(ctx) is not None, default=None)
    elsewhere = {at for b in found.blocks if b.is_own(ctx) or b.role != ROLE[side] for at in b.cells} | own_block(doc, ctx) | {
        (i, j) for i, line in enumerate(doc.lines) for j, cell in enumerate(line.cells) if _label(cell.text, ctx)}
    numbers = other_vat_numbers(doc, ctx, elsewhere)
    if block:
        _from_block(doc, block, numbers, elsewhere, ctx, out)
    else:
        _from_document(doc, numbers, elsewhere, ctx, out)
    if not wanted and not found.reasons and not out["party_name"].value and not out["vat_number"].value:
        out.direction.flag("no other company found")


def _from_block(doc: Document, block: Block, numbers: dict, elsewhere: set, ctx: Context, out: Extraction) -> None:
    lines, whole = block.name()
    out["party_name"] = Field(" ".join(lines), "\n".join(lines))
    if not whole and not name_confirmed(doc, lines[0], None, elsewhere):
        out["party_name"].flag("no second sign for this name")
    country = block.country()
    if vat := block.vat(ctx):
        out["vat_number"] = Field(*vat)
        country = country or vat_country(vat[0])
    elif numbers:   # printed elsewhere, in the footer for example
        value, printed = next(iter(numbers.items()))
        out["vat_number"] = Field(value, printed.raw)
        if len(numbers) > 1:
            out["vat_number"].flag("several VAT numbers in the document")
        elif country and vat_country(value) != country:
            out["vat_number"].flag("not certain")
        country = country or vat_country(value)
    out["country"] = Field(country)


def _from_document(doc: Document, numbers: dict, elsewhere: set, ctx: Context, out: Extraction) -> None:
    if numbers:
        value, first = next(iter(numbers.items()))
        out["vat_number"] = Field(value, first.raw)
        out["country"] = Field(vat_country(value))
        if len(numbers) > 1:
            out["vat_number"].flag("several VAT numbers in the document")
            if len({vat_country(v) for v in numbers}) > 1:
                out["country"].flag("several VAT numbers in the document")
        elif not ctx.own.vat:
            out["vat_number"].flag("own VAT number is not set, so this could be yours")
    else:
        named = named_countries("\n".join(c.text for i, line in enumerate(doc.lines) for j, c in enumerate(line.cells) if (i, j) not in elsewhere))
        foreign = [c for c in named if c != "BE"]
        if named:
            out["country"] = Field((foreign or named)[0])
            if len(foreign) != 1:
                out["country"].flag("not certain")
    name, confirmed = choose_name(doc, ctx, out["vat_number"].value, elsewhere)
    if name:
        out["party_name"] = Field(name, name)
        if not confirmed:
            out["party_name"].flag("no second sign for this name")
