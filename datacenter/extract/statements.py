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
from .labels_ar import SIGNALS_AR, TITLES_AR
from .labels_en import SECTIONS, SUMMED, norm
from .ocr import PageOCR, Word, page_count, read_page
from .tables import Row, group_lines, parse_table
from .textnorm import has_arabic, norm_arabic, normalize_text

TITLES = {"balance": ["statement of financial position", "balance sheet"],
          "income": ["statement of profit or loss", "income statement", "statement of income"],
          "cashflow": ["statement of cash flows", "cash flow statement", "statement of cash flow"]}
MONTH = {m: i + 1 for i, m in enumerate(["january", "february", "march", "april", "may", "june", "july", "august",
                                           "september", "october", "november", "december"])}
MON_RE = "|".join(MONTH)
FLOW = {"income", "cashflow"}
STMT_TYPES_EN = {"balance": "balance sheet", "income": "income statement", "cashflow": "cash flow statement"}


@dataclass
class ExtractionResult:
    drafts: list = field(default_factory=list)       # dicts: stmt_type, column, period_end, period_start, period_type, items, ...
    unmapped: dict = field(default_factory=dict)     # stmt_type -> [(page, label, {col: value})]
    page_map: dict = field(default_factory=dict)
    period: dict | None = None
    checks: list = field(default_factory=list)       # footing/OCR integrity results
    warnings: list = field(default_factory=list)
    alternates: dict = field(default_factory=dict)   # stmt_type -> other pages that look like the same statement
    segments: object | None = None                   # SegmentRevenue from an earnings-release table, when the document has one


def _page_text(pg: PageOCR, top_frac: float = 1.0) -> str:
    """Page text, one line per visual line (adaptive line grouping; Arabic lines are read right to left)."""
    words = [w for w in pg.words if w.top <= pg.height * top_frac]
    out = []
    for ws in group_lines(words):
        rtl = sum(has_arabic(w.text) for w in ws) > len(ws) / 2
        out.append(" ".join(w.text for w in sorted(ws, key=lambda w: -w.left if rtl else w.left)))
    return "\n".join(out)


SIGNALS = {  # structural fallback when the (often underlined) title is not read by OCR
    "balance": (("total assets", "total equity and liabilities"), ("total assets", "total equity and total liabilities")),
    "income": (("gross profit", "operating profit"), ("gross profit", "income tax")),
    "cashflow": (("operating activities", "investing activities", "financing activities"),),
}


def classify_pages(pages: dict[int, PageOCR], alternates: dict | None = None) -> dict[str, int]:
    found: dict[str, int] = {}
    for n in sorted(pages):                                   # pass 1: titles (English, then Arabic)
        top = _page_text(pages[n], 0.25)
        low, ar = top.lower(), norm_arabic(top)
        if "notes to the" in low or "الايضاحات المتممه" in ar:
            continue
        for st, titles in TITLES.items():
            if any(x in low for x in titles) or any(a in ar for a in TITLES_AR[st]):
                if st not in found:
                    found[st] = n
                elif alternates is not None:
                    alternates.setdefault(st, []).append(n)
    for st in SIGNALS:                                        # pass 2: structure (title underlined / unread by OCR)
        if st in found:
            continue
        for n in sorted(pages):
            top = _page_text(pages[n], 0.25).lower()
            body, body_ar = _page_text(pages[n]).lower(), norm_arabic(_page_text(pages[n]))
            if "notes to the" in top or "comprehensive income" in top or "changes in equity" in top:
                continue
            if any(all(s in body for s in g) for g in SIGNALS[st]) or any(all(s in body_ar for s in g) for g in SIGNALS_AR[st]):
                found[st] = n
                break
    return found


def detect_basis(pg: PageOCR) -> str | None:
    raw = _page_text(pg, 0.25)
    top, ar = raw.lower(), norm_arabic(raw)
    if "consolidated" in top or any(k in ar for k in ("المجمعه", "الموحده", "مجمعه")):
        return "consolidated"
    if any(k in top for k in ("individual", "separate", "standalone")) or any(k in ar for k in ("المستقله", "المنفرده", "مستقله")):
        return "standalone"
    return None


