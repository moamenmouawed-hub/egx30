"""
EGX 30 Financial Analysis & Modelling App
Run:  pip install streamlit yfinance pandas numpy plotly openpyxl
      streamlit run egx30_app.py
PDFs: the legacy tab 1 still reads statements/<TICKER>/ (temporary on Streamlit Cloud);
      permanent filings now live in the Data Center tab (see datacenter/ and README_DATACENTER.md).

Tab 4 follows the classic assumptions-driven modelling workflow:
  assumptions (by year, by scenario) -> 3 statements -> FCFF -> DCF -> scenario analysis & sensitivities
Banks use a driver-based earnings model valued with residual income.
"""
import base64
import io
from pathlib import Path

import numpy as np
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st
import yfinance as yf

from datacenter import official_frames, render_data_center  # Data Center (official statements)
from drivermodel.ui import render_driver_model  # ABUK-style segmented driver model

st.set_page_config(page_title="EGX 30 Analyzer", layout="wide")

# Verify against the current official EGX 30 list; composition changes.
EGX30 = {
    "COMI.CA": "Commercial International Bank", "HRHO.CA": "EFG Holding",
    "TMGH.CA": "Talaat Moustafa Group", "SWDY.CA": "Elsewedy Electric",
    "EAST.CA": "Eastern Company", "ETEL.CA": "Telecom Egypt",
    "ABUK.CA": "Abu Qir Fertilizers", "ORWE.CA": "Oriental Weavers",
    "EFIH.CA": "e-finance", "PHDC.CA": "Palm Hills",
    "ESRS.CA": "Ezz Steel", "FWRY.CA": "Fawry",
    "MFPC.CA": "MOPCO", "SKPC.CA": "Sidi Kerir Petrochemicals",
    "JUFO.CA": "Juhayna", "CLHO.CA": "Cleopatra Hospital",
    "AMOC.CA": "Alexandria Mineral Oils", "ORAS.CA": "Orascom Construction",
    "EKHO.CA": "Ezz Aldekhela", "HELI.CA": "Heliopolis Housing",
    "CCAP.CA": "Qalaa Holdings", "EMFD.CA": "Emaar Misr",
    "ADIB.CA": "Abu Dhabi Islamic Bank Egypt", "ISPH.CA": "Ibnsina Pharma",
    "TALM.CA": "Taaleem Management", "OCDI.CA": "SODIC",
}
BANKS = {"COMI.CA", "ADIB.CA"}
SCN = ["Bear", "Base", "Bull"]
COLORS = {"Bear": "#c0392b", "Base": "#2980b9", "Bull": "#27ae60"}


# ----------------------------------------------------------------- data
@st.cache_data(ttl=3600, show_spinner="Fetching data...")
def load(sym):
    t = yf.Ticker(sym)
    return t.financials, t.balance_sheet, t.cashflow, t.info, t.history(period="5y")


def row(df, *names):
    """First matching line item, as a Series indexed by year."""
    for n in names:
        if n in df.index:
            s = df.loc[n].dropna()
            s.index = pd.to_datetime(s.index).year
            return s.sort_index()
    return pd.Series(dtype=float)


def last(s, default=0.0):
    return float(s.iloc[-1]) if len(s) else default


def ratios(inc, bs, cf):
    rev = row(inc, "Total Revenue")
    ni = row(inc, "Net Income", "Net Income Common Stockholders")
    gp = row(inc, "Gross Profit")
    op = row(inc, "Operating Income")
    ebitda = row(inc, "EBITDA")
    eq = row(bs, "Stockholders Equity", "Common Stock Equity")
    ta = row(bs, "Total Assets")
    debt = row(bs, "Total Debt")
    ca = row(bs, "Current Assets")
    cl = row(bs, "Current Liabilities")
    fcf = row(cf, "Free Cash Flow")
    d = pd.DataFrame({
        "Revenue": rev, "Net income": ni, "EBITDA": ebitda, "FCF": fcf,
        "Gross margin %": gp / rev * 100, "Operating margin %": op / rev * 100,
        "Net margin %": ni / rev * 100, "ROE %": ni / eq * 100,
        "ROA %": ni / ta * 100, "Debt/Equity": debt / eq,
        "Current ratio": ca / cl, "Revenue growth %": rev.pct_change() * 100,
        "Net income growth %": ni.pct_change() * 100,
    })
    return d.sort_index()


# ------------------------------------------------- corporate 3-statement model
DRV = ["Revenue growth %", "Gross margin %", "Opex % revenue (ex D&A)", "D&A % revenue",
       "Capex % revenue", "DSO (days)", "DIO (days)", "DPO (days)", "Tax rate %",
       "Interest rate on debt %", "Net debt change %", "Payout ratio %"]


