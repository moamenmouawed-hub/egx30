# EGX 30 Financial Analyzer

Streamlit app for EGX 30 companies and banks: financial statements and ratios, charts, three-statement DCF /
residual-income models with Bear-Base-Bull scenarios, plus an **official-source Data Center** (verified filings,
OCR extraction) and an **Abu Qir-style segmented driver model**.

Requires Python 3.10+ (Streamlit Cloud currently uses 3.14) and Streamlit 1.50+.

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
    extract/                 Stage 3: reads PDF (text or scanned), Excel, English and Arabic filings
        __init__.py document.py (entry point)  statements.py  notes.py
        ocr.py (text layer + Tesseract)  tables.py (columns, numbers, right-to-left)  excel.py  segments.py
        labels_en.py  labels_ar.py  textnorm.py
    sources/                 Stage 4: retrieval - http.py classify.py links.py adapters.py registry.py discovery.py run.py
.github/workflows/retrieve-filings.yml   scheduled retrieval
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
Data Center tab -> Add data -> upload the filing -> *Extract statements from this document* (or type the figures) -> Save for review ->
Review tab -> fix any errors -> **Mark verified**. Only verified, annual, EGP statements with income + balance sheet + cash flow for the
same year and basis feed the models; otherwise the app uses Yahoo Finance and labels it unofficial.
The Driver model tab values entities that have a calibrated profile (currently Abu Qir); all others show their segmentation, economic variables and what inputs are missing.

## What the extractor reads (Stage 3)
| Input | How | Speed |
|---|---|---|
| PDF with a text layer | embedded text and positions (poppler), no OCR | seconds |
| Scanned PDF | page-by-page OCR (Tesseract); landscape pages are rotated automatically | ~3-5 min per 50 pages |
| Excel `.xlsx` / `.xlsm` | sheet type, unit ("EGP in thousands"), period dates and Note column detected | seconds |
| Arabic (`ara`, `ara+eng`) | Arabic labels and digits, right-to-left pages mirrored, reversed letters and lam-alef artefacts repaired | as above |
| Earnings-release PDFs | the statements **and** the "Revenue By Segment" table (percent columns dropped, sums checked, full-year column identified from the income-statement revenue) | seconds |

Real-filing regression tests: Abu Qir (scanned, English), Juhayna FY25 release (text layer, English **and** Arabic - the two languages must give
identical figures). The Juhayna PDFs are public investor-relations documents kept in `tests/data/`.

Every result is a **draft**: it keeps the page/sheet, how the line was matched, and OCR confidence; balance-sheet subtotals are
re-added to catch misread digits; rows it cannot map are listed, never guessed; nothing is verified automatically.

## Retrieving filings automatically (Stage 4)
Listed companies must publish their statements on their own website as well as on the EGX screens, so each company's investor-relations
page is the one uniform source for all 30 tickers. **Data Center > Sources** holds, per ticker, the pages that list filings and/or direct
document links (stored in the database; no redeploy needed) and a coverage table for all tickers.
- **Check** lists what a page offers (nothing stored). **Retrieve** downloads new PDF / Excel files, stores them with their source URL,
  publication date and retrieval time, and reads them into *review drafts*. Nothing is verified automatically.
- Safe by design: robots.txt is honoured (an unreadable robots.txt means "do not fetch"), one request per 2-3 s per site, size limit, files
  must really be PDF/Excel, private/loopback addresses are refused, a draft entered by a person is never overwritten, identical content is
  stored once, and a changed file for the same period is flagged as a *possible restatement*.
- Scheduled: `.github/workflows/retrieve-filings.yml` runs `python -m datacenter.sources.run --all` daily (add the repo secrets
  `SUPABASE_URL`, `SUPABASE_KEY`, optionally `RETRIEVAL_CONTACT`). Run it by hand from the Actions tab, or locally:
  `python -m datacenter.sources.run --tickers JUFO.CA --dry-run`.
- Seeded sources (each with a note on where the URL came from): ABUK, JUFO, FWRY, COMI, TMGH, SWDY. The other 24 tickers show
  "needs a source URL" until you paste their investor-relations page - no URL is ever invented.
- Not covered: pages that build their file list with JavaScript (paste direct file links instead), links without a file extension, and EGX's own
  disclosure listing (its structure has not been verified; EGX file links can be pasted as direct links). Third-party aggregators are not used.

## Tests
```
python run_tests.py                 # everything, each suite in its own process
pip install -r requirements-dev.txt && pytest      # optional
EGX_TEST_PDF=/path/to/Abu-Qir-FS-as-of-31-12-2025-English-version.pdf python run_tests.py   # include OCR tests
```

## Known limits
- Arabic: validated end to end on a real text-layer filing (Juhayna). Tesseract's Arabic OCR accuracy on a *scanned* Arabic filing has not
  been measured. Check every Arabic figure against the source.
- A filing can contain two versions of a statement (for example audited, and "operational figures excluding merger"). The extractor uses the
  first, lists the others as a warning, and never mixes them.
- Segment tables are shown and checked, but are not stored as statements yet.
- Old `.xls` files must be saved as `.xlsx`. Text-layer PDF pages that are printed rotated (landscape tables) are not handled; scanned ones are.
- Label coverage grows with real filings: unmapped rows are shown so they can be added to `labels_en.py` / `labels_ar.py`.
- Automatic download of filings from EGX / FRA / company sites is not built yet (Stage 4).
- Only Abu Qir has a calibrated driver profile. Banks use the app's existing earnings/residual-income model; a segmented bank engine is not built.