def doc_basis(texts: dict[int, str]) -> str | None:
    """Consolidated/standalone from the whole document when the statement page itself does not say."""
    blob = " ".join(texts.values()).lower()
    ar = norm_arabic(" ".join(texts.values()))
    cons = blob.count("consolidated") + ar.count("المجمعه") + ar.count("الموحده")
    sep = sum(blob.count(k) for k in ("individual", "standalone", "separate financial")) + ar.count("المستقله")
    if cons and not sep:
        return "consolidated"
    if sep and not cons:
        return "standalone"
    return None


_YE = re.compile(r"\b31\s*(?:st)?\s*december\b|\bdecember\s*31\b|\b31\s*[/.-]\s*12\s*[/.-]\s*\d{2,4}|\b31\s*ديسمبر|\bديسمبر\s*31", re.I)
_FY = re.compile(r"\bFY\s*'?(\d{2,4})\b|السنة\s+المنتهية\s+(?:في\s+)?(\d{4})|year\s+ended\s+(?:in\s+)?(\d{4})", re.I)


def calendar_year_evidence(texts: dict[int, str]) -> bool:
    return bool(_YE.search(normalize_text(" ".join(texts.values()))))


def fy_year(header: str) -> int | None:
    m = _FY.search(normalize_text(header))
    if not m:
        return None
    y = int(next(g for g in m.groups() if g))
    return 2000 + y if y < 100 else y


def _has_segment_title(text: str) -> bool:
    from .segments import has_segment_title
    return has_segment_title(text)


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


def _column_header_lines(page: PageOCR, rows: list[Row], columns: list[tuple]) -> list[list[str]]:
    """Header text per value column, one string per header line (lines are never mixed together). A word belongs to the
    column whose centre is nearest, as long as it lies within one column width of it."""
    first = min((r.y for r in rows if r.values and not r.header), default=None)
    if not columns:
        return []
    h = statistics.median(w.height for w in page.words) if page.words else 30
    ws = [w for w in page.words if first is not None and first - 10 * h < w.cy < first - 0.2 * h]
    out: list[list[str]] = [[] for _ in columns]
    centres = [(l + r) / 2 for l, r in columns]
    for ln in group_lines(ws):
        per: dict[int, list[Word]] = {}
        for w in ln:
            k = min(range(len(columns)), key=lambda i: abs(w.left + w.width / 2 - centres[i]))
            width = columns[k][1] - columns[k][0]
            if abs(w.left + w.width / 2 - centres[k]) <= max(width, 200):
                per.setdefault(k, []).append(w)
        for k, lw in per.items():
            rtl = sum(has_arabic(w.text) for w in lw) > len(lw) / 2
            out[k].append(" ".join(w.text for w in sorted(lw, key=lambda w: -w.left if rtl else w.left)))
    return out


def _column_header_texts(page: PageOCR, rows: list[Row], columns: list[tuple]) -> list[str]:
    return [" ¦ ".join(lines) for lines in _column_header_lines(page, rows, columns)]


def _column_headers(page: PageOCR, rows: list[Row], columns: list[tuple]) -> list[date | None]:
    return [parse_header_date(t) for t in _column_header_texts(page, rows, columns)]


def _n(*words: str) -> tuple:
    return tuple(norm_arabic(w) for w in words)


_TOTALS_AR = [  # most specific first; every phrase goes through the same normalisation as the labels
    ("total equity and liabilities", _n("حقوق الملكية", "الالتزامات"), ("اجمالي", "مجموع")),
    ("total non-current assets", _n("غير المتداولة", "الأصول"), ("اجمالي", "مجموع")),
    ("total current assets", _n("الأصول المتداولة"), ("اجمالي", "مجموع")),
    ("total assets", _n("الأصول"), ("اجمالي", "مجموع")),
    ("total non-current liabilities", _n("غير المتداولة", "الالتزامات"), ("اجمالي", "مجموع")),
    ("total current liabilities", _n("الالتزامات المتداولة"), ("اجمالي", "مجموع")),
    ("total liabilities", _n("الالتزامات"), ("اجمالي", "مجموع")),
    ("total equity", _n("حقوق الملكية"), ("اجمالي", "مجموع")),
]
_NON_CURRENT = norm_arabic("غير المتداولة")


