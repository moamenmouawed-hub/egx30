"""Validation of standardised statements. Pure functions, no I/O.

Each issue is {"severity": "error"|"warning", "code": str, "message": str}.
Any *error* blocks the "verified" status. Warnings are shown to the reviewer.
"""
from __future__ import annotations

import math
from datetime import date, datetime

from .schema import (FIELD_BY_KEY, NON_NEGATIVE, PERIOD_DAYS, PERIOD_TYPES, STMT_TYPES, UNITS,
                     CONSOLIDATION, fields_for, required_keys)


def issue(sev: str, code: str, msg: str) -> dict:
    return {"severity": sev, "code": code, "message": msg}


def parse_date(v) -> date | None:
    if isinstance(v, datetime):
        return v.date()
    if isinstance(v, date):
        return v
    try:
        return datetime.strptime(str(v)[:10], "%Y-%m-%d").date()
    except (ValueError, TypeError):
        return None


def values(stmt: dict) -> dict[str, float]:
    """std_key -> value (in the statement's declared unit), only non-missing."""
    out = {}
    for it in stmt.get("items", []):
        v = it.get("value")
        if v is not None and not (isinstance(v, float) and math.isnan(v)):
            out[it["std_key"]] = float(v)
    return out


def to_egp(stmt: dict) -> dict[str, float]:
    f = UNITS.get(stmt.get("unit"), 1.0)
    return {k: v * f for k, v in values(stmt).items()}


def _tol(*refs: float) -> float:
    """Rounding tolerance in the declared unit: 5 units + 0.001% of magnitude."""
    return 5.0 + 1e-5 * max([abs(r) for r in refs] + [0.0])


def close(a: float, b: float) -> bool:
    return abs(a - b) <= _tol(a, b)


