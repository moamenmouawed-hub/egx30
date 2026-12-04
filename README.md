# EGX 30 Financial Analyzer

Streamlit app for EGX 30 companies and banks: financial statements and ratios, charts, three-statement DCF /
residual-income models with Bear-Base-Bull scenarios, plus an **official-source Data Center** (verified filings,
OCR extraction) and an **Abu Qir-style segmented driver model**.

## Repository layout (must be exactly this)
```
egx30_app.py                 main Streamlit app  (Main file path in Streamlit Cloud)
requirements.txt             Python dependencies
packages.txt                 system packages for OCR (poppler, Tesseract incl. Arabic)
supabase_schema.sql          run once in Supabase (tables + private bucket)
run_tests.py, pytest.ini, conftest.py, requirements-dev.txt
.streamlit/config.toml       app config
.streamlit/secrets.toml.example   template - real secrets go in Streamlit Cloud, never in Git
datacenter/                  Stage 1-3: storage, validation, versioning, adapter, UI
    __init__.py schema.py validate.py stores.py service.py adapter_to_model.py ui.py
    extract/                 Stage 3: OCR + table extraction
        __init__.py ocr.py tables.py labels_en.py statements.py notes.py
drivermodel/                 Stage 2: segmented driver model engine
    __init__.py expr.py macro.py engine.py catalog.py ui.py
    profiles/__init__.py profiles/abuk.py
tests/                       unit, integration and smoke tests (+ tests/data golden values)
```

## Deploy on Streamlit Community Cloud
1. Upload **the contents of this ZIP** to the root of your GitHub repo (the folders `datacenter/` and `drivermodel/` must sit next to `egx30_app.py`).
2. Streamlit Cloud -> New app -> your repo -> Main file path `egx30_app.py` -> Deploy. `packages.txt` installs OCR tools automatically.
3. Permanent storage (recommended): create a free Supabase project, run `supabase_schema.sql` in its SQL editor, then paste the values from
   `.streamlit/secrets.toml.example` into *App settings -> Secrets* (service_role key + an editor password).
   Without Supabase the app still runs, using temporary local storage and says so on screen.

## Workflow
Data Center tab -> Add data -> upload the filing -> (PDF) *Extract statements (OCR)* or type the figures -> Save for review ->
Review tab -> fix any errors -> **Mark verified**. Only verified, annual, EGP statements with income + balance sheet + cash flow for the
same year and basis feed the models; otherwise the app uses Yahoo Finance and labels it unofficial.
The Driver model tab values entities that have a calibrated profile (currently Abu Qir); all others show their segmentation, economic variables and what inputs are missing.

## Tests
```
python run_tests.py                 # everything, each suite in its own process
pip install -r requirements-dev.txt && pytest      # optional
EGX_TEST_PDF=/path/to/Abu-Qir-FS-as-of-31-12-2025-English-version.pdf python run_tests.py   # include OCR tests
```

## Known limits
Arabic labels (`labels_ar.py`), text-layer PDFs without OCR, Excel filings and automatic filing download are not built yet.
Only Abu Qir has a calibrated driver profile. Banks use the app's existing earnings/residual-income model; a segmented bank engine is not built.