def canonical_total(label: str, headings: set | None = None) -> str | None:
    """'Total ...' row name in canonical English form (works for Arabic 'اجمالي ...' rows too); None if not a total.
    A row that repeats a section heading seen earlier ("Current assets" ... "Current assets 9,545,838,657") is that
    section's total, and 'Total equity attributable to owners' is a subtotal inside the equity section."""
    low = re.sub(r"\s+", " ", label.lower().strip())
    if low.startswith("total equity attributable") or low.startswith("equity attributable to owners"):
        return "subtotal:attributable"
    low = low.replace("total equity and total liabilities", "total equity and liabilities")
    if low.startswith("total"):
        return low
    if headings and norm(label) in headings and norm(label) in SECTIONS:
        return "total " + norm(label).replace("non current", "non-current")
    if has_arabic(label):
        n = norm_arabic(label)
        if norm_arabic("حقوق الملكية لمساهمي الشركة الأم") in n or (norm_arabic("حقوق الملكية") in n and norm_arabic("الشركة الأم") in n
                                                                      and "والالتزامات" not in n and norm_arabic("والالتزامات") not in n):
            return "subtotal:attributable"
        if n.split(" ")[0] in ("اجمالي", "مجموع"):
            for name, needles, _ in _TOTALS_AR:
                if all(x in n for x in needles) and (_NON_CURRENT in n) == (_NON_CURRENT in needles):
                    return name
        if headings and n in headings and n in _SEC_AR:
            return "total " + _SEC_AR[n].replace("non current", "non-current")
    return None


def _heading_key(label: str) -> str:
    return norm_arabic(label) if has_arabic(label) else norm(label)


def foot_balance_sheet(rows: list[Row], ncols: int, tol: float = 2.0) -> list[dict]:
    """Subtotal footing: every total row must equal the sum of the rows since the previous total."""
    checks, acc, closed, headings = [], [0.0] * ncols, [], set()
    for r in rows:
        if r.header:
            continue
        if not r.values:
            headings.add(_heading_key(r.label))
            continue
        name = canonical_total(r.label, headings)
        if name is None:
            for c in range(ncols):
                acc[c] += r.values.get(c, (0.0, 0))[0] or 0.0
            continue
        sub = name == "subtotal:attributable"
        composite = name in ("total assets", "total liabilities") or name.startswith("total equity and liabilities")
        for c in range(ncols):
            if c not in r.values:
                continue
            val = r.values[c][0]
            if name in ("total assets", "total liabilities"):
                exp = sum(v[c] for _, v in closed[-2:] if c in v)
            elif name.startswith("total equity and liabilities"):
                exp = sum(v[c] for n, v in closed if n in ("total equity", "total liabilities") and c in v)
            else:
                exp = acc[c]
            checks.append({"label": r.label, "column": c, "reported": val, "computed": exp,
                           "ok": abs(val - exp) <= tol, "page": r.page})
        if sub:
            continue                                     # equity continues (minority interest follows)
        if not composite:
            closed.append((name, {c: r.values[c][0] for c in r.values}))
            acc = [0.0] * ncols
        elif name == "total liabilities":
            closed.append((name, {c: r.values[c][0] for c in r.values}))
    return checks


_SEC_AR = {norm_arabic(k): v for k, v in {
    "الأصول غير المتداولة": "non current assets", "الاصول غير المتداولة": "non current assets",
    "الأصول المتداولة": "current assets", "الاصول المتداولة": "current assets", "حقوق الملكية": "equity",
    "الالتزامات غير المتداولة": "non current liabilities", "الالتزامات المتداولة": "current liabilities"}.items()}
# the same keys as a PDF text layer often delivers them (lam-alef ligature extracted reversed: "لا" -> "ال")
_SEC_AR.update({k.replace("لا", "ال"): v for k, v in list(_SEC_AR.items())})


def _section_of(label: str) -> str | None:
    n = _heading_key(label)
    return SECTIONS.get(n) or _SEC_AR.get(n)


