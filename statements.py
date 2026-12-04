"""Extract the three primary statements from a filing PDF (scanned or text-layer) into draft standardised statements.

Drafts are *proposals*: every item keeps its page, OCR confidence and how it was matched (table / rule / narrative),
and nothing is verified here. Sum-footing of the balance sheet is used to catch OCR digit errors.
"""
from __future__ import annotations

import re
import statistics
from dataclasses import dataclass, field
from datetime import date

from .labels_en import map_label
from .ocr import PageOCR, ocr_page, page_count
from .tables import Row, parse_table

TITLES = {"balance": "statement of financial position", "income": "statement of profit or loss",
          "cashflow": "statement of cash flows"}
MONTH = {m: i + 1 for i, m in enumerate(["january", "february", "march", "april", "may", "june", "july", "august",
                                           "september", "october", "november", "december"])}
MON_RE = "|".join(MONTH)
FLOW = {"income", "cashflow"}


@dataclass
class ExtractionResult:
    drafts: list = field(default_factory=list)       # dicts: stmt_type, column, period_end, period_start, period_type, items, ...
    unmapped: dict = field(default_factory=dict)     # stmt_type -> [(page, label, {col: value})]
    page_map: dict = field(default_factory=dict)
    period: dict | None = None
    checks: list = field(default_factory=list)       # footing/OCR integrity results
    warnings: list = field(default_factory=list)


def _page_text(pg: PageOCR, top_frac: float = 1.0) -> str:
    words = [w for w in pg.words if w.top <= pg.height * top_frac]
    lines: dict[int, list] = {}
    for w in sorted(words, key=lambda w: (round(w.cy / 20), w.left)):
        lines.setdefault(round(w.cy / 20), []).append(w.text)
    return "\n".join(" ".join(v) for _, v in sorted(lines.items()))


SIGNALS = {  # structural fallback when the (often underlined) title is not read by OCR
    "balance": (("total assets", "total equity and liabilities"),),
    "income": (("gross profit", "operating profit"), ("gross profit", "income tax")),
    "cashflow": (("operating activities", "investing activities", "financing activities"),),
}


def classify_pages(pages: dict[int, PageOCR]) -> dict[str, int]:
    found: dict[str, int] = {}
    for n in sorted(pages):                                   # pass 1: titles
        top = _page_text(pages[n], 0.25).lower()
        if "notes to the" in top:
            continue
        for st, title in TITLES.items():
            if st not in found and title in top:
                found[st] = n
    for st, sigs in SIGNALS.items():                          # pass 2: structure
        if st in found:
            continue
        for n in sorted(pages):
            top = _page_text(pages[n], 0.25).lower()
            body = _page_text(pages[n]).lower()
            if "notes to the" in top or "comprehensive income" in top or "changes in equity" in top:
                continue
            if any(all(s in body for s in group) for group in sigs):
                found[st] = n
                break
    return found


def detect_basis(pg: PageOCR) -> str | None:
    top = _page_text(pg, 0.25).lower()
    if "consolidated" in top:
        return "consolidated"
    if any(k in top for k in ("individual", "separate", "standalone")):
        return "standalone"
    return None


def _mk_date(y, m, d):
    try:
        return date(int(y), int(m), int(d))
    except ValueError:
        return None


def parse_header_date(text: str) -> date | None:
    t = text.lower().replace("ijuly", "1 july")
    m = re.search(rf"\b([0-3]?[0-9il])\s*({MON_RE})\s*,?\s*(\d{{4}})", t)
    if m:
        d = m.group(1).replace("i", "1").replace("l", "1")
        return _mk_date(m.group(3), MONTH[m.group(2)], d)
    m = re.search(rf"({MON_RE})\s+([0-3]?[0-9]),?\s+(\d{{4}})", t)
    if m:
        return _mk_date(m.group(3), MONTH[m.group(1)], m.group(2))
    return None