def corp_base(inc, bs, cf, rev_s):
    rev = last(rev_s)
    gp = last(row(inc, "Gross Profit"), rev * 0.3)
    ebit = last(row(inc, "Operating Income", "EBIT"))
    da = abs(last(row(cf, "Depreciation And Amortization", "Depreciation Amortization Depletion")))
    cogs = max(rev - gp, 1.0)
    opex = max(gp - (ebit + da), 0.0)
    capex = abs(last(row(cf, "Capital Expenditure"), da * 1.1))
    debt = last(row(bs, "Total Debt"))
    interest = abs(last(row(inc, "Interest Expense")))
    ni = last(row(inc, "Net Income", "Net Income Common Stockholders"))
    div = abs(last(row(cf, "Cash Dividends Paid")))
    b = dict(
        rev=rev, cogs=cogs, ebitda=gp - opex,
        ar=last(row(bs, "Accounts Receivable", "Receivables")),
        inv=last(row(bs, "Inventory")),
        ap=last(row(bs, "Accounts Payable", "Payables")),
        ppe=last(row(bs, "Net PPE")),
        cash=last(row(bs, "Cash And Cash Equivalents", "Cash Cash Equivalents And Short Term Investments")),
        debt=debt, eq=last(row(bs, "Stockholders Equity", "Common Stock Equity")),
    )
    b["other"] = b["eq"] + b["debt"] - b["cash"] - b["ar"] - b["inv"] - b["ppe"] + b["ap"]
    cagr = (rev_s.iloc[-1] / rev_s.iloc[0]) ** (1 / (len(rev_s) - 1)) - 1 if len(rev_s) > 1 and rev_s.iloc[0] > 0 and rev_s.iloc[-1] > 0 else 0.12
    b.update(
        g0=float(np.clip(cagr, 0.02, 0.35)), gm=gp / rev, ox=opex / rev, da=da / rev,
        cx=max(capex / rev, da / rev), dso=b["ar"] / rev * 365, dio=b["inv"] / cogs * 365,
        dpo=b["ap"] / cogs * 365, tax=0.225,
        ir=float(np.clip(interest / debt, 0.05, 0.40)) if debt > 0 and interest > 0 else 0.18,
        pay=float(np.clip(div / ni, 0, 0.9)) if ni > 0 and div > 0 else 0.30,
    )
    return b


def corp_defaults(b, yrs):
    n = len(yrs)
    fade = lambda a, z: list(np.linspace(a, z, n))
    cases = {"Bear": (-5, -2, 1, 5), "Base": (0, 0, 0, 0), "Bull": (5, 1, -0.5, -3)}
    out = {}
    for name, (dg, dgm, dox, dd) in cases.items():
        g0 = b["g0"] * 100
        rows = {
            DRV[0]: [x + dg for x in fade(g0, g0 * 0.6)],
            DRV[1]: [b["gm"] * 100 + dgm] * n,
            DRV[2]: [b["ox"] * 100 + dox] * n,
            DRV[3]: [b["da"] * 100] * n,
            DRV[4]: [b["cx"] * 100] * n,
            DRV[5]: [max(b["dso"] + dd, 0)] * n,
            DRV[6]: [max(b["dio"] + dd, 0)] * n,
            DRV[7]: [max(b["dpo"] - dd, 0)] * n,
            DRV[8]: [b["tax"] * 100] * n,
            DRV[9]: [b["ir"] * 100] * n,
            DRV[10]: [0.0] * n,
            DRV[11]: [b["pay"] * 100] * n,
        }
        out[name] = pd.DataFrame(rows, index=yrs).T.round(2)
    return out


