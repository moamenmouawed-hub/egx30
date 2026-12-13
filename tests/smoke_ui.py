"""Smoke-run the Data Center UI against a stub Streamlit (no real rendering). Catches NameErrors/typos."""
import sys, types, tempfile, os
from pathlib import Path
from unittest.mock import MagicMock
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).parent))

st = MagicMock()
def passthru(*a, **k):
    if a and callable(a[0]) and not k: return a[0]
    return lambda f: f
st.cache_resource = passthru; st.cache_data = MagicMock(side_effect=passthru); st.cache_data.clear = lambda: None
st.session_state = {}
st.secrets = {}
ctx = MagicMock()
st.columns.side_effect = lambda n, *a, **k: [ctx] * (n if isinstance(n, int) else len(n))
st.tabs.side_effect = lambda labels: [ctx] * len(labels)
st.selectbox.side_effect = lambda label, options, *a, **k: list(options)[k.get("index", 0) if False else 0]
st.text_input.side_effect = lambda label, value="", *a, **k: value
st.button.return_value = False
st.form_submit_button.return_value = False
st.data_editor.side_effect = lambda df, **k: df
st.file_uploader.return_value = None
st.expander.return_value = ctx; st.form.return_value = ctx
sys.modules["streamlit"] = st

os.chdir(tempfile.mkdtemp())
import test_datacenter as T
from datacenter import ui

svc = ui.get_service()
print("backend:", svc.store.label)
ui.render_data_center("SWDY.CA", "Elsewedy", False)           # empty state
doc, _ = svc.add_document("SWDY.CA", "fs.pdf", b"x", doc_type="annual")
T.full_year(svc, doc, 2022); T.full_year(svc, doc, 2023, scale=1.1)
T.mk(svc, doc, "income", T.inc(rev=1200), year=2023)           # pending restatement
ui.render_data_center("SWDY.CA", "Elsewedy", False)           # populated
i, b, c, rep = ui.official_frames("SWDY.CA")
assert not i.empty and rep["years"] == ["2022-12-31", "2023-12-31"], rep
ui.render_data_center("COMI.CA", "CIB", True)                 # bank, empty
print("UI smoke OK; errors shown:", st.error.call_count)
