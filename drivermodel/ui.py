"""Streamlit tab: driver-based model for calibrated entities; driver catalog + data checklist for the rest."""
from __future__ import annotations

import pandas as pd
import streamlit as st

from .catalog import entity, variable_status
from .engine import SCENARIOS, run_all
from .profiles import PROFILES

SC_LABEL = {"bear": "Bear", "base": "Base", "bull": "Bull"}


@st.cache_data(show_spinner=False)
def _run(ticker: str, shifts_key: tuple):
    return run_all(PROFILES[ticker], dict(shifts_key))


def render_driver_model(sym: str, name: str, is_bank: bool, verified_years: list[str] | None = None):
    st.markdown(f"### 🧮 Driver model · {name}")
    cat = entity(sym)
    prof = PROFILES.get(sym)
    if cat:
        st.caption(f"{cat['sector']} · method: {cat['archetype_text']}")
    if prof is None:
        _uncalibrated(sym, cat, verified_years or [])
        return
    _calibrated(sym, prof)


def _uncalibrated(sym, cat, verified_years):
    st.warning("No fair value is shown for this entity yet. Its driver profile is not calibrated, and the model never "
               "fills inputs with guesses. The structure below is what will be calibrated.")
    if cat is None:
        st.info("This entity is not in the driver catalog.")
        return
    st.markdown("**Revenue segmentation (confirm against the latest annual-report segment note)**")
    st.dataframe(pd.DataFrame({"Segment": cat["segments"]}), hide_index=True)
    hist = cat.get("reported_history")
    if hist:
        import pandas as pd_
        st.markdown(f"**Reported segment revenue ({hist['unit']})**")
        df = pd_.DataFrame(hist["segments"], index=hist["periods"]).T
        df.loc["Total"] = hist["total"]
        if len(hist["periods"]) == 2:
            df["Growth"] = (df[hist["periods"][1]] / df[hist["periods"][0]] - 1).map(lambda x: f"{x:+.0%}")
        st.dataframe(df)
        st.caption("Source: " + hist["source"] + ". These are facts from the filing; the forecast drivers below are still to be set.")
    st.markdown("**Economic variables that drive it**")
    st.dataframe(pd.DataFrame([{"Variable": lbl, "Enters the model through": how, "Status": variable_status(k)}
                               for k, lbl, how in cat["variables"]]), hide_index=True)
    st.markdown("**Needed before calibration**")
    st.markdown(
        f"- {'✅' if verified_years else '⬜'} Verified statements in the Data Center "
        f"({len(verified_years)} verified year(s))\n"
        "- ⬜ Segment revenue and volumes from the filing's segment note\n"
        "- ⬜ Sourced Bear/Base/Bull paths for each 'input needed' variable above\n"
        "- ⬜ Cost structure and working-capital days from the statements\n"
        "- ⬜ A calibration check against the latest reported period")


def _calibrated(sym, prof):
    specs = prof.get("shift_specs", {})
    shifts = {}
    with st.expander("Sensitivity shifts (applied on top of every scenario)"):
        for k, s in specs.items():
            shifts[k] = st.slider(s["label"] + (" - 0.05 = 5%" if s.get("pct") else ""), s["lo"], s["hi"], 0.0, s["step"],
                                  format="%.2f", key=f"dm_{sym}_{k}")
    res = _run(sym, tuple(sorted(shifts.items())))
    c = prof["constants"]
    price = c["price"]
    m1, m2, m3 = st.columns(3)
    m1.metric("Probability-weighted value", f"{res['weighted_today']:.2f} EGP")
    m2.metric("Share price (input)", f"{price:.2f} EGP")
    m3.metric("Upside / (downside)", f"{res['weighted_today'] / price - 1:+.1%}")
    st.caption(f"Share price {price} EGP is an input in the profile - refresh it before relying on the upside figure.")
    st.dataframe(pd.DataFrame({
        "Scenario": [SC_LABEL[s] for s in SCENARIOS],
        "Probability": [f"{c['prob_' + s]:.0%}" for s in SCENARIOS],
        "Fair value today (EGP)": [round(res[s].fv_today, 2) for s in SCENARIOS],
    }), hide_index=True)
    yrs = [f"{y}E" for y in prof["years"]]
    st.markdown("**Fair value per share at each year-end (EGP)**")
    fv = pd.DataFrame({SC_LABEL[s]: res[s].fv_year_end for s in SCENARIOS} | {"Probability-weighted": res["weighted_year_end"]}, index=yrs)
    st.dataframe(fv.round(2))

    sc = st.radio("Scenario detail", list(SCENARIOS), format_func=SC_LABEL.get, horizontal=True, key=f"dm_sc_{sym}")
    r = res[sc]
    st.markdown("**Revenue by segment (EGP m)**")
    seg = pd.DataFrame({s["label"]: r.lines[f"rev_{s['id']}"] for s in prof["segments"]}, index=yrs)
    st.bar_chart(seg)
    st.dataframe(seg.round(0).assign(Total=seg.sum(axis=1).round(0)))
    st.markdown("**Volumes**")
    st.dataframe(pd.DataFrame({s["label"]: r.lines[f"vol_{s['id']}"] for s in prof["segments"]}, index=yrs).round(1))
    st.markdown("**Economic drivers used (after shifts)**")
    drv = {d["label"]: r.lines[k] for k, d in prof["drivers"].items()}
    st.dataframe(pd.DataFrame(drv, index=yrs).T.round(3))
    st.markdown("**Income, cash flow and valuation lines (EGP m)**")
    keys = [("revenue", "Revenue"), ("ebitda", "EBITDA"), ("ni", "Net income"), ("capex", "Capex"), ("fcff", "Free cash flow to firm"),
            ("cash", "Cash and financial assets"), ("equity", "Equity"), ("ke", "Discount rate")]
    st.dataframe(pd.DataFrame({lbl: r.lines[k] for k, lbl in keys}, index=yrs).T.round(3))
    if any(abs(x) > 0.01 for x in r.lines["balance_check"]):
        st.error("Balance sheet does not balance in at least one year.")
    else:
        st.caption("Balance sheet balances in every forecast year.")
    for w in r.warnings:
        st.warning(w)
    with st.expander("Inputs and their sources"):
        src = prof.get("sources", {})
        st.dataframe(pd.DataFrame([{"Input": k, "Value": v, "Source / basis": src.get(k, "")} for k, v in c.items()]), hide_index=True)
