"""Segment revenue table of an earnings release ("Revenue By Segment" / "صافي إيرادات القطاعات").

Rows are read as label + the numeric columns (percent-change columns are dropped). Integrity checks: segments must add up to
the Total row in every column, and - when the income-statement revenue is supplied - exactly one column must equal it, which
identifies the "current full year" column regardless of how the table is laid out.
"""
from __future__ import annotations

import re
import statistics
from dataclasses import dataclass, field

from .ocr import PageOCR, Word, page_count, read_page
from .statements import _page_text
from .tables import group_lines
from .textnorm import has_arabic, norm_arabic, normalize_text

TITLE_EN = re.compile(r"revenue\s+by\s+segment|segment\s+revenue", re.I)
TITLE_AR = [norm_arabic("صافي إيرادات القطاعات"), norm_arabic("إيرادات القطاعات")]
_TOTAL_AR = tuple(norm_arabic(x) for x in ("الإجمالي", "إجمالي", "المجموع", "مجموع"))


def _is_total(label: str) -> bool:
    n = norm_arabic(label)
    return label.lower().startswith("total") or any(n.startswith(x) for x in _TOTAL_AR)
NUM = re.compile(r"^-?\(?\d{1,3}(?:[.,]\d{3})+\)?$|^-?\(?\d+\)?$")
HEAD = re.compile(r"^(?:[1-4]Q\d{2}|FY\d{2,4}|H[12]\d{2}|9M\d{2})$", re.I)


@dataclass
class SegmentRevenue:
    page: int
    unit: str = "EGP mn"
    columns: list = field(default_factory=list)          # header names when readable, else generic
    columns_from_header: bool = False
    rows: dict = field(default_factory=dict)             # segment -> [value per column]
    total: list = field(default_factory=list)
    fy_current: int | None = None                        # index of the full-year column that equals reported revenue
    checks: list = field(default_factory=list)
    warnings: list = field(default_factory=list)


def _value(tok: str):
    t = normalize_text(tok).strip()
    if "%" in t or "٪" in t or not NUM.match(t):
        return None
    neg = t.startswith("-") or "(" in t or t.endswith(")")
    digits = re.sub(r"\D", "", t)
    return -float(digits) if neg else float(digits)


def find_segment_page(pdf: str, lang: str = "eng", cache_dir=None) -> tuple[int, PageOCR] | None:
    for p in range(1, page_count(pdf) + 1):
        pg = read_page(pdf, p, 300, lang, cache_dir=cache_dir)
        text = _page_text(pg)
        if TITLE_EN.search(text) or any(a in norm_arabic(text) for a in TITLE_AR):
            return p, pg
    return None


def has_segment_title(text: str) -> bool:
    return bool(TITLE_EN.search(text)) or any(a in norm_arabic(text) for a in TITLE_AR)


def extract_segment_revenue(pdf: str, *, lang: str = "eng", cache_dir=None, revenue_egp: float | None = None) -> SegmentRevenue | None:
    hit = find_segment_page(pdf, lang, cache_dir)
    if hit is None:
        return None
    return parse_segment_page(hit[1], hit[0], revenue_egp)


def parse_segment_page(pg: PageOCR, page: int, revenue_egp: float | None = None) -> SegmentRevenue | None:
    lines = group_lines(pg.words)
    h = statistics.median(w.height for w in pg.words)

    def text(ln, rtl=False):
        return " ".join(w.text for w in sorted(ln, key=lambda w: -w.left if rtl else w.left))

    start = next(i for i, ln in enumerate(lines) if TITLE_EN.search(text(ln)) or any(a in norm_arabic(text(ln, True)) for a in TITLE_AR))
    out = SegmentRevenue(page=page)
    SKIP = {"EGP", "mn", "مليون", "جنيه", "Change", "%", "٪", "تغيير", "-", "–", "—"}
    entries = []
    for ln in lines[start + 1:]:
        rtl = sum(has_arabic(w.text) for w in ln) > len(ln) / 2
        ordered = sorted(ln, key=lambda w: -w.left if rtl else w.left)
        pct_marks = [w for w in ordered if w.text in ("%", "٪")]
        def is_pct(w):                      # a number printed right next to a lone percent sign is a percent change
            return any(-8 <= (w.left - m.right) <= 45 or -8 <= (m.left - w.right) <= 45 for m in pct_marks)
        vals, label_words = [], []
        for w in ordered:
            v = _value(w.text)
            if v is not None and not is_pct(w):
                vals.append(v)
            elif v is None and w.text not in SKIP and not HEAD.match(w.text) and not re.fullmatch(r"-?\d+(?:[.,]\d+)?[%٪]?", normalize_text(w.text)):
                label_words.append(w.text)
        heads = [w.text.upper() for w in ordered if HEAD.match(w.text)]
        entries.append(dict(y=statistics.mean(w.cy for w in ln), label=" ".join(label_words).strip(), vals=vals, heads=heads,
                            raw=text(ln, rtl), rtl=rtl))
    # header: either "4Q25 4Q24 FY25 FY24" tokens, or (Arabic) years whose "Q4" / "full year" words sit on the line(s) above
    first_valued = min((en["y"] for en in entries if len(en["vals"]) >= 3 and not all(1990 <= y <= 2100 for y in en["vals"])), default=1e9)
    head_raw = norm_arabic(" ".join(en["raw"] for en in entries if en["y"] < first_valued))
    for en in entries:
        if en["heads"] and not en["vals"]:
            out.columns, out.columns_from_header = en["heads"], True
            break
        yrs = en["vals"]
        if len(yrs) >= 2 and all(1990 <= y <= 2100 for y in yrs) and en["y"] < first_valued:
            n_q = head_raw.count("الرابع")
            out.columns = [("4Q" if i < n_q else "FY") + f"{int(y) % 100:02d}" for i, y in enumerate(yrs)]
            out.columns_from_header = True
            en["vals"] = []                   # not a data row
            break
    valued = [en for en in entries if len(en["vals"]) >= 3]
    # a value-less label line (second line of a wrapped label) belongs to the nearest valued row
    for en in entries:
        if en["label"] and not en["vals"] and valued:
            near = min(valued, key=lambda v: abs(v["y"] - en["y"]))
            if abs(near["y"] - en["y"]) < 1.9 * h:
                near.setdefault("extra", []).append(en)
    for en in valued:
        parts = sorted([en] + en.get("extra", []), key=lambda x: x["y"])
        label = " ".join(x["label"] for x in parts if x["label"]).strip()
        if _is_total(label):
            out.total = en["vals"]
            break
        out.rows[label] = en["vals"]
    if not out.rows or not out.total:
        out.warnings.append("The segment table was found but could not be read completely.")
        return out
    n = len(out.total)
    out.rows = {k: v for k, v in out.rows.items() if len(v) == n} or out.rows
    if not out.columns_from_header or len(out.columns) != n:
        out.columns = [f"column {i + 1}" for i in range(n)]
        out.columns_from_header = False
        out.warnings.append("Column headings were not readable; columns are in printed order (percent-change columns removed).")
    for i in range(n):
        s = sum(v[i] for v in out.rows.values() if len(v) == n)
        out.checks.append({"check": f"segments sum to Total ({out.columns[i]})", "ok": abs(s - out.total[i]) <= 1.5,
                           "reported": out.total[i], "computed": s})
    if revenue_egp:
        mn = revenue_egp / 1e6
        match = [i for i, v in enumerate(out.total) if abs(v - mn) <= 1.0]
        if len(match) == 1:
            out.fy_current = match[0]
        else:
            out.warnings.append("No single column equals the income-statement revenue; confirm which column is the current full year.")
    return out
