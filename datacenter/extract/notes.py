"""Extractors for notes that feed the driver models: revenue breakdown, operating segments, single note values.

Every extractor returns its checks (sum-footing). Rows that cannot be read completely are reported as incomplete,
never filled in.
"""
from __future__ import annotations

import re
import statistics
from dataclasses import dataclass, field

from .ocr import PageOCR, ocr_page, page_count
from .statements import _page_text
from .tables import Row, parse_table


def find_pages(pages: dict[int, PageOCR], top_regex: str, body_regex: str | None = None, top_frac: float = 1.0) -> list[int]:
    out = []
    for n in sorted(pages):
        top = _page_text(pages[n], top_frac)
        if re.search(top_regex, top, re.I | re.M) and (body_regex is None or re.search(body_regex, _page_text(pages[n]), re.I)):
            out.append(n)
    return out


def read_rows(pdf: str, page: int, pages150: dict[int, PageOCR], cache_dir=None, dpi=300, lang="eng"):
    pg = ocr_page(pdf, page, dpi, lang, rotation=pages150[page].rotation, cache_dir=cache_dir)
    rows, cols = parse_table(pg)
    return pg, rows, cols


def first_row(rows: list[Row], regex: str, col: int = 0):
    for r in rows:
        if not r.header and col in r.values and re.search(regex, r.label, re.I):
            return r.values[col][0]
    return None


@dataclass
class RevenueNote:
    page: int
    products: list = field(default_factory=list)      # (label, current, previous)
    sales_revenue: tuple | None = None
    local: tuple | None = None
    export: tuple | None = None
    other_lines: list = field(default_factory=list)
    checks: list = field(default_factory=list)


def revenue_note(pdf: str, pages150: dict[int, PageOCR], cache_dir=None, lang="eng") -> RevenueNote | None:
    cands = find_pages(pages150, r"^\W*\d+\s*[-–]\s*revenue\s*$", r"sales\s+revenue|local|export")
    if not cands:
        return None
    n = cands[0]
    pg, rows, cols = read_rows(pdf, n, pages150, cache_dir, lang=lang)
    out = RevenueNote(page=n)
    vals = lambda r: tuple(r.values.get(c, (None, 0))[0] for c in (0, 1))
    state = "products"
    start = next((i for i, r in enumerate(rows) if re.match(r"^\W*\d+\s*[-–]\s*revenue", r.label, re.I)), 0)
    for r in rows[start:]:
        if r.header or not r.values:
            continue
        lab = r.label.strip()
        if re.fullmatch(r"sales\s+revenue", lab, re.I):
            out.sales_revenue, state = vals(r), "after"
        elif state == "products" and re.search(r"revenue|cost of sales|materials", lab, re.I) is None:
            out.products.append((lab, *vals(r)))
        elif re.fullmatch(r"local", lab, re.I):
            out.local = vals(r)
        elif re.fullmatch(r"export", lab, re.I):
            out.export = vals(r)
        elif state == "after" and not out.local:
            out.other_lines.append((lab, *vals(r)))
        if out.export and out.local:
            break
    for i, name in ((1, "current"), (2, "previous")):
        if out.sales_revenue and out.products:
            s = sum(p[i] or 0 for p in out.products)
            out.checks.append({"check": f"product lines sum to Sales Revenue ({name})", "ok": abs(s - out.sales_revenue[i - 1]) <= 2,
                               "reported": out.sales_revenue[i - 1], "computed": s})
        if out.sales_revenue and out.local and out.export:
            s = (out.local[i - 1] or 0) + (out.export[i - 1] or 0)
            out.checks.append({"check": f"local + export = Sales Revenue ({name})", "ok": abs(s - out.sales_revenue[i - 1]) <= 2,
                               "reported": out.sales_revenue[i - 1], "computed": s})
    return out


@dataclass
class SegmentTable:
    page: int
    columns: list = field(default_factory=list)          # segment names (last = total)
    rows: dict = field(default_factory=dict)             # label -> [value per column] (complete rows only)
    incomplete: list = field(default_factory=list)       # labels that could not be read in every column
    checks: list = field(default_factory=list)
    name_warnings: list = field(default_factory=list)


def segment_profit_table(pdf: str, pages150: dict[int, PageOCR], cache_dir=None, lang="eng") -> SegmentTable | None:
    cands = find_pages(pages150, r"operating segments\W+profit|second:.*segments", None, top_frac=0.45)
    if not cands:
        cands = [n for n, pg in pages150.items() if pg.rotation and re.search(r"operating segments", _page_text(pg), re.I)]
    if not cands:
        return None
    n = cands[0]
    pg, rows, cols = read_rows(pdf, n, pages150, cache_dir, lang=lang)
    if len(cols) < 3:
        return None
    out = SegmentTable(page=n)
    first = min(r.y for r in rows if r.values and not r.header)
    h = statistics.median(w.height for w in pg.words)
    names = []
    for l, r in cols:
        ws = [w for w in pg.words if first - 4.5 * h < w.cy < first - 0.2 * h and l - 70 <= w.left + w.width / 2 <= r + 30]
        ws.sort(key=lambda w: (round(w.cy / (1.2 * h)), w.left))
        names.append(" ".join(w.text for w in ws).strip())
    k = len(cols)
    unreadable = [i for i, nm in enumerate(names) if re.search(r"[|:;]", nm) or len(re.sub(r"[^A-Za-z]", "", nm)) < 6 or nm.lower().startswith("parr")]
    names = [nm if i not in unreadable else f"Column {i + 1} (name not readable - confirm)" for i, nm in enumerate(names)]
    out.columns = names
    out.name_warnings = [names[i] for i in unreadable]
    for r in rows:
        if r.header or not r.values:
            continue
        label = r.label.strip()[:40]
        if len(r.values) == k and all(v[0] is not None for v in r.values.values()):
            out.rows[label or f"(row {len(out.rows)+1})"] = [r.values[c][0] for c in range(k)]
        else:
            out.incomplete.append(label or "(unlabelled)")
    for label, v in out.rows.items():
        s = sum(v[:-1])
        out.checks.append({"check": f"segments sum to total: {label}", "ok": abs(s - v[-1]) <= 3, "reported": v[-1], "computed": s})
    return out