def validate(stmt: dict, kind: str, siblings: list[dict] | None = None, today: date | None = None) -> list[dict]:
    today = today or date.today()
    out: list[dict] = []
    st_type = stmt.get("stmt_type")
    v = values(stmt)

    # ---- source traceability
    if not stmt.get("source_doc_id"):
        out.append(issue("error", "SRC001", "No source document is linked. Upload the filing and link it."))

    # ---- structure
    if st_type not in STMT_TYPES:
        out.append(issue("error", "STR001", f"Unknown statement type '{st_type}'."))
        return out
    if stmt.get("period_type") not in PERIOD_TYPES:
        out.append(issue("error", "STR002", "Unknown period type."))
    if stmt.get("consolidation") not in CONSOLIDATION:
        out.append(issue("error", "STR003", "Consolidated / standalone basis must be set."))
    if stmt.get("unit") not in UNITS:
        out.append(issue("error", "UNIT001", "Units must be EGP, thousands or millions."))
    cur = str(stmt.get("currency", "")).upper()
    if len(cur) != 3:
        out.append(issue("error", "UNIT002", "Reporting currency must be a 3-letter code (e.g. EGP)."))
    elif cur != "EGP":
        out.append(issue("warning", "UNIT003", f"Currency is {cur}. The model uses EGP only, so this statement "
                                                "will be excluded from model inputs (no FX conversion is applied)."))
    seen, dups = set(), set()
    for it in stmt.get("items", []):
        k = it.get("std_key")
        if k not in FIELD_BY_KEY:
            out.append(issue("error", "STR004", f"Unknown line item key '{k}'."))
        if k in seen:
            dups.add(k)
        seen.add(k)
        x = it.get("value")
        if x is not None and (isinstance(x, float) and not math.isfinite(x)):
            out.append(issue("error", "VAL001", f"Non-finite value for {k}."))
    for k in sorted(dups):
        out.append(issue("error", "DUP001", f"Line item '{k}' appears more than once."))

    # ---- period validation
    pe, ps = parse_date(stmt.get("period_end")), parse_date(stmt.get("period_start"))
    if pe is None:
        out.append(issue("error", "PER001", "Period end date is missing or invalid."))
    elif pe > today:
        out.append(issue("error", "PER004", "Period end date is in the future."))
    if st_type in ("income", "cashflow"):
        if ps is None:
            out.append(issue("error", "PER002", "Period start date is required for income and cash flow statements."))
        elif pe is not None:
            days = (pe - ps).days + 1
            lo, hi = PERIOD_DAYS.get(stmt.get("period_type"), (0, 10**6))
            if not lo <= days <= hi:
                out.append(issue("error", "PER003",
                                 f"Period covers {days} days, which does not match "
                                 f"'{PERIOD_TYPES.get(stmt.get('period_type'))}' ({lo}-{hi} days)."))
    elif ps is not None:
        out.append(issue("warning", "PER005", "Balance sheets are point-in-time; period start is ignored."))

    # ---- missing values
    for k in required_keys(st_type, kind):
        if k not in v:
            out.append(issue("error", "MISS001", f"Missing required item: {FIELD_BY_KEY[k].label}."
                             + (f" ({FIELD_BY_KEY[k].hint})" if FIELD_BY_KEY[k].hint else "")))
    keyset = {f.key for f in fields_for(st_type, kind)}
    for k in v:
        if k in FIELD_BY_KEY and k not in keyset:
            out.append(issue("warning", "STR005", f"'{k}' does not apply to a {kind} {STMT_TYPES[st_type].lower()}."))

    # ---- sign / sanity
    for k, x in v.items():
        if k in NON_NEGATIVE and x < 0:
            out.append(issue("error", "SIGN001", f"{FIELD_BY_KEY[k].label} is negative. Enter expenses, outflows "
                                                  "and asset/liability balances as positive numbers."))
    if v.get("total_assets", 1) <= 0:
        out.append(issue("error", "SAN001", "Total assets must be greater than zero."))
    if "revenue" in v and v["revenue"] <= 0:
        out.append(issue("warning", "SAN002", "Revenue is zero or negative - check the figure."))

    # ---- identities
    def both(*ks):
        return all(k in v for k in ks)

    if st_type == "balance":
        if both("total_assets", "total_liabilities", "total_equity"):
            if not close(v["total_assets"], v["total_liabilities"] + v["total_equity"]):
                d = v["total_assets"] - v["total_liabilities"] - v["total_equity"]
                out.append(issue("error", "BS001", f"Balance sheet does not balance: assets - (liabilities + equity) = {d:,.0f}."))
        if both("current_assets", "total_assets") and v["current_assets"] > v["total_assets"] + _tol(v["total_assets"]):
            out.append(issue("error", "BS002", "Current assets exceed total assets."))
        if both("current_liabilities", "total_liabilities") and v["current_liabilities"] > v["total_liabilities"] + _tol(v["total_liabilities"]):
            out.append(issue("error", "BS003", "Current liabilities exceed total liabilities."))
        if both("short_term_debt", "long_term_debt", "total_liabilities") and \
                v["short_term_debt"] + v["long_term_debt"] > v["total_liabilities"] + _tol(v["total_liabilities"]):
            out.append(issue("error", "BS004", "Borrowings exceed total liabilities."))
        if both("equity", "total_equity") and abs(v["equity"]) > abs(v["total_equity"]) * 1.5 + _tol(v["total_equity"]):
            out.append(issue("warning", "BS005", "Parent equity is much larger than total equity - check minority interest."))
    if st_type == "income":
        if both("revenue", "cogs", "gross_profit") and not close(v["gross_profit"], v["revenue"] - v["cogs"]):
            out.append(issue("error", "IS001", "Gross profit does not equal revenue minus cost of sales."))
        if both("pretax_income", "tax_expense", "profit_for_period") and \
                not close(v["profit_for_period"], v["pretax_income"] - v["tax_expense"]):
            out.append(issue("error", "IS002", "Profit for the period does not equal profit before tax minus tax."))
        if both("net_income", "profit_for_period") and v["net_income"] * v["profit_for_period"] < 0:
            out.append(issue("warning", "IS003", "Profit attributable to parent and total profit have opposite signs."))
        if both("interest_income", "interest_expense", "net_interest_income") and \
                not close(v["net_interest_income"], v["interest_income"] - v["interest_expense"]):
            out.append(issue("warning", "IS004", "Net interest income differs from interest income minus interest expense."))
        if both("operating_income", "revenue") and abs(v["operating_income"]) > abs(v["revenue"]) * 1.0 + _tol(v["revenue"]):
            out.append(issue("warning", "IS005", "Operating profit is larger than revenue - check units/signs."))
    if st_type == "cashflow":
        if both("cfo", "cfi", "cff", "net_change_cash"):
            before_fx = v["cfo"] + v["cfi"] + v["cff"]
            with_fx = before_fx + v.get("fx_effect", 0.0)
            # filings differ: the net-change line is either before or after the exchange-rate effect
            if not (close(before_fx, v["net_change_cash"]) or close(with_fx, v["net_change_cash"])):
                hint = "" if "fx_effect" in v else " If the filing has an exchange-rate effect line, enter it."
                out.append(issue("error", "CF001", "Operating + investing + financing cash flows"
                                 f" ({before_fx:,.0f}) do not equal the net change in cash ({v['net_change_cash']:,.0f})." + hint))

    # ---- cross-statement (only when the sibling statements exist)
    for sib in siblings or []:
        if sib.get("stmt_type") == st_type or sib.get("id") == stmt.get("id"):
            continue
        a, b = to_egp(stmt), to_egp(sib)
        pair = {st_type, sib.get("stmt_type")}
        if pair == {"balance", "cashflow"}:
            cash_bs = a.get("cash") if st_type == "balance" else b.get("cash")
            cash_cf = a.get("cash_end") if st_type == "cashflow" else b.get("cash_end")
            if cash_bs is not None and cash_cf is not None and abs(cash_bs - cash_cf) > 0.01 * max(abs(cash_bs), abs(cash_cf), 1):
                out.append(issue("warning", "XS001", "Cash at end of the cash flow statement differs from balance-sheet cash "
                                 f"({cash_cf:,.0f} vs {cash_bs:,.0f}). Definitions (overdrafts, restricted cash) may explain this."))
    return out


def errors(issues: list[dict]) -> list[dict]:
    return [i for i in issues if i["severity"] == "error"]
