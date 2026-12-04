"""Run the REAL egx30_app.py top to bottom (landing page, a corporate, a bank) and fail on any exception
other than Streamlit's normal st.stop()/st.rerun(). Catches ModuleNotFoundError / NameError / wiring mistakes."""
import os, runpy, sys, tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))
import _stubs


_WATCH = ("streamlit", "yfinance", "plotly", "datacenter", "drivermodel")


def boot(query):
    """Run the app with stubbed libraries, then restore sys.modules/cwd so nothing leaks into other tests."""
    saved = {k: v for k, v in sys.modules.items() if k.split(".")[0] in _WATCH}
    cwd = os.getcwd()
    try:
        return _boot(query)
    finally:
        for k in [k for k in sys.modules if k.split(".")[0] in _WATCH]:
            del sys.modules[k]
        sys.modules.update(saved)
        os.chdir(cwd)


def _boot(query):
    os.chdir(tempfile.mkdtemp())                       # app writes statements/ and .datacenter_local/ to the cwd
    for m in [m for m in sys.modules if m.split(".")[0] in ("datacenter", "drivermodel")]:
        del sys.modules[m]
    st = _stubs.install(query, force=True)
    if hasattr(st, "query_params"):
        st.query_params = _stubs.QueryParams(query)
    try:
        runpy.run_path(str(ROOT / "egx30_app.py"), run_name="__main__")
    except _stubs.StopApp:
        pass
    return st



TABS = ["Financial statements", "Analysis", "Charts", "Financial model", "Data Center", "Driver model"]


def _tabs_created(st):
    calls = [c[0][0] for c in st.tabs.call_args_list]          # main tabs + the Data Center's nested tabs
    main = [l for l in calls if len(l) == 6]
    assert main, calls
    for want, got in zip(TABS, main[0]):
        assert want in got, (want, got)
    assert any("Latest" in l[0] for l in calls), calls          # Data Center tab body really rendered


def test_landing_page():
    st = boot({})
    assert not st.tabs.called                                # landing page never renders company tabs


def test_company_page_corporate():
    st = boot({"company": "ABUK.CA"})
    _tabs_created(st)
    assert st.bar_chart.called                                   # the Driver model tab built the segment chart


def test_company_page_bank():
    st = boot({"company": "COMI.CA"})
    _tabs_created(st)


def test_every_company_page_boots():
    src = (ROOT / "egx30_app.py").read_text()
    import re
    tickers = re.findall(r'"([A-Z]{3,5}\.CA)":', src)
    assert len(tickers) >= 20, tickers
    for t in dict.fromkeys(tickers):
        _tabs_created(boot({"company": t}))


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn(); print("PASS", name)
