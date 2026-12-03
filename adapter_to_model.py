"""Turns VERIFIED standardised statements into the yfinance-shaped DataFrames the existing
ratio / DCF / bank / scenario code reads (rows = line-item names, columns = period-end dates).

Rules: only verified, annual, EGP statements; one basis (consolidated or standalone) per
output - never mixed; a fiscal year is included only if income, balance and cash flow
statements all exist for it; nothing is estimated. Three subtotals are *derived by identity*
(EBITDA, Free Cash Flow, Total Debt) and are listed in the report so the UI can disclose them.
"""
from __future__ import annotations

import pandas as pd

from .schema import FIELD_BY_KEY, NEGATE_ON_EXPORT, UNITS
from .validate import parse_date, to_egp

EMPTY = pd.DataFrame()


def build_model_frames(statements: list[dict], basis: str | None = None):
    rep = dict(basis=None, bases_available=[], years=[], excluded=[], derived=[], units="EGP (converted from declared units)")
    usable = []
    for s in statements:
        if s.get("status") != "verified":
            continue
        if s.get("period_type") != "annual":
            rep["excluded"].append(f"{s['period_end']} {s['stmt_type']}: not an annual statement")
            continue
        if str(s.get("currency", "")).upper() != "EGP":
            rep["excluded"].append(f"{s['period_end']} {s['stmt_type']}: currency {s.get('currency')} (no FX conversion)")
            continue
        usable.append(s)

    by_basis: dict[str, dict[str, dict[str, dict]]] = {}
    for s in usable:
        by_basis.setdefault(s["consolidation"], {}).setdefault(s["period_end"], {})[s["stmt_type"]] = s

    def complete(b):
        return sorted(pe for pe, d in by_basis.get(b, {}).items() if {"income", "balance", "cashflow"} <= set(d))

    rep["bases_available"] = [b for b in ("consolidated", "standalone") if complete(b)]
    if not rep["bases_available"]:
        for b, per in by_basis.items():
            for pe, d in sorted(per.items()):
                miss = {"income", "balance", "cashflow"} - set(d)
                rep["excluded"].append(f"{pe} ({b}): missing verified {', '.join(sorted(miss))}")
        return EMPTY, EMPTY, EMPTY, rep
    if basis not in rep["bases_available"]:
        basis = max(rep["bases_available"], key=lambda b: (len(complete(b)), b == "consolidated"))
    rep["basis"] = basis
    for pe, d in sorted(by_basis[basis].items()):
        miss = {"income", "balance", "cashflow"} - set(d)
        if miss:
            rep["excluded"].append(f"{pe}: missing verified {', '.join(sorted(miss))}")

    rows = {"income": {}, "balance": {}, "cashflow": {}}
    derived_names: set[str] = set()
    for pe in complete(basis):
        ts = pd.Timestamp(parse_date(pe))
        rep["years"].append(pe)
        flat = {}
        for stype, s in by_basis[basis][pe].items():
            egp = to_egp(s)
            flat.update(egp)
            for k, val in egp.items():
                f = FIELD_BY_KEY[k]
                if f.yf_name:
                    rows[stype].setdefault(f.yf_name, {})[ts] = -val if k in NEGATE_ON_EXPORT else val
        if "operating_income" in flat and "depreciation_amortization" in flat:
            rows["income"].setdefault("EBITDA", {})[ts] = flat["operating_income"] + flat["depreciation_amortization"]
            derived_names.add("EBITDA = operating profit + depreciation & amortisation")
        if "cfo" in flat and "capex" in flat:
            rows["cashflow"].setdefault("Free Cash Flow", {})[ts] = flat["cfo"] - flat["capex"]
            derived_names.add("Free Cash Flow = operating cash flow - capex")
        if "short_term_debt" in flat and "long_term_debt" in flat:
            rows["balance"].setdefault("Total Debt", {})[ts] = flat["short_term_debt"] + flat["long_term_debt"]
            derived_names.add("Total Debt = short-term + long-term borrowings")
    rep["derived"] = sorted(derived_names)

    def frame(d):
        if not d:
            return EMPTY.copy()
        df = pd.DataFrame.from_dict(d, orient="index")
        return df[sorted(df.columns, reverse=True)]

    return frame(rows["income"]), frame(rows["balance"]), frame(rows["cashflow"]), rep
