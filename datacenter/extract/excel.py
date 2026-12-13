"""Extract the primary statements from an Excel filing (.xlsx / .xlsm) into the same draft structure as the PDF path.

Per sheet: statement type (sheet name, title text or structure) -> label column -> numeric columns -> period dates from the
header -> units ("in thousands") -> rows mapped with the same label maps and the same balance-sheet footing check.
Units are never scaled here: the draft declares them (EGP / thousands / millions) and every later step converts.
"""
from __future__ import annotations

import re
from datetime import date, datetime

import pandas as pd

from .statements import (FLOW, ExtractionResult, _apply_rules, _items_from_rows, foot_balance_sheet, period_type_for_days)
from .tables import Row
from .textnorm import has_arabic, norm_arabic, normalize_text

NAME_PATTERNS = {
    "balance": re.compile(r"financial position|balance sheet|المركز المالي|الميزانية", re.I),
    "income": re.compile(r"profit or loss|income statement|statement of income|statement of operations|الأرباح أو الخسائر|الارباح او الخسائر|قائمة الدخل", re.I),
    "cashflow": re.compile(r"cash ?flows?|التدفقات النقدية", re.I),
}
SIGNAL_LABELS = {"balance": ("total assets", "total liabilities"), "income": ("gross profit", "net profit"),
                 "cashflow": ("operating activities", "investing activities")}
UNIT_PATTERNS = [("thousands", re.compile(r"in thousands|thousands? of|\(000\)|'000|\b000s?\b|بالالف|بالألف|الف جنيه", re.I)),
                 ("millions", re.compile(r"in millions|millions? of|\bmillions?\b|بالمليون|مليون جنيه", re.I))]
PERIOD_WORDS = [("annual", re.compile(r"year ended|twelve months|12 months|for the year|عن السنة|عن العام", re.I)),
                ("nine_month", re.compile(r"nine months|9 months|تسعة أشهر", re.I)),
                ("semiannual", re.compile(r"six months|6 months|half[- ]year|ستة أشهر", re.I)),
                ("quarterly", re.compile(r"three months|3 months|quarter|ثلاثة أشهر", re.I))]


def _text(v) -> str:
    return "" if v is None else normalize_text(str(v)).strip()


