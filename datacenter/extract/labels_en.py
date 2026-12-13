"""English label -> standard line item. Arabic labels are added in the same structure (labels_ar.py, next stage).

Matching is exact on normalised text first, then fuzzy (difflib, cutoff 0.88) to absorb OCR slips such as
'carnings'. Unmatched rows are returned to the reviewer; nothing is guessed.
Transform 'abs' converts costs/outflows printed as negatives into the schema's positive magnitudes.
"""
from __future__ import annotations

import difflib
import re

A = "abs"
N = "as_is"

MAPS: dict[str, dict[str, tuple[str, str]]] = {
    "income": {
        "operating revenue": ("revenue", N), "revenue": ("revenue", N), "revenues": ("revenue", N), "net sales": ("revenue", N),
        "sales": ("revenue", N), "cost of sales": ("cogs", A), "cost of revenue": ("cogs", A), "cost of goods sold": ("cogs", A),
        "gross profit": ("gross_profit", N), "operating profit": ("operating_income", N),
        "profit from operations": ("operating_income", N), "operating income": ("operating_income", N),
        "finance cost": ("interest_expense", A), "finance costs": ("interest_expense", A), "interest expense": ("interest_expense", A),
        "net profit for the period before income tax": ("pretax_income", N), "net profit for the year before income tax": ("pretax_income", N),
        "profit before tax": ("pretax_income", N), "profit before income tax": ("pretax_income", N),
        "income tax expense": ("tax_expense", A), "income tax": ("tax_expense", A),
        "net profit for the period": ("profit_for_period", N), "net profit for the year": ("profit_for_period", N),
        "profit for the period": ("profit_for_period", N), "profit for the year": ("profit_for_period", N),
        "earnings per share": ("eps", N), "basic earnings per share": ("eps", N),
        "results from operating activities": ("operating_income", N), "operating profit loss": ("operating_income", N),
        "net finance cost": ("interest_expense", A), "net finance costs": ("interest_expense", A),
        "net profit for the period after tax": ("profit_for_period", N), "net profit for the year after tax": ("profit_for_period", N),
        "owners of the company": ("net_income", N), "owners of the parent": ("net_income", N),
        "equity holders of the parent": ("net_income", N),
        "current income tax": ("tax_expense", A), "deferred tax": ("tax_expense", A), "defferd tax": ("tax_expense", A),
        "income tax expense current": ("tax_expense", A),
    },
    "balance": {
        "cash and cash equivalents": ("cash", N), "trade and notes receivables": ("receivables", N),
        "trade receivables": ("receivables", N), "trade and other receivables": ("receivables", N), "accounts receivable": ("receivables", N),
        "inventories": ("inventory", N), "inventory": ("inventory", N), "total current assets": ("current_assets", N),
        "fixed assets": ("ppe_net", N), "property plant and equipment": ("ppe_net", N), "total assets": ("total_assets", N),
        "trade and notes payables": ("payables", N), "trade payables": ("payables", N), "trade and other payables": ("payables", N),
        "total current liabilities": ("current_liabilities", N), "total liabilities": ("total_liabilities", N),
        "total equity": ("total_equity", N),
        "current assets": ("current_assets", N), "current liabilities": ("current_liabilities", N),
        "total equity attributable to owners of the company": ("equity", N), "total equity attributable to owners of the parent": ("equity", N),
        "equity attributable to owners of the company": ("equity", N), "equity attributable to equity holders of the parent": ("equity", N),
        "creditors and other credit balances": ("payables", N), "trade and other payables": ("payables", N),
        "short term loans": ("short_term_debt", N), "short term borrowings": ("short_term_debt", N),
        "short term loans and borrowings": ("short_term_debt", N), "current portion of long term loans": ("short_term_debt", N),
        "long term loans": ("long_term_debt", N), "long term borrowings": ("long_term_debt", N),
        "long term loans and borrowings": ("long_term_debt", N),
    },
    "cashflow": {
        "net cash flows from operating activities": ("cfo", N), "net cash provided from operating activities": ("cfo", N),
        "net cash from operating activities": ("cfo", N),
        "net cash provided from investing activities": ("cfi", N), "net cash flows from investing activities": ("cfi", N),
        "net cash from investing activities": ("cfi", N), "net cash used in investing activities": ("cfi", N),
        "net cash provided from financing activities": ("cff", N), "net cash flows from financing activities": ("cff", N),
        "net cash from financing activities": ("cff", N), "net cash used in financing activities": ("cff", N),
        "net change in cash and cash equivalents": ("net_change_cash", N),
        "effect of changes in foreign exchange rates": ("fx_effect", N), "effect of exchange rate changes": ("fx_effect", N),
        "cash and cash equivalent at the end of the year": ("cash_end", N), "cash and cash equivalents at the end of the year": ("cash_end", N),
        "cash and cash equivalents at the end of the period": ("cash_end", N),
        "depreciation of fixed assets and amortization of intangible assets": ("depreciation_amortization", N),
        "depreciation and amortization": ("depreciation_amortization", N),
        "payments for acquisition of fixed assets and assets under construction": ("capex", A),
        "purchase of fixed assets": ("capex", A), "payments for acquisition of fixed assets": ("capex", A),
        "dividends paid to shareholders": ("dividends_paid", A), "dividends paid": ("dividends_paid", A),
        "net cash flows used in investing activities": ("cfi", N), "net cash flows used in financing activities": ("cff", N),
        "net cash flows from operating activities after tax": ("cfo", N),
        "change in cash cash equivalents during the year": ("net_change_cash", N),
        "change in cash cash equivalents during the period": ("net_change_cash", N),
        "net change in cash and cash equivalents during the year": ("net_change_cash", N),
        "foreign currency exchange": ("fx_effect", N), "foreign currency exchange differences on cash": ("fx_effect", N),
        "cash cash equivalents at december": ("cash_end", N), "cash cash equivalents at the end of the year": ("cash_end", N),
        "ppe depreciation": ("depreciation_amortization", N), "depreciation of ppe": ("depreciation_amortization", N),
        "acquisition of ppe projects under construction": ("capex", A), "acquisition of ppe": ("capex", A),
    },
}


