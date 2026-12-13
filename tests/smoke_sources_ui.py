"""Run the Data Center Sources tab (save, check, retrieve, coverage) against a stub Streamlit and a local IR-site simulator."""
import os, sys, tempfile
from pathlib import Path
from unittest.mock import MagicMock
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT)); sys.path.insert(0, str(ROOT / "tests"))
os.environ["EGX_ALLOW_PRIVATE_HOSTS_FOR_TESTS"] = "1"

from datacenter.extract.ocr import tools_available
if not tools_available()["pdftoppm"]:
    print("SKIP: poppler not installed"); raise SystemExit(0)

st = MagicMock()
def _cd(*a, **k):
    return a[0] if a and callable(a[0]) else (lambda f: f)
_cd.clear = lambda: None
st.cache_data = _cd; st.cache_resource = _cd
st.session_state = {}
st.button.return_value = True
st.selectbox.side_effect = lambda label, options, *a, **k: list(options)[k.get("index", 0)]
st.text_area.side_effect = lambda label, value="", *a, **k: value
st.columns.side_effect = lambda n, *a, **k: [MagicMock() for _ in range(n if isinstance(n, int) else len(n))]
ctx = MagicMock(); st.expander.return_value = ctx; st.spinner.return_value = ctx
sys.modules["streamlit"] = st

os.chdir(tempfile.mkdtemp())
import test_sources as S
from datacenter import ui
from datacenter.sources.registry import save_override

with S.serve() as (base, log, routes):
    routes.pop("/files/huge-FY22-financial-statements.pdf")          # the UI's real limit is 60 MB, so this 3 MB file would be accepted
    svc = S.fresh()
    save_override(svc, S.T, [base + "/investors/"], [])
    ui._sources_panel(svc, S.T, can_write=True)
    stored = svc.documents(S.T)
    assert len(stored) == 3, [d["filename"] for d in stored]
    assert len([s for s in svc.all_statements(S.T)]) == 6 and all(s["status"] == "needs_review" for s in svc.all_statements(S.T))
    shown = [c.args[0] for c in st.dataframe.call_args_list if hasattr(c.args[0], "columns")]
    assert any("Ticker" in list(df.columns) and len(df) == 30 for df in shown), "coverage table for all 30 tickers was not shown"
    assert any("Outcome" in list(df.columns) for df in shown), "draft outcomes were not shown"
    assert st.error.call_count == 0
print("Sources tab smoke OK: sources saved, dry-run shown, 3 documents retrieved, 6 review drafts, coverage table for 30 tickers")
