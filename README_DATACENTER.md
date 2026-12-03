# EGX 30 Analyzer - Data Center (Stage 1)

## GitHub files
Create (new): `datacenter/__init__.py`, `schema.py`, `validate.py`, `stores.py`, `service.py`,
`adapter_to_model.py`, `ui.py`, `tests/test_datacenter.py`, `tests/smoke_ui.py`,
`supabase_schema.sql`, `.streamlit/secrets.toml.example`, `.gitignore`, `README_DATACENTER.md`.
Replace: `egx30_app.py`, `requirements.txt`.

## One-time setup (permanent storage)
1. Create a free project at supabase.com.
2. SQL Editor -> paste `supabase_schema.sql` -> Run (creates tables, locks them, creates the private bucket).
3. Streamlit Cloud -> App settings -> Secrets: paste the values from `.streamlit/secrets.toml.example`
   (service_role key + an editor password). Without Supabase the app uses temporary local storage and says so.

## Workflow
Data Center tab -> Add data: upload the filing (stored once; duplicates skipped by SHA-256) -> enter the
statement (original labels kept) -> Save for review -> Review tab: fix any errors, enter your name, Mark verified.
Only verified, annual, EGP statements with income + balance + cash flow for the same year and basis reach the
model. The company page then offers "Official (verified)" vs "Yahoo Finance (unofficial fallback)".

## Tests
`python tests/test_datacenter.py` (core logic, no Streamlit needed) and `python tests/smoke_ui.py` (needs nothing real).

## Driver model (Stage 2) - new GitHub files
Create: `drivermodel/__init__.py`, `expr.py`, `macro.py`, `engine.py`, `catalog.py`, `ui.py`,
`drivermodel/profiles/__init__.py`, `drivermodel/profiles/abuk.py`, `tests/test_drivermodel_abuk.py`,
`tests/smoke_drivermodel_ui.py`. Replace: `egx30_app.py` (adds the "Driver model" tab).
`python tests/test_drivermodel_abuk.py` needs EGX30_Financial_Model.xlsx at the path inside the test (edit `XL`).
Only entities with a profile in `drivermodel/profiles/__init__.py` get a fair value; all others show their
segmentation, economic variables and what inputs are still needed.

## OCR extraction (Stage 3) - new GitHub files
Create: `datacenter/extract/__init__.py`, `ocr.py`, `tables.py`, `labels_en.py`, `statements.py`, `notes.py`,
`packages.txt` (repo root - Streamlit Cloud installs poppler, Tesseract and the Arabic language pack from it),
`tests/test_extract_abuk.py`, `tests/smoke_extract_ui.py`.
Replace: `datacenter/ui.py`, `datacenter/validate.py`, `datacenter/service.py`, `drivermodel/profiles/abuk.py`, `requirements.txt`.
Use: Data Center -> Add data -> choose the stored PDF -> "Extract statements from this document (OCR)" -> review the
drafts -> Save (status: needs review) -> Review tab -> Mark verified. Extraction never verifies anything.
Not yet built: Arabic labels (labels_ar.py), text-layer PDFs without OCR, Excel filings, automatic download.