# Rows that mean different things in different sections of the balance sheet (e.g. "Loans" under current vs non-current
# liabilities). Key: (normalised label, section).
CONTEXT: dict[str, dict[tuple[str, str], tuple[str, str]]] = {
    "balance": {
        ("loans", "non current liabilities"): ("long_term_debt", N),
        ("loans", "current liabilities"): ("short_term_debt", N),
        ("bank credit facilities", "current liabilities"): ("short_term_debt", N),
        ("credit facilities", "current liabilities"): ("short_term_debt", N),
        ("bank overdraft", "current liabilities"): ("short_term_debt", N),
    },
}
# Items that legitimately span several printed lines; the lines are summed and the sum is disclosed in the item note.
SUMMED = {"short_term_debt", "long_term_debt", "tax_expense"}
# Mapping caveats shown to the reviewer.
NOTES = {
    "net finance cost": "Net finance cost (finance income netted off) - not gross interest expense. Confirm.",
    "ppe depreciation": "PPE depreciation only; amortisation lines (biological assets, right-of-use) are not included. Confirm.",
}
# prefix rules: a label that STARTS with these words maps to the item (long labels with trailing units, e.g. EPS)
PREFIX = {"income": [("earnings per share", "eps"), ("earning per share", "eps"), ("basic earnings per share", "eps")]}
SECTIONS = {"non current assets": "non current assets", "current assets": "current assets", "equity": "equity",
            "non current liabilities": "non current liabilities", "current liabilities": "current liabilities"}


def norm(label: str) -> str:
    s = label.lower()
    s = re.sub(r"\(no\.?\s*\d\)", " ", s)          # '(No. 1)' prefixes in cash flow statements
    s = re.sub(r"\(\s*\d+\s*\)", " ", s)           # '(1) + (2) + (3)' and note references
    s = re.sub(r"[’‘'`\"]", "", s)                 # OCR often turns "Trade" into "T'rade"
    s = re.sub(r"[^a-z ]+", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def map_label(stmt_type: str, label: str, section: str | None = None):
    """Return (std_key, transform, how, note|None) or None.  `section` is the balance-sheet section the row sits in."""
    from .textnorm import has_arabic
    if has_arabic(label):
        from .labels_ar import map_label_ar
        return map_label_ar(stmt_type, label, section)
    table = MAPS[stmt_type]
    n = norm(label)
    ctx = CONTEXT.get(stmt_type, {}).get((n, section or ""))
    if ctx:
        return (*ctx, "section", None)
    if n in table:
        return (*table[n], "exact", NOTES.get(n))
    for prefix, key in PREFIX.get(stmt_type, []):
        if n.startswith(prefix):
            return (key, N, "prefix", None)
    # fuzzy: same number of words and every word a near-match (typo level). A dropped or swapped word such as
    # "non-" in "total non-current assets" must never match "total current assets".
    wa = n.split()
    best = None
    for k in table:
        wb = k.split()
        if len(wa) == len(wb) and all(x == y or difflib.SequenceMatcher(None, x, y).ratio() >= 0.8 for x, y in zip(wa, wb)):
            score = difflib.SequenceMatcher(None, n, k).ratio()
            if best is None or score > best[0]:
                best = (score, k)
    if best:
        return (*table[best[1]], f"fuzzy:{best[1]}", NOTES.get(best[1]))
    return None