def detect_period(texts: dict[int, str]) -> dict | None:
    """Reporting period of the *current* statements, e.g. a six-month transition period."""
    pats = [
        re.compile(rf"(?:transitional period|period)\s+from\s+(\d{{1,2}})/(\d{{1,2}})/(\d{{4}})\s+(?:to|till|until)\s+(\d{{1,2}})/(\d{{1,2}})/(\d{{4}})", re.I),
        re.compile(rf"from\s+({MON_RE})\s+(\d{{1,2}})\s*,?\s*(?:till|to|until)\s+({MON_RE})\s+(\d{{1,2}})\s*,?\s*(\d{{4}})", re.I),
    ]
    for n in sorted(texts):
        flat = " ".join(texts[n].split())
        m = pats[0].search(flat)
        if m:
            d1, m1, y1, d2, m2, y2 = m.groups()
            s, e = _mk_date(y1, m1, d1), _mk_date(y2, m2, d2)
        else:
            m = pats[1].search(flat)
            if not m:
                continue
            mo1, d1, mo2, d2, y2 = m.groups()
            e = _mk_date(y2, MONTH[mo2.lower()], d2)
            y1 = int(y2) if MONTH[mo1.lower()] <= MONTH[mo2.lower()] else int(y2) - 1
            s = _mk_date(y1, MONTH[mo1.lower()], d1)
        if s and e and e > s:
            return {"start": s.isoformat(), "end": e.isoformat(), "page": n, "days": (e - s).days + 1}
    return None


def period_type_for_days(days: int) -> str | None:
    for name, lo, hi in (("annual", 350, 380), ("nine_month", 260, 285), ("semiannual", 170, 195), ("quarterly", 80, 100)):
        if lo <= days <= hi:
            return name
    return None


def _column_headers(page: PageOCR, rows: list[Row], columns: list[tuple]) -> list[date | None]:
    first = min((r.y for r in rows if r.values and not r.header), default=None)
    out = []
    for l, r in columns:
        ws = [w for w in page.words if (first is None or w.cy < first) and l - 140 <= w.left + w.width / 2 <= r + 40]
        ws.sort(key=lambda w: (round(w.cy / 25), w.left))
        out.append(parse_header_date(" ".join(w.text for w in ws)))
    return out


def foot_balance_sheet(rows: list[Row], ncols: int, tol: float = 2.0) -> list[dict]:
    """Subtotal footing: every 'Total ...' row must equal the sum of the rows since the previous total."""
    checks, acc, closed = [], [0.0] * ncols, []
    for r in rows:
        if r.header or not r.values or not r.label.lower().startswith("total"):
            if r.values and not r.header:
                for c in range(ncols):
                    acc[c] += r.values.get(c, (0.0, 0))[0] or 0.0
            continue
        name = r.label.lower().strip()
        for c in range(ncols):
            if c not in r.values:
                continue
            val = r.values[c][0]
            if name in ("total assets", "total liabilities"):
                exp = sum(v[c] for _, v in closed[-2:])
            elif name.startswith("total equity and liabilities"):
                exp = sum(v[c] for n, v in closed if n in ("total equity", "total liabilities"))
            else:
                exp = acc[c]
            checks.append({"label": r.label, "column": c, "reported": val, "computed": exp,
                           "ok": abs(val - exp) <= tol, "page": r.page})
        if name not in ("total assets", "total liabilities") and not name.startswith("total equity and liabilities"):
            closed.append((name, {c: r.values[c][0] for c in r.values}))
            acc = [0.0] * ncols
        elif name == "total liabilities":
            closed.append((name, {c: r.values[c][0] for c in r.values}))
    return checks


def _items_from_rows(stmt_type: str, rows: list[Row], col: int, page: int):
    items, unmapped, used = [], [], {}
    for r in rows:
        if r.header or col not in r.values:
            if r.values and not r.header:
                unmapped.append((page, r.label, {c: v for c, (v, _) in r.values.items()}))
            continue
        hit = map_label(stmt_type, r.label)
        value, conf = r.values[col]
        if hit is None:
            unmapped.append((page, r.label, {c: v for c, (v, _) in r.values.items()}))
            continue
        key, tf, how = hit
        if key in used:                      # second candidate for the same item: keep the first, show the other
            unmapped.append((page, r.label + "  [duplicate match for " + key + "]", {c: v for c, (v, _) in r.values.items()}))
            continue
        used[key] = True
        v = abs(value) if tf == "abs" else value
        items.append({"std_key": key, "label_original": r.label, "value": v, "page": page,
                      "method": "table" if how == "exact" else how, "ocr_conf": round(conf, 1)})
    return items, unmapped


