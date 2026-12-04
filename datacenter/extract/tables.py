"""Turn OCR words into table rows: label, note reference, and value columns.

Handles numbers printed with space thousands separators ("13 131 643 463"), negatives in parentheses,
dashes as nil, and right-aligned columns. Nothing is guessed: a group that does not fit a column or a note
reference is kept as part of the label.
"""
from __future__ import annotations

import re
import statistics
from dataclasses import dataclass, field

from .ocr import PageOCR, Word

NUM_RE = re.compile(r"^\(?-?\d[\d.,]*\)?$")
DASHES = {"-", "–", "—", "."}
MONTHS = re.compile(r"january|february|march|april|may|june|july|august|september|october|november|december", re.I)
NOTE_RE = re.compile(r"^\(\d{1,2}\)$")
DEC_RE = re.compile(r"^\(?\d+\.\d{1,2}\)?$")


@dataclass
class Group:
    tokens: list[Word]
    @property
    def left(self): return min(t.left for t in self.tokens)
    @property
    def right(self): return max(t.right for t in self.tokens)
    @property
    def cx(self): return (self.left + self.right) / 2
    @property
    def text(self): return " ".join(t.text for t in self.tokens)
    @property
    def conf(self): return min(t.conf for t in self.tokens)
    @property
    def is_dash(self): return len(self.tokens) == 1 and self.tokens[0].text in DASHES

    def value(self):
        if self.is_dash:
            return 0.0
        raw = self.text.replace(" ", "")
        neg = raw.startswith("(") or raw.startswith("-") or raw.endswith(")")
        if len(self.tokens) == 1 and DEC_RE.match(self.tokens[0].text):
            v = float(self.tokens[0].text.strip("()"))
        else:
            digits = re.sub(r"[^\d]", "", raw)
            if not digits:
                return None
            v = float(int(digits))
        return -v if neg else v


@dataclass
class Row:
    page: int
    y: float
    label: str
    note: str | None = None
    values: dict = field(default_factory=dict)      # column index -> (value, min_conf)
    raw: list = field(default_factory=list)
    header: bool = False


def group_lines(words: list[Word]) -> list[list[Word]]:
    if not words:
        return []
    h = statistics.median(w.height for w in words)
    lines: list[list[Word]] = []
    for w in sorted(words, key=lambda w: w.cy):
        if lines and abs(w.cy - statistics.mean(x.cy for x in lines[-1])) < 0.6 * h:
            lines[-1].append(w)
        else:
            lines.append([w])
    return [sorted(l, key=lambda w: w.left) for l in lines]


def _numeric(t: Word) -> bool:
    # a lone "(" / ")" is the sign of a neighbouring number that OCR separated by a space
    return bool(NUM_RE.match(t.text)) or t.text in DASHES or t.text in ("(", ")")


def _suffix_groups(line: list[Word], gap: float) -> tuple[list[Word], list[Group]]:
    """Split a line into label tokens and trailing numeric groups (grouped by x-gap)."""
    i = len(line)
    while i > 0 and _numeric(line[i - 1]):
        i -= 1
    label, nums = line[:i], line[i:]
    groups: list[Group] = []
    for t in nums:
        if groups and t.left - groups[-1].tokens[-1].right < gap:
            groups[-1].tokens.append(t)
        else:
            groups.append(Group([t]))
    return label, groups


def _cluster(xs: list[float], tol: float) -> list[list[float]]:
    out: list[list[float]] = []
    for x in sorted(xs):
        if out and x - out[-1][-1] <= tol:
            out[-1].append(x)
        else:
            out.append([x])
    return out


def parse_table(page: PageOCR, y_min: float = 0, y_max: float | None = None, min_col_rows: int = 3) -> tuple[list[Row], list[tuple]]:
    """Parse the words of one page into rows. Returns (rows, columns) where columns = [(left, right)] ascending."""
    words = [w for w in page.words if w.cy >= y_min and (y_max is None or w.cy <= y_max)]
    lines = group_lines(words)
    if not lines:
        return [], []
    h = statistics.median(w.height for w in words)
    gap = 0.9 * h
    parsed = []
    for line in lines:
        label, groups = _suffix_groups(line, gap)
        parsed.append((line, label, groups))

    # --- note column (single parenthesised 1-2 digit groups sharing an x position)
    notes = [g for _, _, gs in parsed for g in gs if len(g.tokens) == 1 and NOTE_RE.match(g.tokens[0].text)]
    note_x = None
    if len(notes) >= 3:
        cl = max(_cluster([g.left for g in notes], 60), key=len)
        if len(cl) >= 3:
            note_x = (min(cl) - 60, max(cl) + 60)

    def is_note(g):
        return note_x and len(g.tokens) == 1 and NOTE_RE.match(g.tokens[0].text) and note_x[0] <= g.left <= note_x[1]

    # --- value columns from right edges of non-note, non-dash groups
    edges = [g.right for _, _, gs in parsed for g in gs if not is_note(g) and not g.is_dash]
    clusters = [c for c in _cluster(edges, 45) if len(c) >= min_col_rows]
    spans = []
    for c in clusters:
        members = [g for _, _, gs in parsed for g in gs if not g.is_dash and not is_note(g) and abs(g.right - statistics.mean(c)) <= 45]
        spans.append((min(g.left for g in members), max(g.right for g in members)))
    columns = sorted(spans, key=lambda s: s[1])
    centers = [statistics.mean(c) for c in sorted(clusters, key=statistics.mean)]

    rows: list[Row] = []
    for line, label_tokens, groups in parsed:
        y = statistics.mean(w.cy for w in line)
        label = " ".join(t.text for t in label_tokens)
        row = Row(page.page, y, "", None, {}, [g.text for g in groups])
        extra_label = []
        for g in groups:
            if is_note(g):
                row.note = g.tokens[0].text.strip("()")
                continue
            idx = None
            if columns:
                if len(g.tokens) == 1 and DEC_RE.match(g.tokens[0].text):      # EPS and similar decimals
                    d = [abs(g.cx - (l + r) / 2) for l, r in columns]
                    k = d.index(min(d))
                    idx = k if d[k] <= 160 else None
                elif g.is_dash:
                    for k, (l, r) in enumerate(columns):
                        if l - 40 <= g.cx <= r + 10:
                            idx = k
                else:
                    d = [abs(g.right - c) for c in centers]
                    k = d.index(min(d))
                    idx = k if d[k] <= 45 else None
            if idx is None:
                extra_label.append(g.text)
            else:
                row.values[idx] = (g.value(), g.conf)
        row.label = (label + " " + " ".join(extra_label)).strip()
        if MONTHS.search(row.label) or row.label.upper().startswith("EGP") or "statement of" in row.label.lower():
            row.header, row.values, row.note = True, {}, None
        rows.append(row)
    # a wrapped label: value-less line directly above a value line that has no label of its own
    merged: list[Row] = []
    for r in rows:
        if merged and r.values and not r.label and not merged[-1].values and not merged[-1].header \
                and r.y - merged[-1].y < 2.2 * h:
            r.label = merged.pop().label
        merged.append(r)
    return merged, columns
