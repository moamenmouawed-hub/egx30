"""Generic driver-based corporate model (the Abu Qir workbook architecture, made profile-driven).

Per scenario and forecast year:
  drivers (macro + entity variables, after sensitivity shifts)
  -> segment volumes and revenues (formulas from the profile)
  -> cost lines -> EBIT -> capex / D&A -> financial income, associates, tax -> net income
  -> working capital, cash flow, balance sheet (with balance check)
  -> FCFF DCF at every year-end, fair value per share, probability weighting.

Nothing is estimated here: every number comes from the profile's constants / paths, and any
division by zero is reported in Result.warnings instead of being silently replaced.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from . import macro
from .expr import Prev, evaluate

SCENARIOS = ("bear", "base", "bull")


@dataclass
class Result:
    scenario: str
    years: list
    lines: dict = field(default_factory=dict)      # name -> [value per year]
    opening: dict = field(default_factory=dict)
    fv_year_end: list = field(default_factory=list)
    fv_today: float = 0.0
    warnings: list = field(default_factory=list)


def _path(profile, name, scen):
    own = profile.get("paths", {}).get(name)
    if own is not None:
        return own[scen]
    if name in macro.PATHS:
        return macro.PATHS[name][scen]
    raise KeyError(f"No path for driver '{name}' - supply it in the profile or macro layer.")


def _calibrate(profile):
    env = dict(profile["constants"])
    env["prev"] = Prev({})
    for name, src in profile.get("calibrations", []):
        env[name] = evaluate(src, env)
    return env


def run(profile: dict, scenario: str, shifts: dict | None = None) -> Result:
    shifts = shifts or {}
    years = profile["years"]
    n = len(years)
    base = _calibrate(profile)
    for k in profile.get("shift_keys", []):
        base[f"shift_{k}"] = float(shifts.get(k, 0.0))
    res = Result(scenario, years)
    L: dict[str, list] = {}
    warn = res.warnings

    def ev(src, env, label):
        try:
            return evaluate(src, env)
        except ZeroDivisionError:
            warn.append(f"{label}: division by zero")
            return 0.0

    opening = {"cash": base["open_cash"], "inventory": base["open_inventory"], "receivables": base["open_receivables"],
               "payables": base["open_payables"], "divpay": base["open_divpay"], "fixed": base["open_fixed"],
               "assoc_inv": base["open_assoc"], "equity": base["open_equity"], "debt": base.get("open_debt", 0.0),
               "fx": base["fx_open"], "capex": 0.0, "da": 0.0, "assoc": 0.0}
    res.opening = opening
    prev = dict(opening)

    for t in range(n):
        env = dict(base)
        env["prev"] = Prev(prev)
        # ---- drivers
        for name, d in profile["drivers"].items():
            v = _path(profile, name, scenario)[t]
            kind, key = d.get("shift", (None, None))
            sh = float(shifts.get(key, 0.0)) if key else 0.0
            if kind == "mult":
                v = v * (1 + sh)
            elif kind == "add":
                v = v + sh
            if d.get("lo") is not None:
                v = max(d["lo"], v)
            if d.get("hi") is not None:
                v = min(d["hi"], v)
            env[name] = v
        for name, src in profile.get("derived_drivers", []):
            env[name] = ev(src, env, name)
        cur = {k: env[k] for k in list(profile["drivers"]) + [x for x, _ in profile.get("derived_drivers", [])]}

        # ---- segments
        rev = 0.0
        for s in profile["segments"]:
            env[f"vol_{s['id']}"] = ev(s["volume"], env, f"vol_{s['id']}")
            cur[f"vol_{s['id']}"] = env[f"vol_{s['id']}"]
            env[f"rev_{s['id']}"] = ev(s["revenue"], env, f"rev_{s['id']}")
            cur[f"rev_{s['id']}"] = env[f"rev_{s['id']}"]
            rev += env[f"rev_{s['id']}"]
        env["revenue"] = cur["revenue"] = rev
        for name, src in profile.get("memo", []):
            env[name] = cur[name] = ev(src, env, name)

        # ---- costs and EBIT
        ebit, wc_base = rev, 0.0
        for c in profile["costs"]:
            v = ev(c["first"] if t == 0 and "first" in c else c["expr"], env, c["id"])
            env[c["id"]] = cur[c["id"]] = v
            ebit += c["sign"] * v
            if c.get("wc_base"):
                wc_base += v
        env["ebit"] = cur["ebit"] = ebit

        capex = max(base["capex_pct"] * rev, base["capex_floor"])
        da = base["da_first"] if t == 0 else prev["da"] + prev["capex"] / base["life"]
        tbill, fx = env["tbill"], env["fx"]
        int_inc = prev["cash"] * ((1 - base["usd_share"]) * tbill + base["usd_share"] * base["usd_yield"])
        int_exp = prev["debt"] * (tbill + base.get("debt_spread", 0.0))
        fx_gain = base["usd_share"] * prev["cash"] * (fx / prev["fx"] - 1)
        assoc = base["assoc_base"] if t == 0 else prev["assoc"] * (1 + base["assoc_growth"])
        tax = max(ebit + int_inc - int_exp + fx_gain, 0.0) * base["tax_rate"]
        ni = ebit + int_inc - int_exp + fx_gain + assoc - tax
        payout = env["payout"]
        div = max(ni, 0.0) * payout

        inv = wc_base * base["inv_days"] / 365
        rec = rev * base["rec_days"] / 365
        pay = wc_base * base["pay_days"] / 365
        d_nwc = (inv - prev["inventory"]) + (rec - prev["receivables"]) - (pay - prev["payables"])
        cfo = ni - assoc * (1 - base["assoc_div_payout"]) + da - d_nwc
        borrow = base.get("net_borrowing", 0.0)
        divpay = 0.0
        cff = -div - (prev["divpay"] - divpay) + borrow
        cash = prev["cash"] + cfo - capex + cff
        fixed = prev["fixed"] + capex - da
        assoc_inv = prev["assoc_inv"] + assoc * (1 - base["assoc_div_payout"])
        debt = prev["debt"] + borrow
        equity = prev["equity"] + ni - div
        assets = cash + inv + rec + fixed + assoc_inv + base["open_other"]
        liab_eq = pay + divpay + base["open_taxpay"] + base["open_provisions"] + debt + equity
        fcff = ebit * (1 - base["tax_rate"]) + da - capex - d_nwc

        beta = base["beta_used"]
        ke = tbill + beta * base["erp"] + base["addon"]
        wd = base.get("target_debt_weight", 0.0)
        kd = (tbill + base.get("debt_spread", 0.0)) * (1 - base["tax_rate"])
        disc = (1 - wd) * ke + wd * kd

        row = dict(ebitda=ebit + da, capex=capex, da=da, int_inc=int_inc, int_exp=int_exp, fx_gain=fx_gain, assoc=assoc,
                   tax=tax, ni=ni, div=div, inventory=inv, receivables=rec, payables=pay, d_nwc=d_nwc, cfo=cfo, cff=cff,
                   cash=cash, fixed=fixed, assoc_inv=assoc_inv, debt=debt, equity=equity, assets=assets,
                   liab_eq=liab_eq, balance_check=round(assets - liab_eq, 2), fcff=fcff, ke=ke, disc=disc,
                   fx=fx, divpay=divpay)
        cur.update(row)
        for k, v in cur.items():
            L.setdefault(k, []).append(v)
        prev = dict(cash=cash, inventory=inv, receivables=rec, payables=pay, divpay=divpay, fixed=fixed,
                    assoc_inv=assoc_inv, equity=equity, debt=debt, fx=fx, capex=capex, da=da, assoc=assoc,
                    **{c["id"]: cur[c["id"]] for c in profile["costs"]})

    # ---- valuation (value at each year-end; discount factors compound from 1 Jan of first year)
    df = []
    for t in range(n):
        df.append((df[-1] if df else 1.0) / (1 + L["disc"][t]))
    g = base[f"g_{scenario}"]
    last_disc = L["disc"][-1]
    tv = L["fcff"][-1] * (1 + g) / (last_disc - g) if last_disc > g else 0.0
    if last_disc <= g:
        warn.append("Terminal growth is not below the discount rate - terminal value set to 0.")
    fv = []
    for t in range(n):
        later = sum(L["fcff"][s] * df[s] for s in range(t + 1, n)) / df[t]
        pv_tv = tv * df[-1] / df[t]
        opval = later + pv_tv
        eqv = opval + L["cash"][t] + L["assoc_inv"][t] - base["open_provisions"] - L["divpay"][t] - L["debt"][t]
        L.setdefault("op_value", []).append(opval)
        L.setdefault("equity_value", []).append(eqv)
        fv.append(eqv / base["shares"])
    res.lines, res.fv_year_end = L, fv
    res.fv_today = fv[0] / (1 + L["disc"][0]) ** (base["days_to_ye"] / 365)
    return res


def run_all(profile: dict, shifts: dict | None = None) -> dict:
    out = {s: run(profile, s, shifts) for s in SCENARIOS}
    c = _calibrate(profile)
    p = [c["prob_bear"], c["prob_base"], c["prob_bull"]]
    if abs(sum(p) - 1) > 1e-4:
        raise ValueError("Scenario probabilities must sum to 100%.")
    n = len(profile["years"])
    out["weighted_today"] = sum(pi * out[s].fv_today for pi, s in zip(p, SCENARIOS))
    out["weighted_year_end"] = [sum(pi * out[s].fv_year_end[t] for pi, s in zip(p, SCENARIOS)) for t in range(n)]
    return out
