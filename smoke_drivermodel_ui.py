import sys
from pathlib import Path
from unittest.mock import MagicMock
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
st = MagicMock()
st.cache_data = lambda *a, **k: (a[0] if a and callable(a[0]) else (lambda f: f))
ctx = MagicMock()
st.columns.side_effect = lambda n, *a, **k: [ctx] * (n if isinstance(n, int) else len(n))
st.slider.side_effect = lambda label, lo, hi, val, *a, **k: val
st.radio.side_effect = lambda label, opts, *a, **k: list(opts)[1]
st.expander.return_value = ctx
sys.modules["streamlit"] = st
from drivermodel.ui import render_driver_model
from drivermodel.catalog import CATALOG
render_driver_model("ABUK.CA", "Abu Qir", False, [])
for t in CATALOG:
    if t != "ABUK.CA":
        render_driver_model(t, t, t in {"COMI.CA", "ADIB.CA", "HDBK.CA"}, ["2023-12-31"])
print("driver-model UI smoke OK for", len(CATALOG), "entities; errors:", st.error.call_count)