def _items_from_rows(stmt_type: str, rows: list[Row], col: int, page):
    """Map the rows of one value column to standard items. Several printed lines can feed one item only for the
    SUMMED keys (e.g. current + deferred tax); the sum and its parts are disclosed in the item note."""
    unmapped, found, order, section = [], {}, [], None
    for r in rows:
        if r.header:
            continue
        if not r.values:
            section = _section_of(r.label) or section        # value-less line = section heading
            continue
        everything = {c: v for c, (v, _) in r.values.items()}
        if col not in r.values:
            unmapped.append((page, r.label, everything))
            continue
        hit = map_label(stmt_type, r.label, section)
        if hit is None:
            unmapped.append((page, r.label, everything))
            continue
        key, tf, how, note = hit
        value, conf = r.values[col]
        v = abs(value) if tf == "abs" else value
        if key in found:
            if key in SUMMED:
                found[key]["parts"].append((r.label, v)); found[key]["conf"] = min(found[key]["conf"], conf)
            else:                                            # second candidate for the same item: keep the first
                unmapped.append((page, r.label + "  [duplicate match for " + key + "]", everything))
            continue
        found[key] = {"parts": [(r.label, v)], "conf": conf, "how": how, "note": note}
        order.append(key)
    items = []
    for key in order:
        f = found[key]
        parts = f["parts"]
        item = {"std_key": key, "label_original": " + ".join(p[0] for p in parts), "value": sum(p[1] for p in parts),
                "page": page, "method": "table" if f["how"] in ("exact", "section", "prefix") else f["how"],
                "ocr_conf": round(f["conf"], 1)}
        notes = [f["note"]] if f["note"] else []
        if len(parts) > 1:
            item["method"] = "sum"
            notes.append("Sum of " + str(len(parts)) + " reported lines: " + "; ".join(f"{l} ({v:,.0f})" for l, v in parts) + ".")
        if notes:
            item["note"] = " ".join(notes)
        items.append(item)
    return items, unmapped