def corp_model(b, A):
    p = {k: b[k] for k in ["rev", "cogs", "ar", "inv", "ap", "ppe", "cash", "debt", "eq"]}
    IS, BS, CF, RAT, fcffs, ebitdas = {}, {}, {}, {}, [], []
    for y in A.columns:
        a = A[y]
        rev = p["rev"] * (1 + a[DRV[0]] / 100)
        gp = rev * a[DRV[1]] / 100
        cogs = rev - gp
        opex = rev * a[DRV[2]] / 100
        ebitda = gp - opex
        da = rev * a[DRV[3]] / 100
        ebit = ebitda - da
        intr = p["debt"] * a[DRV[9]] / 100
        ebt = ebit - intr
        tax = max(ebt, 0) * a[DRV[8]] / 100
        ni = ebt - tax
        div = max(ni, 0) * a[DRV[11]] / 100
        capex = rev * a[DRV[4]] / 100
        ar, inv, ap = rev * a[DRV[5]] / 365, cogs * a[DRV[6]] / 365, cogs * a[DRV[7]] / 365
        dnwc = (ar - p["ar"]) + (inv - p["inv"]) - (ap - p["ap"])
        debt = p["debt"] * (1 + a[DRV[10]] / 100)
        cfo, cfi, cff = ni + da - dnwc, -capex, (debt - p["debt"]) - div
        cash = p["cash"] + cfo + cfi + cff
        ppe = p["ppe"] + capex - da
        eq = p["eq"] + ni - div
        fcff = ebit * (1 - a[DRV[8]] / 100) + da - capex - dnwc
        IS[y] = {"Revenue": rev, "COGS": -cogs, "Gross profit": gp, "Opex (ex D&A)": -opex,
                 "EBITDA": ebitda, "D&A": -da, "EBIT": ebit, "Interest": -intr,
                 "Profit before tax": ebt, "Tax": -tax, "Net income": ni}
        BS[y] = {"Cash": cash, "Receivables": ar, "Inventory": inv, "Net PPE": ppe,
                 "Other net assets": b["other"], "Total assets": cash + ar + inv + ppe + b["other"],
                 "Payables": ap, "Debt": debt, "Equity": eq, "Total liabilities & equity": ap + debt + eq,
                 "Balance check": (cash + ar + inv + ppe + b["other"]) - (ap + debt + eq)}
        CF[y] = {"Net income": ni, "D&A": da, "Change in NWC": -dnwc, "Operating cash flow": cfo,
                 "Capex": -capex, "Investing cash flow": cfi, "Net borrowing": debt - p["debt"],
                 "Dividends": -div, "Financing cash flow": cff, "Net change in cash": cfo + cfi + cff,
                 "FCFF": fcff}
        RAT[y] = {"Revenue growth %": a[DRV[0]], "EBITDA margin %": ebitda / rev * 100,
                  "EBIT margin %": ebit / rev * 100, "Net margin %": ni / rev * 100,
                  "ROE %": ni / p["eq"] * 100 if p["eq"] > 0 else np.nan,
                  "Net debt / EBITDA": (debt - cash) / ebitda if ebitda > 0 else np.nan}
        fcffs.append(fcff)
        ebitdas.append(ebitda)
        p = dict(rev=rev, cogs=cogs, ar=ar, inv=inv, ap=ap, ppe=ppe, cash=cash, debt=debt, eq=eq)
    return dict(IS=pd.DataFrame(IS), BS=pd.DataFrame(BS), CF=pd.DataFrame(CF), RAT=pd.DataFrame(RAT),
                fcff=np.array(fcffs), ebitda=np.array(ebitdas))


def corp_value(m, wacc, tg, mult, net_debt, shares, mid):
    f = m["fcff"]
    n = len(f)
    shift = 0.5 if mid else 0.0
    t = np.arange(1, n + 1) - shift
    pv = float((f / (1 + wacc) ** t).sum())
    out = dict(pv_fcff=pv)
    if wacc > tg:
        tv = f[-1] * (1 + tg) / (wacc - tg)
        ev = pv + tv / (1 + wacc) ** (n - shift)
        out.update(ev_g=ev, pv_tv_g=tv / (1 + wacc) ** (n - shift), fv_g=(ev - net_debt) / shares)
    else:
        out.update(ev_g=np.nan, pv_tv_g=np.nan, fv_g=np.nan)
    ev_m = pv + m["ebitda"][-1] * mult / (1 + wacc) ** n
    out.update(ev_m=ev_m, fv_m=(ev_m - net_debt) / shares)
    return out


# ------------------------------------------------------ bank earnings model
BDRV = ["Asset growth %", "NIM (% avg assets)", "Fee & other income (% avg assets)",
        "Cost-to-income %", "Cost of risk (% loans)", "Loans / assets %", "Tax rate %", "Payout ratio %"]


def bank_base(inc, bs, ta_s):
    ta = last(ta_s)
    eq = last(row(bs, "Stockholders Equity", "Common Stock Equity"))
    rev = last(row(inc, "Total Revenue"))
    nii = last(row(inc, "Net Interest Income"), 0.0)
    opex = abs(last(row(inc, "Operating Expense", "Total Expenses")))
    prov = abs(last(row(inc, "Provision For Doubtful Accounts", "Credit Losses Provision")))
    lr = 0.35
    cagr = (ta_s.iloc[-1] / ta_s.iloc[0]) ** (1 / (len(ta_s) - 1)) - 1 if len(ta_s) > 1 and ta_s.iloc[0] > 0 else 0.20
    return dict(
        ta=ta, eq=eq, g0=float(np.clip(cagr, 0.05, 0.35)),
        nim=nii / ta if nii > 0 else 0.04,
        fee=(rev - nii) / ta if nii > 0 and rev > nii else 0.01,
        ci=opex / rev if rev > 0 and 0.1 < opex / rev < 0.8 else 0.30,
        cor=prov / (lr * ta) if prov > 0 else 0.01, lr=lr, tax=0.28,
        pay=0.30,
    )


