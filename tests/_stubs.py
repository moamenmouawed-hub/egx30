"""Stand-ins for streamlit / yfinance / plotly so the REAL egx30_app.py can be executed offline in tests.

They are deliberately simple: widgets return their defaults (first option / default value / False), layout
containers are context managers, st.stop() and st.rerun() raise so execution halts like Streamlit's.
The stubs are only installed when the real libraries are missing, or when force=True.
"""
from __future__ import annotations

import sys
import types
from unittest.mock import MagicMock

import numpy as np
import pandas as pd


class StopApp(Exception):
    pass


class QueryParams(dict):
    pass


def make_streamlit(query: dict | None = None):
    st = MagicMock(name="streamlit")
    ctx = MagicMock(name="ctx")
    st.query_params = QueryParams(query or {})
    st.session_state = {}

    def cache(*a, **k):
        if a and callable(a[0]):
            return a[0]
        return lambda f: f
    cache.clear = lambda: None
    st.cache_data = cache
    st.cache_resource = cache
    st.secrets = {}
    st.columns.side_effect = lambda n, *a, **k: [ctx] * (n if isinstance(n, int) else len(n))
    st.tabs.side_effect = lambda labels: [ctx] * len(labels)
    st.expander.return_value = ctx
    st.form.return_value = ctx
    st.container.return_value = ctx
    st.sidebar = ctx
    st.spinner.return_value = ctx
    st.selectbox.side_effect = lambda label, options, *a, **k: list(options)[k.get("index", 0) if isinstance(k.get("index", 0), int) else 0]
    st.radio.side_effect = lambda label, options, *a, **k: list(options)[0]
    st.multiselect.side_effect = lambda label, options, *a, **k: k.get("default", [])
    st.checkbox.return_value = False
    st.button.return_value = False
    st.form_submit_button.return_value = False
    st.file_uploader.return_value = None
    st.text_input.side_effect = lambda label, value="", *a, **k: value

    def numeric(label, *a, **k):
        if "value" in k:
            return k["value"]
        for i in (2, 1, 0):          # (min, max, value, step) positional forms
            if len(a) > i and isinstance(a[i], (int, float)):
                return a[2] if len(a) > 2 else a[0]
        return 0
    st.slider.side_effect = numeric
    st.number_input.side_effect = numeric
    st.select_slider.side_effect = lambda label, options=(), *a, **k: list(options)[0]

    def stop():
        raise StopApp()
    st.stop.side_effect = stop
    st.rerun.side_effect = stop
    # widgets called on a column / tab / expander object must behave exactly like the top-level ones
    for name in ("button", "selectbox", "radio", "multiselect", "checkbox", "text_input", "slider", "number_input",
                 "file_uploader", "form_submit_button", "select_slider", "columns", "tabs", "expander", "container",
                 "form", "spinner", "toggle", "date_input", "text_area", "download_button", "link_button"):
        setattr(ctx, name, getattr(st, name))
    st.data_editor.side_effect = lambda df, *a, **k: df          # an unedited editor returns its input
    st.toggle.return_value = False
    st.date_input.side_effect = lambda label, value=None, *a, **k: value
    st.text_area.side_effect = lambda label, value="", *a, **k: value
    return st


def make_yfinance():
    yf = types.ModuleType("yfinance")
    years = pd.to_datetime(["2024-12-31", "2023-12-31", "2022-12-31", "2021-12-31"])

    def frame(d):
        return pd.DataFrame({y: {k: v[i] for k, v in d.items()} for i, y in enumerate(years)})

    class Ticker:
        def __init__(self, sym):
            self.sym = sym
            self.financials = frame({"Total Revenue": [100e9, 80e9, 60e9, 50e9], "Gross Profit": [40e9, 30e9, 22e9, 18e9],
                                     "Operating Income": [25e9, 19e9, 14e9, 11e9], "Net Income": [18e9, 14e9, 10e9, 8e9],
                                     "Interest Expense": [1e9, 1e9, 1e9, 1e9], "EBITDA": [30e9, 23e9, 17e9, 13e9],
                                     "Net Interest Income": [20e9, 15e9, 11e9, 9e9], "Operating Expense": [8e9, 6e9, 5e9, 4e9],
                                     "Credit Losses Provision": [2e9, 1e9, 1e9, 1e9]})
            self.balance_sheet = frame({"Total Assets": [200e9, 160e9, 120e9, 100e9], "Stockholders Equity": [90e9, 75e9, 60e9, 50e9],
                                        "Total Debt": [20e9, 18e9, 15e9, 12e9], "Current Assets": [80e9, 60e9, 45e9, 38e9],
                                        "Current Liabilities": [40e9, 33e9, 25e9, 20e9], "Accounts Receivable": [15e9, 12e9, 9e9, 8e9],
                                        "Inventory": [20e9, 15e9, 11e9, 9e9], "Accounts Payable": [12e9, 9e9, 7e9, 6e9],
                                        "Net PPE": [60e9, 50e9, 40e9, 35e9], "Cash And Cash Equivalents": [25e9, 20e9, 15e9, 12e9]})
            self.cashflow = frame({"Depreciation And Amortization": [5e9, 4e9, 3e9, 3e9], "Capital Expenditure": [-8e9, -6e9, -5e9, -4e9],
                                   "Cash Dividends Paid": [-6e9, -5e9, -4e9, -3e9], "Free Cash Flow": [12e9, 10e9, 7e9, 5e9]})
            self.info = {"currentPrice": 76.36, "sharesOutstanding": 1.26e9, "beta": 0.8, "trailingPE": 9.0, "priceToBook": 1.5,
                         "dividendYield": 0.05, "marketCap": 96e9, "longName": sym}

        def history(self, period="5y"):
            idx = pd.date_range("2021-12-01", periods=300, freq="B")
            return pd.DataFrame({"Close": np.linspace(40, 76, len(idx))}, index=idx)

    yf.Ticker = Ticker
    return yf


def install(query: dict | None = None, force: bool = False):
    """Install stubs for any missing third-party module (or all, if force). Returns the streamlit stub in use."""
    st = None
    for name, factory in (("streamlit", lambda: make_streamlit(query)), ("yfinance", make_yfinance)):
        try:
            if force:
                raise ImportError
            __import__(name)
        except ImportError:
            sys.modules[name] = factory()
    st = sys.modules["streamlit"]
    for name in ("plotly", "plotly.express", "plotly.graph_objects", "plotly.subplots"):
        try:
            if force:
                raise ImportError
            __import__(name)
        except ImportError:
            sys.modules[name] = MagicMock(name=name)
    if hasattr(sys.modules["plotly"], "express") is False:
        sys.modules["plotly"].express = sys.modules["plotly.express"]
        sys.modules["plotly"].graph_objects = sys.modules["plotly.graph_objects"]
    return st