def _apply_rules(stmt_type: str, items: list[dict], rows: list[Row], page, texts: dict[int, str], col: int = 0):
    have = {i["std_key"]: i for i in items}
    out = list(items)
    if stmt_type == "cashflow" and "cfo" in have:
        # Some filings print "Net cash flows from operating activities" BEFORE income tax paid and show the after-tax
        # figure on an unlabelled line. The standard item is the after-tax figure.
        cfo_label = have["cfo"]["label_original"]
        ci = next((i for i, r in enumerate(rows) if r.label == cfo_label and col in r.values), None)
        ti = next((i for i, r in enumerate(rows) if (re.search(r"income tax(es)? paid|taxes? paid|tax paid", r.label, re.I) or "ضريبه دخل مسدده" in norm_arabic(r.label) or "ضرائب دخل مسدده" in norm_arabic(r.label))
                   and col in r.values), None)
        if ci is not None and ti is not None and ci < ti:
            cand = have["cfo"]["value"] - abs(rows[ti].values[col][0])
            nxt = next((r for r in rows[ti + 1: ti + 3] if not r.label.strip() and col in r.values), None)
            if nxt is not None and abs(nxt.values[col][0] - cand) <= 2:
                out = [i for i in out if i["std_key"] != "cfo"]
                out.append({"std_key": "cfo", "label_original": cfo_label + " less " + rows[ti].label, "value": nxt.values[col][0],
                            "page": page, "method": "rule", "ocr_conf": have["cfo"].get("ocr_conf", 100.0),
                            "note": "Operating cash flow AFTER income tax paid: the printed 'Net cash flows from operating activities' "
                                    f"({have['cfo']['value']:,.0f}) is before tax; this is the unlabelled subtotal under '{rows[ti].label}'."})
                have["cfo"] = out[-1]
    if stmt_type == "balance" and "total_equity" in have and "equity" not in have:
        if not any("non-controlling" in r.label.lower() or "minority" in r.label.lower() or "غير المسيطره" in norm_arabic(r.label)
                   or "حقوق الاقليه" in norm_arabic(r.label) for r in rows):
            t = have["total_equity"]
            out.append({"std_key": "equity", "label_original": t["label_original"], "value": t["value"], "page": page,
                        "method": "rule", "note": "No minority-interest line in this statement, so equity attributable to the "
                                                   "parent is taken equal to total equity - confirm."})
    if stmt_type == "income" and "profit_for_period" in have and "net_income" not in have:
        if not any("attributable" in r.label.lower() or "non-controlling" in r.label.lower() or "غير المسيطره" in norm_arabic(r.label)
                   or "حقوق الاقليه" in norm_arabic(r.label) for r in rows):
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
                       lang: str = "eng", progress=None, prefer_text: bool = True) -> ExtractionResult:
    """prefer_text=True reads embedded text where a page has it (fast, exact) and OCRs only pages without a text layer."""
    res = ExtractionResult()
    n = page_count(pdf)
    pages: dict[int, PageOCR] = {}
    for p in range(1, n + 1):
        if progress:
            progress(p / (n + 4), f"Reading page {p}/{n}")
        pages[p] = read_page(pdf, p, dpi_text, lang, cache_dir=cache_dir, prefer_text=prefer_text)
    texts = {p: _page_text(pg) for p, pg in pages.items()}
    res.page_map = classify_pages(pages, res.alternates)
    for st, alts in res.alternates.items():
        res.warnings.append(f"A second {STMT_TYPES_EN[st]} was found on page(s) {alts}; the extractor used page {res.page_map[st]}. "
                            "Check which version you need (for example 'excluding merger').")
    res.period = detect_period(texts)
    if not res.page_map:
        res.warnings.append("No primary statement titles were found - check the document or run it manually.")
        return res

    tables = {}
    for i, (st, p) in enumerate(res.page_map.items()):
        if progress:
            progress((n + i + 1) / (n + 4), f"Reading {st} statement at high resolution")
        pg = read_page(pdf, p, dpi_table, lang, rotation=pages[p].rotation, cache_dir=cache_dir, prefer_text=prefer_text)
        rows, cols = parse_table(pg)
        tables[st] = (pg, rows, cols)

    cal_year = calendar_year_evidence(texts)
    dbasis = doc_basis(texts)
    for st, (pg, rows, cols) in tables.items():
        hlines = _column_header_lines(pg, rows, cols)
        dates = [parse_header_date(" ".join(ls)) for ls in hlines]
        fy_years = [next((y for y in (fy_year(x) for x in ls) if y), None) for ls in hlines]
        if st == "balance":
            res.checks += [dict(c, statement=st) for c in foot_balance_sheet(rows, len(cols))]
        for c in range(len(cols)):
            items, unm = _items_from_rows(st, rows, c, res.page_map[st])
            items = _apply_rules(st, items, rows, res.page_map[st], texts, col=c)
            if c == 0:
                res.unmapped[st] = unm
            pe, src = dates[c], "column header date"
            ps, ptype = None, None
            if c == 0 and res.period and pe and pe.isoformat() == res.period["end"]:
                ps = res.period["start"] if st in FLOW else None
                ptype = period_type_for_days(res.period["days"])
                src = "period stated in the document"
            elif pe is None and fy_years[c] and cal_year:
                pe, src = date(fy_years[c], 12, 31), "FY header + a 31 December year-end stated in the document"
                ptype = "annual"
                ps = date(fy_years[c], 1, 1).isoformat() if st in FLOW else None
            basis = detect_basis(pg) or dbasis
            res.drafts.append(dict(stmt_type=st, column=c, current=(c == 0), page=res.page_map[st],
                                   consolidation=basis, period_source=src,
                                   period_end=pe.isoformat() if pe else None, period_start=ps, period_type=ptype,
                                   currency="EGP", unit="EGP", items=items))
    seg_page = next((n for n, txt in sorted(texts.items()) if _has_segment_title(txt)), None)
    if seg_page is not None:
        from .segments import parse_segment_page
        rev = next((i["value"] for d in res.drafts if d["current"] and d["stmt_type"] == "income" for i in d["items"]
                    if i["std_key"] == "revenue"), None)
        pg = read_page(pdf, seg_page, dpi_table, lang, rotation=pages[seg_page].rotation, cache_dir=cache_dir, prefer_text=prefer_text)
        seg = parse_segment_page(pg, seg_page, rev)
        if seg is not None and len(seg.rows) >= 2:
            res.segments = seg
    missing = [d["stmt_type"] for d in res.drafts if d["current"] and (not d["period_end"] or not d["period_type"]
                                                                          or (d["stmt_type"] in FLOW and not d["period_start"]))]
    if missing:
        res.warnings.append("The reporting period could not be read for: " + ", ".join(missing) + " - enter it manually.")
    return res