def bank_defaults(b, yrs):
    n = len(yrs)
    cases = {"Bear": (-6, -0.4, -0.2, 4, 0.5), "Base": (0, 0, 0, 0, 0), "Bull": (5, 0.3, 0.1, -3, -0.2)}
    out = {}
    for name, (dg, dnim, dfee, dci, dcor) in cases.items():
        g0 = b["g0"] * 100
        rows = {
            BDRV[0]: [x + dg for x in np.linspace(g0, g0 * 0.7, n)],
            BDRV[1]: [b["nim"] * 100 + dnim] * n,
            BDRV[2]: [b["fee"] * 100 + dfee] * n,
            BDRV[3]: [b["ci"] * 100 + dci] * n,
            BDRV[4]: [max(b["cor"] * 100 + dcor, 0)] * n,
            BDRV[5]: [b["lr"] * 100] * n,
            BDRV[6]: [b["tax"] * 100] * n,
            BDRV[7]: [b["pay"] * 100] * n,
        }
        out[name] = pd.DataFrame(rows, index=yrs).T.round(2)
    return out


def bank_model(b, A):
    ta_p, eq_p = b["ta"], b["eq"]
    ST, RT, nis, eqo = {}, {}, [], []
    for y in A.columns:
        a = A[y]
        ta = ta_p * (1 + a[BDRV[0]] / 100)
        avg = (ta_p + ta) / 2
        nii, fee = avg * a[BDRV[1]] / 100, avg * a[BDRV[2]] / 100
        rev = nii + fee
        opex = rev * a[BDRV[3]] / 100
        prov = ta * a[BDRV[5]] / 100 * a[BDRV[4]] / 100
        pbt = rev - opex - prov
        tax = max(pbt, 0) * a[BDRV[6]] / 100
        ni = pbt - tax
        div = max(ni, 0) * a[BDRV[7]] / 100
        eq = eq_p + ni - div
        ST[y] = {"Total assets": ta, "Net interest income": nii, "Fee & other income": fee,
                 "Operating income": rev, "Operating costs": -opex, "Provisions": -prov,
                 "Profit before tax": pbt, "Tax": -tax, "Net income": ni, "Dividends": -div,
                 "Equity": eq}
        RT[y] = {"ROE %": ni / ((eq + eq_p) / 2) * 100, "ROA %": ni / avg * 100,
                 "Cost-to-income %": a[BDRV[3]], "Equity / assets %": eq / ta * 100,
                 "Net income growth %": np.nan}
        nis.append(ni)
        eqo.append(eq_p)
        ta_p, eq_p = ta, eq
    RT = pd.DataFrame(RT)
    ni_s = pd.Series(nis, index=RT.columns)
    RT.loc["Net income growth %"] = ni_s.pct_change() * 100
    return dict(ST=pd.DataFrame(ST), RT=RT, ni=np.array(nis), eq_open=np.array(eqo), eq_close=eq_p)


def bank_value(m, bv0, ke, g, shares):
    n = len(m["ni"])
    ri = m["ni"] - ke * m["eq_open"]
    pv = float((ri / (1 + ke) ** np.arange(1, n + 1)).sum())
    if ke <= g:
        return dict(fv=np.nan, pv_ri=pv, pv_tv=np.nan, ri=ri)
    ri_next = m["ni"][-1] * (1 + g) - ke * m["eq_close"]
    pv_tv = ri_next / (ke - g) / (1 + ke) ** n
    return dict(fv=(bv0 + pv + pv_tv) / shares, pv_ri=pv, pv_tv=pv_tv, ri=ri)


# -------------------------------------------------------------- UI helpers
def heat(grid, title, xl, yl):
    fig = px.imshow(grid, text_auto=".1f", aspect="auto", color_continuous_scale="RdYlGn",
                    labels=dict(x=xl, y=yl, color="EGP"), title=title)
    st.plotly_chart(fig, use_container_width=True)


def fmt_m(df):
    return (df / 1e6).style.format("{:,.1f}")


def to_excel(sheets):
    buf = io.BytesIO()
    with pd.ExcelWriter(buf, engine="openpyxl") as w:
        for n, d in sheets.items():
            d.to_excel(w, sheet_name=n[:31])
    return buf.getvalue()


# ------------------------------------------------------------------- app
sym = st.query_params.get("company")

# Landing page: list of EGX 30 companies -----------------------------------
if sym not in EGX30:
    st.title("EGX 30 Financial Analyzer")
    st.caption("Select a company to open its financial statements, analysis, charts and valuation model.")
    q = st.text_input("Search by name or ticker", placeholder="e.g. CIB, Talaat, SWDY").strip().lower()
    items = [(s, n) for s, n in EGX30.items() if q in s.lower() or q in n.lower()]
    if not items:
        st.info("No company matches your search.")
    for i in range(0, len(items), 3):
        cols = st.columns(3)
        for col, (s, n) in zip(cols, items[i:i + 3]):
            with col.container(border=True):
                st.markdown(f"**{n}**")
                st.caption(f"{s.replace('.CA', '')} · {'Bank' if s in BANKS else 'Corporate'}")
                if st.button("Open", key=f"open_{s}", use_container_width=True):
                    st.query_params["company"] = s
                    st.rerun()
    st.stop()

# Company page ------------------------------------------------------------
h1, h2 = st.columns([1, 6])
if h1.button("← All companies"):
    st.query_params.clear()
    st.rerun()