def _apply_rules(stmt_type: str, items: list[dict], rows: list[Row], page: int, texts: dict[int, str]):
    have = {i["std_key"]: i for i in items}
    out = list(items)
    if stmt_type == "balance" and "total_equity" in have and "equity" not in have:
        if not any("non-controlling" in r.label.lower() or "minority" in r.label.lower() for r in rows):
            t = have["total_equity"]
            out.append({"std_key": "equity", "label_original": t["label_original"], "value": t["value"], "page": page,
                        "method": "rule", "note": "No minority-interest line in this statement, so equity attributable to the "
                                                   "parent is taken equal to total equity - confirm."})
    if stmt_type == "income" and "profit_for_period" in have and "net_income" not in have:
        if not any("attributable" in r.label.lower() or "non-controlling" in r.label.lower() for r in rows):
            t = have["profit_for_period"]
            out.append({"std_key": "net_income", "label_original": t["label_original"], "value": t["value"], "page": page,
                        "method": "rule", "note": "Individual statements show no minority interest, so profit attributable to "
                                                   "the parent is taken equal to profit for the period - confirm."})
    if stmt_type == "balance":
        for n, txt in sorted(texts.items()):
            flat = " ".join(txt.split())
            m = re.search(r"does not have any (loans|borrowings|debt)[^.]*\.", flat, re.I)
            if m:
                for key, lab in (("short_term_debt", "Short-term borrowings"), ("long_term_debt", "Long-term borrowings")):
                    if key not in have:
                        out.append({"std_key": key, "label_original": lab, "value": 0.0, "page": n, "method": "narrative",
                                    "note": f"Page {n} states: \"{m.group(0)[:140]}\" - proposed as 0, confirm."})
                break
    return out


def extract_statements(pdf: str, *, cache_dir: str | None = None, dpi_text: int = 150, dpi_table: int = 300,
                       lang: str = "eng", progress=None) -> ExtractionResult:
    res = ExtractionResult()
    n = page_count(pdf)
    pages: dict[int, PageOCR] = {}
    for p in range(1, n + 1):
        if progress:
            progress(p / (n + 4), f"Reading page {p}/{n}")
        pages[p] = ocr_page(pdf, p, dpi_text, lang, cache_dir=cache_dir)
    texts = {p: _page_text(pg) for p, pg in pages.items()}
    res.page_map = classify_pages(pages)
    res.period = detect_period(texts)
    if not res.page_map:
        res.warnings.append("No primary statement titles were found - check the document or run it manually.")
        return res
    if res.period is None:
        res.warnings.append("Reporting period start could not be read from the document; enter it manually.")

    tables = {}
    for i, (st, p) in enumerate(res.page_map.items()):
        if progress:
            progress((n + i + 1) / (n + 4), f"Reading {st} statement at high resolution")
        pg = ocr_page(pdf, p, dpi_table, lang, rotation=pages[p].rotation, cache_dir=cache_dir)
        rows, cols = parse_table(pg)
        tables[st] = (pg, rows, cols)

    for st, (pg, rows, cols) in tables.items():
        dates = _column_headers(pg, rows, cols)
        if st == "balance":
            res.checks += [dict(c, statement=st) for c in foot_balance_sheet(rows, len(cols))]
        for c in range(len(cols)):
            items, unm = _items_from_rows(st, rows, c, res.page_map[st])
            items = _apply_rules(st, items, rows, res.page_map[st], texts)
            if c == 0:
                res.unmapped[st] = unm
            pe = dates[c]
            ps, ptype = None, None
            if c == 0 and res.period and pe and pe.isoformat() == res.period["end"]:
                ps = res.period["start"] if st in FLOW else None
                ptype = period_type_for_days(res.period["days"])
            res.drafts.append(dict(stmt_type=st, column=c, current=(c == 0), page=res.page_map[st],
                                   consolidation=detect_basis(pg),
                                   period_end=pe.isoformat() if pe else None, period_start=ps, period_type=ptype,
                                   currency="EGP", unit="EGP", items=items))
    return res