def _is_num(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def _to_date(v):
    if isinstance(v, datetime):
        return v.date()
    if isinstance(v, date):
        return v
    s = _text(v)
    if not re.search(r"\d{4}|\d{2}[/.-]\d{2}", s) or len(s) > 40:
        return None
    ts = pd.to_datetime(s, dayfirst=True, errors="coerce")
    return None if pd.isna(ts) else ts.date()


def _grid(ws, max_rows=400, max_cols=40):
    return [[c for c in row] for row in ws.iter_rows(min_row=1, max_row=min(ws.max_row, max_rows),
                                                     max_col=min(ws.max_column, max_cols), values_only=True)]


def _classify(sheet_name: str, grid) -> str | None:
    head = " ".join(_text(c) for r in grid[:12] for c in r if c is not None)
    for st, pat in NAME_PATTERNS.items():
        if pat.search(sheet_name):
            return st
    for st, pat in NAME_PATTERNS.items():
        if pat.search(head):
            return st
    body = " ".join(_text(c).lower() for r in grid for c in r if isinstance(c, str))
    body_ar = norm_arabic(body) if has_arabic(body) else ""
    for st, needles in SIGNAL_LABELS.items():
        if all(n in body for n in needles):
            return st
    return None


def _units(head: str) -> str | None:
    for name, pat in UNIT_PATTERNS:
        if pat.search(head):
            return name
    return None


def _period_type(head: str) -> str | None:
    for name, pat in PERIOD_WORDS:
        if pat.search(head):
            return name
    return None


def _start_for(end: date, ptype: str) -> date | None:
    months = {"annual": 12, "nine_month": 9, "semiannual": 6, "quarterly": 3}.get(ptype)
    if not months:
        return None
    return (pd.Timestamp(end) - pd.DateOffset(months=months) + pd.Timedelta(days=1)).date()


def _parse_sheet(name: str, grid, sheet_index: int):
    nrows = len(grid)
    ncols = max((len(r) for r in grid), default=0)
    num_cols = [c for c in range(ncols) if sum(_is_num(r[c]) for r in grid if c < len(r)) >= 3]
    if not num_cols:
        return None
    text_count = {c: sum(isinstance(r[c], str) and not _is_num(r[c]) and len(_text(r[c])) > 2 for r in grid if c < len(r))
                  for c in range(ncols) if c not in num_cols}
    if not text_count:
        return None
    label_col = max(text_count, key=text_count.get)
    first_num_row = min(i for i, r in enumerate(grid) if any(c < len(r) and _is_num(r[c]) for c in num_cols))
    head_rows = grid[:first_num_row]
    head_text = " ".join(_text(c) for r in head_rows for c in r if c is not None)
    # drop the note-reference column (header says Note / small integers only)
    value_cols = []
    for c in num_cols:
        header = " ".join(_text(r[c]) for r in head_rows if c < len(r) and r[c] is not None).lower()
        vals = [r[c] for r in grid[first_num_row:] if c < len(r) and _is_num(r[c])]
        if re.search(r"\bnote|إيضاح|ايضاح", header) or (vals and max(abs(v) for v in vals) <= 60 and all(float(v).is_integer() for v in vals)
                                                          and not re.search(r"20\d\d|19\d\d", header)):
            continue
        value_cols.append(c)
    if not value_cols:
        return None
    dates = []
    for c in value_cols:
        d = None
        for r in reversed(head_rows):
            if c < len(r) and r[c] is not None:
                d = _to_date(r[c]) or d
                if d:
                    break
        dates.append(d)
    rows = []
    for i, r in enumerate(grid[first_num_row:], start=first_num_row):
        label = _text(r[label_col]) if label_col < len(r) else ""
        values = {}
        for k, c in enumerate(value_cols):
            v = r[c] if c < len(r) else None
            if _is_num(v):
                values[k] = (float(v), 100.0)
            elif isinstance(v, str) and v.strip() in ("-", "–", "—"):
                values[k] = (0.0, 100.0)
        rows.append(Row(sheet_index, float(i), label, None, values, [], header=False))
    return dict(rows=rows, dates=dates, head=head_text, ncols=len(value_cols))


def extract_excel(path: str, progress=None) -> ExtractionResult:
    from openpyxl import load_workbook
    res = ExtractionResult()
    wb = load_workbook(path, data_only=True)
    parsed: dict[str, dict] = {}
    for idx, ws in enumerate(wb.worksheets):
        if progress:
            progress((idx + 1) / (len(wb.worksheets) + 1), f"Reading sheet {ws.title}")
        grid = _grid(ws)
        st = _classify(ws.title, grid)
        if st is None or st in parsed:
            continue
        p = _parse_sheet(ws.title, grid, idx)
        if p is None:
            res.warnings.append(f"Sheet '{ws.title}' looks like a {st} statement but no numeric table was found.")
            continue
        p["sheet"] = ws.title
        parsed[st] = p
        res.page_map[st] = ws.title
    if not parsed:
        res.warnings.append("No balance sheet, income statement or cash flow sheet was recognised in this workbook.")
        return res

    ptype = next((_period_type(p["head"]) for st, p in parsed.items() if st in FLOW and _period_type(p["head"])), None)
    for st, p in parsed.items():
        head = p["head"]
        unit = _units(head)
        if unit is None:
            res.warnings.append(f"{p['sheet']}: units are not stated in the sheet header - assumed EGP; confirm.")
        currency = "EGP"
        if re.search(r"\bUSD\b|US\$|دولار", head) and not re.search(r"\bEGP\b|\bLE\b|جنيه", head):
            currency = "USD"
            res.warnings.append(f"{p['sheet']}: header suggests USD - the model uses EGP only.")
        basis = None
        hl, ha = head.lower(), norm_arabic(head)
        if "consolidated" in hl or any(k in ha for k in ("المجمعه", "الموحده")):
            basis = "consolidated"
        elif any(k in hl for k in ("separate", "standalone", "individual")) or any(k in ha for k in ("المستقله", "المنفرده")):
            basis = "standalone"
        dates = p["dates"]
        known = [d for d in dates if d]
        current = dates.index(max(known)) if known else 0
        sheet_ptype = _period_type(head) or ptype
        rows = p["rows"]
        if st == "balance":
            res.checks += [dict(c, statement=st) for c in foot_balance_sheet(rows, p["ncols"])]
        for c in range(p["ncols"]):
            items, unm = _items_from_rows(st, rows, c, p["sheet"])
            items = _apply_rules(st, items, rows, p["sheet"], {})
            if c == current:
                res.unmapped[st] = unm
            pe = dates[c]
            start = _start_for(pe, sheet_ptype) if (pe and st in FLOW and c == current and sheet_ptype) else None
            res.drafts.append(dict(stmt_type=st, column=c, current=(c == current), page=p["sheet"], consolidation=basis,
                                   period_end=pe.isoformat() if pe else None, period_start=start.isoformat() if start else None,
                                   period_type=sheet_ptype, currency=currency, unit=unit or "EGP", items=items))
        if not any(dates):
            res.warnings.append(f"{p['sheet']}: no period dates found in the column headers - enter the period manually.")
    cur_ends = {d["period_end"] for d in res.drafts if d["current"] and d["period_end"]}
    if len(cur_ends) > 1:
        res.warnings.append(f"The sheets disagree on the current period end ({sorted(cur_ends)}).")
    return res