h2.title(f"{EGX30[sym]} ({sym.replace('.CA', '')})")
inc, bs, cf, info, hist = load(sym)

# Fundamentals source: official VERIFIED statements (Data Center) or Yahoo Finance fallback.
# Sources are never mixed within one analysis; unverified data is never used.
_o_inc, _o_bs, _o_cf, _o_rep = official_frames(sym)
_choices = (["Official (verified)"] if not _o_inc.empty else []) + ["Yahoo Finance (unofficial fallback)"]
_src = st.radio("Fundamentals source", _choices, horizontal=True, key=f"fund_src_{sym}")
if _src.startswith("Official"):
    if len(_o_rep.get("bases_available", [])) > 1:
        _b = st.radio("Statement basis", _o_rep["bases_available"], horizontal=True, key=f"fund_basis_{sym}")
        _o_inc, _o_bs, _o_cf, _o_rep = official_frames(sym, _b)
    inc, bs, cf = _o_inc, _o_bs, _o_cf
    st.caption(f"Official verified statements · {_o_rep['basis']} · FY {', '.join(y[:4] for y in _o_rep['years'])}"
               + (f" · derived: {'; '.join(_o_rep['derived'])}" if _o_rep["derived"] else ""))
else:
    st.info("Using Yahoo Finance (unofficial) for fundamentals. Add and verify filings in the Data Center tab "
            "to switch to official figures." if _o_inc.empty else "Using Yahoo Finance (unofficial) for fundamentals.")
R = ratios(inc, bs, cf)
price = info.get("currentPrice") or (hist["Close"].iloc[-1] if len(hist) else None)

t1, t2, t3, t4, t5, t6 = st.tabs(["📄 Financial statements", "📊 Analysis", "📈 Charts", "🧮 Financial model", "🗄️ Data Center", "🎯 Driver model"])

# 1. PDFs ---------------------------------------------------------------
with t1:
    folder = Path("statements") / sym
    folder.mkdir(parents=True, exist_ok=True)
    up = st.file_uploader("Add PDF statements", type="pdf", accept_multiple_files=True)
    for f in up or []:
        (folder / f.name).write_bytes(f.getvalue())
    pdfs = sorted(folder.glob("*.pdf"))
    if not pdfs:
        st.info(f"No PDFs yet. Upload above or drop files into `{folder}/`.")
    else:
        pick = st.selectbox("File", pdfs, format_func=lambda p: p.name)
        data = pick.read_bytes()
        st.download_button("Download", data, file_name=pick.name)
        b64 = base64.b64encode(data).decode()
        st.markdown(f'<iframe src="data:application/pdf;base64,{b64}" width="100%" height="800"></iframe>',
                    unsafe_allow_html=True)

# 2. Analysis -----------------------------------------------------------
with t2:
    if R.empty:
        st.warning("No financial data returned for this ticker.")
    else:
        if sym in BANKS:
            st.warning("Bank: standard ratios are only a rough guide. Add NIM, NPL ratio and capital adequacy from disclosures.")
        st.dataframe(R.T.style.format("{:,.2f}"), use_container_width=True)
        c = st.columns(4)
        c[0].metric("Price (EGP)", f"{price:,.2f}" if price else "n/a")
        c[1].metric("P/E", f"{info.get('trailingPE', float('nan')):.1f}")
        c[2].metric("P/B", f"{info.get('priceToBook', float('nan')):.2f}")
        c[3].metric("Dividend yield", f"{(info.get('dividendYield') or 0):.2f}%")
        for col in ["Revenue", "Net income", "FCF"]:
            s = R[col].dropna()
            if len(s) > 1 and s.iloc[0] > 0 and s.iloc[-1] > 0:
                st.write(f"**{col} CAGR ({len(s)-1}y):** {((s.iloc[-1]/s.iloc[0])**(1/(len(s)-1))-1)*100:.1f}%")
        st.caption("Yahoo usually gives only 4 years of statements. For a full 5 years, add older years manually.")

# 3. Charts -------------------------------------------------------------
with t3:
    if not R.empty:
        picks = st.multiselect("Indicators", list(R.columns), default=["Revenue", "Net income"])
        for p in picks:
            fig = px.bar(R[p].dropna(), title=p, labels={"value": p, "index": "Year"})
            fig.update_layout(showlegend=False)
            st.plotly_chart(fig, use_container_width=True)
    if len(hist):
        st.plotly_chart(px.line(hist["Close"], title="Share price, 5 years (EGP)"), use_container_width=True)

# 5. Data Center ----------------------------------------------------------
# (placed before tab 4 because tab 4 may call st.stop(), which would skip anything after it)
with t5:
    render_data_center(sym, EGX30[sym], sym in BANKS)

with t6:
    render_driver_model(sym, EGX30[sym], sym in BANKS, _o_rep.get("years", []))

