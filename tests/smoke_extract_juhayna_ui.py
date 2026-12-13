"""Run the Data Center extraction panel on the Arabic Juhayna release (text-layer PDF, right-to-left) with a stub Streamlit."""
import os, sys, tempfile
from pathlib import Path
from unittest.mock import MagicMock
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
PDF = str(ROOT / "tests" / "data" / "juhayna_fy25_ar.pdf")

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
st.selectbox.side_effect = lambda label, options, *a, **k: list(options)[k.get("index", 0) if label != "Document language" else 2]
st.checkbox.return_value = False
ctx = MagicMock(); st.expander.return_value = ctx
sys.modules["streamlit"] = st

os.chdir(tempfile.mkdtemp())
from datacenter import ui
from datacenter.service import DataCenterService
from datacenter.stores import LocalStore

svc = DataCenterService(LocalStore(tempfile.mkdtemp()))
doc, _ = svc.add_document("JUFO.CA", "ER-FY25-ARB.pdf", open(PDF, "rb").read(), doc_type="annual")
ui._extraction_panel(svc, "JUFO.CA", "corporate", doc)
saved = svc.all_statements("JUFO.CA")
assert {s["stmt_type"] for s in saved} == {"income", "balance", "cashflow"}, saved
assert all(s["status"] == "needs_review" and s["origin"] == "extracted:pdf" and s["consolidation"] == "consolidated" for s in saved)
assert all(s["issues"] == [] for s in saved), [s["issues"] for s in saved]
assert st.dataframe.called and st.error.call_count == 0
shown = [c.args[0] for c in st.dataframe.call_args_list if hasattr(c.args[0], "index") and "Total" in list(c.args[0].index)]
assert shown, "the segment table was not displayed"
print("Arabic Juhayna panel smoke OK: 3 drafts saved (no issues), segment table displayed, origin extracted:pdf")
