"""End-to-end test of OCR extraction on the real Abu Qir 31-Dec-2025 filing (scanned PDF, 50 pages).

Set EGX_TEST_PDF to the PDF path (default below). First run OCRs every page (~4 min on one CPU); later runs reuse the cache.
Expected figures were read from the filing itself (statement pages 5, 6, 9; notes 29, 32, 48).
"""
import os, sys, tempfile
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
PDF = os.environ.get("EGX_TEST_PDF", "/mnt/user-data/uploads/Abu-Qir-FS-as-of-31-12-2025-English-version.pdf")
CACHE = os.environ.get("DATACENTER_OCR_CACHE", "/tmp/ocrcache")

from datacenter.extract.ocr import tools_available


def _skip(msg):
    try:
        import pytest
        pytest.skip(msg)
    except ImportError:
        print("SKIP:", msg)
        raise SystemExit(0)


def _require():
    if not Path(PDF).exists():
        _skip(f"Abu Qir PDF not found ({PDF}); set EGX_TEST_PDF")
    if not all(tools_available().values()):
        _skip("tesseract / poppler not installed")


from datacenter.extract.statements import extract_statements
from datacenter.extract.ocr import ocr_page
from datacenter.extract.notes import revenue_note, segment_profit_table
from datacenter.service import DataCenterService
from datacenter.stores import LocalStore
from datacenter.validate import errors

EXPECT = {  # EGP, as printed in the filing
    "revenue": 13131643463, "cogs": 6332226987, "gross_profit": 6799416476, "operating_income": 6029350789,
    "interest_expense": 32863128, "pretax_income": 7315901110, "tax_expense": 1640800617, "profit_for_period": 5675100493,
    "cash": 17073138937, "receivables": 363994192, "inventory": 3337375309, "current_assets": 23888244441,
    "ppe_net": 2325615386, "total_assets": 32605178370, "payables": 281546795, "current_liabilities": 8602915510,
    "total_liabilities": 9363338069, "total_equity": 23241840301,
    "cfo": 546498572, "cfi": 444636241, "cff": -4406334258, "net_change_cash": -3415199444, "fx_effect": -669421324,
    "cash_end": 17073138937, "depreciation_amortization": 116505684, "capex": 343543708, "dividends_paid": 4406334258,
}

def test_statement_extraction():
    _require()
    res = extract_statements(PDF, cache_dir=CACHE)
    assert res.page_map == {"income": 6, "cashflow": 9, "balance": 5}, res.page_map
    assert res.period and res.period["start"] == "2025-07-01" and res.period["end"] == "2025-12-31"
    assert res.checks and all(c["ok"] for c in res.checks), [c for c in res.checks if not c["ok"]]
    got = {i["std_key"]: i["value"] for d in res.drafts if d["current"] for i in d["items"]}
    for k, v in EXPECT.items():
        assert abs(got[k] - v) < 0.5, (k, got.get(k), v)
    assert all(d["consolidation"] == "standalone" for d in res.drafts)
    # rule/narrative items are labelled as such and carry a note
    notes = {i["std_key"]: i for d in res.drafts if d["current"] for i in d["items"] if i["method"] in ("rule", "narrative")}
    assert {"equity", "net_income", "short_term_debt", "long_term_debt"} <= set(notes), notes.keys()
    assert all(n.get("note") for n in notes.values())
    # statements pass the full validator with zero errors AND zero warnings
    svc = DataCenterService(LocalStore(tempfile.mkdtemp()))
    doc, _ = svc.add_document("ABUK.CA", "fs.pdf", open(PDF, "rb").read(), doc_type="semiannual")
    for d in res.drafts:
        if d["current"]:
            r = svc.save_statement(ticker="ABUK.CA", kind="corporate", stmt_type=d["stmt_type"], period_type=d["period_type"],
                                   period_end=d["period_end"], period_start=d["period_start"], consolidation=d["consolidation"],
                                   currency="EGP", unit="EGP", items=d["items"], source_doc_id=doc["id"])
            assert r.issues == [], (d["stmt_type"], r.issues)
    # nothing is verified automatically
    assert svc.verified_for_model("ABUK.CA") == []
    return res

def test_note_extraction():
    _require()
    pages = {p: ocr_page(PDF, p, 150, "eng", cache_dir=CACHE) for p in range(1, 51)}
    rn = revenue_note(PDF, pages, CACHE)
    assert rn and rn.page == 38 and all(c["ok"] for c in rn.checks), rn
    prods = {p[0]: p[1] for p in rn.products}
    assert prods["Urea sales"] == 4713406984 and prods["Nitrate sales"] == 2948128050
    assert rn.local[0] == 4452154017 and rn.export[0] == 8497731287
    seg = segment_profit_table(PDF, pages, CACHE)
    assert seg and seg.rows["Revenue"][:5] == [4744354605, 3090161069, 4268018437, 335102254, 694007098]
    assert seg.rows["Revenue"][-1] == 13131643463 and all(c["ok"] for c in seg.checks)

if __name__ == "__main__":
    test_statement_extraction(); print("PASS statement extraction: pages, period, 24 footing checks, 27 figures, rules flagged, validator clean")
    test_note_extraction(); print("PASS note extraction: revenue by product/local-export, operating segments")