# 4. Financial model ------------------------------------------------------
with t4:
    is_bank = sym in BANKS
    rev_s = row(inc, "Total Revenue")
    ta_s = row(bs, "Total Assets")
    if R.empty or (len(rev_s) == 0 and not is_bank) or (is_bank and len(ta_s) == 0):
        st.warning("Not enough historical data to build a model for this ticker.")
        st.stop()

    base_year = int(R.index[-1])
    yrs = [str(base_year + i) for i in range(1, 6)]
    shares = st.number_input("Shares outstanding", value=float(info.get("sharesOutstanding") or 1), step=1e6, format="%.0f")
    st.caption(f"Base year (last actual): {base_year}. All amounts in EGP. Forecast: {yrs[0]}–{yrs[-1]}.")

    # --- cost of capital
    with st.expander("Cost of capital (CAPM)"):
        x, y_, z = st.columns(3)
        rf = x.number_input("Risk-free (EGP T-bill) %", value=25.0, step=0.5)
        beta = y_.number_input("Beta", value=float(info.get("beta") or 1.0), step=0.1)
        erp = z.number_input("Equity risk premium %", value=7.0, step=0.5)
        ke0 = rf + beta * erp
        if not is_bank:
            u, v = st.columns(2)
            kd = u.number_input("Pre-tax cost of debt %", value=28.0, step=0.5)
            wd = v.number_input("Target debt / (debt + equity) %", value=20.0, step=5.0)
            cost = (1 - wd / 100) * ke0 + wd / 100 * kd * (1 - 0.225)
            st.write(f"Cost of equity **{ke0:.1f}%** | WACC **{cost:.1f}%**")
        else:
            cost = ke0
            st.write(f"Cost of equity **{ke0:.1f}%**")

    # ============================== CORPORATE ==============================
    if not is_bank:
        b = corp_base(inc, bs, cf, rev_s)
        defaults = corp_defaults(b, yrs)
        net_debt = b["debt"] - b["cash"]
        mid = st.checkbox("Mid-year discounting convention", value=False)

        st.subheader("1. Assumptions by scenario")
        st.caption("Edit any cell. Defaults come from the company's own history; Bear/Bull shift growth, margins and working capital.")
        A, P = {}, {}
        wd_ = {"Bear": 2, "Base": 0, "Bull": -1}
        tgd = {"Bear": 8.0, "Base": 10.0, "Bull": 11.0}
        md = {"Bear": 4.0, "Base": 5.0, "Bull": 6.0}
        for name in SCN:
            with st.expander(f"{name} case", expanded=(name == "Base")):
                A[name] = st.data_editor(defaults[name], key=f"A_{sym}_{name}", use_container_width=True)
                c1, c2, c3 = st.columns(3)
                w = c1.number_input("WACC %", value=round(cost + wd_[name], 1), step=0.5, key=f"w_{sym}_{name}_{cost:.1f}")
                g = c2.number_input("Terminal growth %", value=tgd[name], step=0.5, key=f"g_{sym}_{name}")
                mu = c3.number_input("Exit EV/EBITDA (x)", value=md[name], step=0.5, key=f"m_{sym}_{name}")
                P[name] = dict(wacc=w / 100, tg=g / 100, mult=mu)

        M = {n: corp_model(b, A[n]) for n in SCN}
        V = {n: corp_value(M[n], P[n]["wacc"], P[n]["tg"], P[n]["mult"], net_debt, shares, mid) for n in SCN}

        st.subheader("2. Scenario analysis")
        pc = st.columns(3)
        probs = {n: pc[i].number_input(f"{n} probability %", value=[25.0, 50.0, 25.0][i], step=5.0) for i, n in enumerate(SCN)}
        if abs(sum(probs.values()) - 100) > 0.01:
            st.error("Probabilities must add up to 100%.")
        wfv = sum(probs[n] / 100 * V[n]["fv_g"] for n in SCN)
        summ = pd.DataFrame({
            n: {
                "Revenue, final year (EGP m)": M[n]["IS"].loc["Revenue"].iloc[-1] / 1e6,
                "EBITDA margin, final year %": M[n]["RAT"].loc["EBITDA margin %"].iloc[-1],
                "FCFF, final year (EGP m)": M[n]["fcff"][-1] / 1e6,
                "Enterprise value, DCF (EGP m)": V[n]["ev_g"] / 1e6,
                "Fair value / share, DCF (EGP)": V[n]["fv_g"],
                "Fair value / share, exit multiple (EGP)": V[n]["fv_m"],
                "Upside vs price % (DCF)": (V[n]["fv_g"] / price - 1) * 100 if price else np.nan,
            } for n in SCN
        })
        st.dataframe(summ.style.format("{:,.2f}"), use_container_width=True)
        m1, m2 = st.columns(2)
        m1.metric("Probability-weighted fair value", f"{wfv:,.2f} EGP",
                  f"{(wfv / price - 1) * 100:+.1f}% vs price" if price else None)
        m2.metric("Current price", f"{price:,.2f} EGP" if price else "n/a")
        fig = go.Figure()
        fig.add_bar(name="DCF (Gordon growth)", x=SCN, y=[V[n]["fv_g"] for n in SCN])
        fig.add_bar(name="Exit multiple", x=SCN, y=[V[n]["fv_m"] for n in SCN])
        if price:
            fig.add_hline(y=price, line_dash="dash", annotation_text=f"Price {price:,.2f}")
        fig.update_layout(title="Fair value per share by scenario (EGP)", barmode="group")
        st.plotly_chart(fig, use_container_width=True)

        st.subheader("3. Three-statement model")
        sel = st.radio("Scenario", SCN, index=1, horizontal=True)
        m, vs = M[sel], V[sel]
        st.markdown("**Income statement (EGP m)**")
        st.dataframe(fmt_m(m["IS"]), use_container_width=True)
        st.markdown("**Balance sheet (EGP m)**")
        st.dataframe(fmt_m(m["BS"]), use_container_width=True)
        if m["BS"].loc["Balance check"].abs().max() > 1:
            st.error("Balance sheet does not balance.")
        else:
            st.success("Balance sheet balances in every year.")
        st.markdown("**Cash flow statement (EGP m)**")
        st.dataframe(fmt_m(m["CF"]), use_container_width=True)
        st.markdown("**Key ratios**")
        st.dataframe(m["RAT"].style.format("{:,.1f}"), use_container_width=True)

        st.subheader("4. DCF valuation")
        d1, d2, d3, d4 = st.columns(4)
        d1.metric("PV of FCFF (EGP m)", f"{vs['pv_fcff'] / 1e6:,.0f}")
        d2.metric("PV of terminal value (EGP m)", f"{vs['pv_tv_g'] / 1e6:,.0f}")
        d3.metric("Net debt (EGP m)", f"{net_debt / 1e6:,.0f}")
        d4.metric("Fair value / share", f"{vs['fv_g']:,.2f} EGP")
        st.caption("Equity value = enterprise value − net debt (last actual). Minorities and leases are not adjusted.")

        st.subheader("5. Sensitivity analysis (selected scenario)")
        pp = P[sel]
        waccs = [pp["wacc"] + d for d in (-0.04, -0.02, 0, 0.02, 0.04)]
        tgs = [pp["tg"] + d for d in (-0.02, -0.01, 0, 0.01, 0.02)]
        g1 = pd.DataFrame({f"g {t * 100:.0f}%": [corp_value(m, w, t, pp["mult"], net_debt, shares, mid)["fv_g"] for w in waccs] for t in tgs},
                          index=[f"WACC {w * 100:.0f}%" for w in waccs])
        heat(g1, "Fair value / share: WACC vs terminal growth", "Terminal growth", "WACC")
        dgs, dms = (-6, -3, 0, 3, 6), (-2, -1, 0, 1, 2)
        g2 = {}
        for dm in dms:
            col = []
            for dg in dgs:
                A2 = A[sel].copy()
                A2.loc[DRV[0]] += dg
                A2.loc[DRV[1]] += dm
                col.append(corp_value(corp_model(b, A2), pp["wacc"], pp["tg"], pp["mult"], net_debt, shares, mid)["fv_g"])
            g2[f"GM {dm:+d} pts"] = col
        heat(pd.DataFrame(g2, index=[f"Growth {d:+d} pts" for d in dgs]),
             "Fair value / share: revenue growth vs gross margin shifts", "Gross margin shift", "Revenue growth shift")

        sheets = {}
        for n in SCN:
            sheets[f"Assump_{n}"] = A[n]
            for k in ["IS", "BS", "CF", "RAT"]:
                sheets[f"{k}_{n}"] = M[n][k]
        sheets["Scenario_summary"] = summ
        st.download_button("Download model to Excel (values)", to_excel(sheets), file_name=f"{sym}_model.xlsx")

    # ================================ BANKS ================================
    else:
        b = bank_base(inc, bs, ta_s)
        defaults = bank_defaults(b, yrs)
        bv0 = b["eq"]
        st.subheader("1. Assumptions by scenario")
        st.caption("Driver-based bank earnings model. Replace defaults with figures from the bank's disclosures (NIM, cost of risk, cost-to-income).")
        A, P = {}, {}
        ked = {"Bear": 2, "Base": 0, "Bull": -1}
        tgd = {"Bear": 8.0, "Base": 10.0, "Bull": 11.0}
        for name in SCN:
            with st.expander(f"{name} case", expanded=(name == "Base")):
                A[name] = st.data_editor(defaults[name], key=f"A_{sym}_{name}", use_container_width=True)
                c1, c2 = st.columns(2)
                k = c1.number_input("Cost of equity %", value=round(cost + ked[name], 1), step=0.5, key=f"k_{sym}_{name}_{cost:.1f}")
                g = c2.number_input("Terminal growth %", value=tgd[name], step=0.5, key=f"bg_{sym}_{name}")
                P[name] = dict(ke=k / 100, tg=g / 100)

        M = {n: bank_model(b, A[n]) for n in SCN}
        V = {n: bank_value(M[n], bv0, P[n]["ke"], P[n]["tg"], shares) for n in SCN}

        st.subheader("2. Scenario analysis")
        pc = st.columns(3)
        probs = {n: pc[i].number_input(f"{n} probability %", value=[25.0, 50.0, 25.0][i], step=5.0) for i, n in enumerate(SCN)}
        if abs(sum(probs.values()) - 100) > 0.01:
            st.error("Probabilities must add up to 100%.")
        wfv = sum(probs[n] / 100 * V[n]["fv"] for n in SCN)
        bvps = bv0 / shares
        summ = pd.DataFrame({
            n: {
                "Net income, final year (EGP m)": M[n]["ni"][-1] / 1e6,
                "ROE, final year %": M[n]["RT"].loc["ROE %"].iloc[-1],
                "Book value / share (EGP)": bvps,
                "PV of residual income / share": V[n]["pv_ri"] / shares,
                "PV of terminal RI / share": V[n]["pv_tv"] / shares,
                "Fair value / share (EGP)": V[n]["fv"],
                "Implied P/B (x)": V[n]["fv"] / bvps,
                "Upside vs price %": (V[n]["fv"] / price - 1) * 100 if price else np.nan,
            } for n in SCN
        })
        st.dataframe(summ.style.format("{:,.2f}"), use_container_width=True)
        m1, m2 = st.columns(2)
        m1.metric("Probability-weighted fair value", f"{wfv:,.2f} EGP",
                  f"{(wfv / price - 1) * 100:+.1f}% vs price" if price else None)
        m2.metric("Current price", f"{price:,.2f} EGP" if price else "n/a")
        fig = go.Figure(go.Bar(x=SCN, y=[V[n]["fv"] for n in SCN], marker_color=[COLORS[n] for n in SCN]))
        if price:
            fig.add_hline(y=price, line_dash="dash", annotation_text=f"Price {price:,.2f}")
        fig.update_layout(title="Residual income fair value per share (EGP)")
        st.plotly_chart(fig, use_container_width=True)

        st.subheader("3. Bank earnings model")
        sel = st.radio("Scenario", SCN, index=1, horizontal=True)
        m = M[sel]
        st.markdown("**Income statement & equity (EGP m)**")
        st.dataframe(fmt_m(m["ST"]), use_container_width=True)
        st.markdown("**Key ratios**")
        st.dataframe(m["RT"].style.format("{:,.1f}"), use_container_width=True)

        st.subheader("4. Residual income valuation")
        ri_tbl = pd.DataFrame({"Opening equity": m["eq_open"], "Net income": m["ni"],
                               "Equity charge": -P[sel]["ke"] * m["eq_open"], "Residual income": V[sel]["ri"]}, index=yrs)
        st.dataframe(fmt_m(ri_tbl.T), use_container_width=True)
        st.caption("Residual income = net income − cost of equity × opening equity. "
                   "Terminal RI = NI(final) × (1+g) − Ke × closing equity, capitalised at (Ke − g).")

        st.subheader("5. Sensitivity analysis (selected scenario)")
        pp = P[sel]
        kes = [pp["ke"] + d for d in (-0.04, -0.02, 0, 0.02, 0.04)]
        tgs = [pp["tg"] + d for d in (-0.02, -0.01, 0, 0.01, 0.02)]
        g1 = pd.DataFrame({f"g {t * 100:.0f}%": [bank_value(m, bv0, k, t, shares)["fv"] for k in kes] for t in tgs},
                          index=[f"Ke {k * 100:.0f}%" for k in kes])
        heat(g1, "Fair value / share: cost of equity vs terminal growth", "Terminal growth", "Cost of equity")
        dcis, dcors = (-4, -2, 0, 2, 4), (-0.5, -0.25, 0, 0.25, 0.5)
        g2 = {}
        for dc in dcors:
            col = []
            for dci in dcis:
                A2 = A[sel].copy()
                A2.loc[BDRV[3]] += dci
                A2.loc[BDRV[4]] = (A2.loc[BDRV[4]] + dc).clip(lower=0)
                col.append(bank_value(bank_model(b, A2), bv0, pp["ke"], pp["tg"], shares)["fv"])
            g2[f"CoR {dc:+.2f} pts"] = col
        heat(pd.DataFrame(g2, index=[f"C/I {d:+d} pts" for d in dcis]),
             "Fair value / share: cost-to-income vs cost of risk shifts", "Cost of risk shift", "Cost-to-income shift")

        sheets = {}
        for n in SCN:
            sheets[f"Assump_{n}"] = A[n]
            sheets[f"Model_{n}"] = M[n]["ST"]
            sheets[f"Ratios_{n}"] = M[n]["RT"]
        sheets["Scenario_summary"] = summ
        st.download_button("Download model to Excel (values)", to_excel(sheets), file_name=f"{sym}_model.xlsx")
