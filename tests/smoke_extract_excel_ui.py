"""Smoke-run the extraction panel on an Excel filing against a stub Streamlit."""
import os, sys, tempfile
from pathlib import Path
from unittest.mock import MagicMock
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT)); sys.path.insert(0, str(ROOT / "tests"))

st = MagicMock()
def _cd(*a, **k):
    return a[0] if a and callable(a[0]) else (lambda f: f)
_cd.clear = lambda: None
st.cache_data = _cd; st.cache_resource = _cd
st.session_state = {}
st.button.return_value = True
st.selectbox.side_effect = lambda label, options, *a, **k: list(options)[k.get("index", 0)]
st.checkbox.return_value = False
ctx = MagicMock(); st.expander.return_value = ctx
sys.modules["streamlit"] = st

os.chdir(tempfile.mkdtemp())
import test_extract_excel as X
from datacenter import ui
from datacenter.service import DataCenterService
from datacenter.stores import LocalStore

path = os.path.join(tempfile.mkdtemp(), "test_co.xlsx")
X.build(path)
svc = DataCenterService(LocalStore(tempfile.mkdtemp()))
doc, _ = svc.add_document("TEST.CA", "test_co.xlsx", open(path, "rb").read(), doc_type="annual")
ui._extraction_panel(svc, "TEST.CA", "corporate", doc)
saved = svc.all_statements("TEST.CA")
assert {s["stmt_type"] for s in saved} == {"income", "balance", "cashflow"}, saved
assert all(s["status"] == "needs_review" and s["unit"] == "thousands" and s["origin"] == "extracted:excel" for s in saved)
assert all(s["issues"] == [] for s in saved), [s["issues"] for s in saved]
print("Excel extraction panel smoke OK; saved", len(saved), "drafts (thousands, no issues); errors shown:", st.error.call_count)
