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
    },
    "balance": {
        "cash and cash equivalents": ("cash", N), "trade and notes receivables": ("receivables", N),
        "trade receivables": ("receivables", N), "trade and other receivables": ("receivables", N), "accounts receivable": ("receivables", N),
        "inventories": ("inventory", N), "inventory": ("inventory", N), "total current assets": ("current_assets", N),
        "fixed assets": ("ppe_net", N), "property plant and equipment": ("ppe_net", N), "total assets": ("total_assets", N),
        "trade and notes payables": ("payables", N), "trade payables": ("payables", N), "trade and other payables": ("payables", N),
        "total current liabilities": ("current_liabilities", N), "total liabilities": ("total_liabilities", N),
        "total equity": ("total_equity", N),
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
    },
}


def norm(label: str) -> str:
    s = label.lower()
    s = re.sub(r"\(no\.?\s*\d\)", " ", s)          # '(No. 1)' prefixes in cash flow statements
    s = re.sub(r"\(\s*\d+\s*\)", " ", s)           # '(1) + (2) + (3)' and note references
    s = re.sub(r"[’‘'`\"]", "", s)                 # OCR often turns "Trade" into "T'rade"
    s = re.sub(r"[^a-z ]+", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def map_label(stmt_type: str, label: str):
    """Return (std_key, transform, how) or None."""
    table = MAPS[stmt_type]
    n = norm(label)
    if n in table:
        return (*table[n], "exact")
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
        return (*table[best[1]], f"fuzzy:{best[1]}")
    return None
