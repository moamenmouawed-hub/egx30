"""Smoke-run the OCR extraction panel against a stub Streamlit using the real Abu Qir PDF (reads the OCR cache if present)."""
import os, sys, tempfile
from pathlib import Path
from unittest.mock import MagicMock
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
PDF = os.environ.get("EGX_TEST_PDF", "/mnt/user-data/uploads/Abu-Qir-FS-as-of-31-12-2025-English-version.pdf")
os.environ.setdefault("DATACENTER_OCR_CACHE", "/tmp/ocrcache")

if not Path(PDF).exists():
    print("SKIP: Abu Qir PDF not found; set EGX_TEST_PDF"); raise SystemExit(0)
st = MagicMock()
def _cd(*a, **k):
    return a[0] if a and callable(a[0]) else (lambda f: f)
_cd.clear = lambda: None
st.cache_data = _cd
st.cache_resource = lambda *a, **k: (a[0] if a and callable(a[0]) else (lambda f: f))
st.session_state = {}
st.button.return_value = True
st.selectbox.side_effect = lambda label, options, *a, **k: list(options)[k.get("index", 0)]
ctx = MagicMock(); st.expander.return_value = ctx
sys.modules["streamlit"] = st

os.chdir(tempfile.mkdtemp())
from datacenter import ui
from datacenter.service import DataCenterService
from datacenter.stores import LocalStore

svc = DataCenterService(LocalStore(tempfile.mkdtemp()))
doc, _ = svc.add_document("ABUK.CA", "Abu-Qir-FS-31-12-2025.pdf", open(PDF, "rb").read(), doc_type="semiannual")
ui._extraction_panel(svc, "ABUK.CA", "corporate", doc)
saved = svc.all_statements("ABUK.CA")
assert {s["stmt_type"] for s in saved} == {"income", "balance", "cashflow"}, saved
assert all(s["status"] == "needs_review" and s["origin"] == "extracted:ocr" for s in saved)
assert all(s["consolidation"] == "standalone" for s in saved)
print("extraction panel smoke OK; saved", len(saved), "drafts, all needs_review; errors shown:", st.error.call_count)
