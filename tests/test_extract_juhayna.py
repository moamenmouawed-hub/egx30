"""Real-filing regression: Juhayna Food Industries FY25 earnings release, English and Arabic text-layer PDFs.

Both documents contain the same audited consolidated statements, so the strongest test is that every figure extracted from the
Arabic PDF (right-to-left, Arabic digits, reversed letters, ligature artefacts) equals the one extracted from the English PDF
and the value printed in the statements.
"""
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
EN = str(ROOT / "tests" / "data" / "juhayna_fy25_en.pdf")
AR = str(ROOT / "tests" / "data" / "juhayna_fy25_ar.pdf")

from datacenter.extract.document import extract_document
from datacenter.extract.ocr import tools_available
from datacenter.service import DataCenterService
from datacenter.stores import LocalStore

# EGP, as printed in the FY25 consolidated statements (31 December 2025)
EXPECT = {
    "income": {"revenue": 29984446222, "cogs": 23103562055, "gross_profit": 6880884167, "operating_income": 3573292094,
               "interest_expense": 1168793931, "pretax_income": 2404498163, "tax_expense": 395997704 + 98405624,
               "profit_for_period": 1910094835, "net_income": 1909608115, "eps": 1.38},
    "balance": {"ppe_net": 5175562196, "inventory": 5815744221, "receivables": 2033905286, "cash": 1091755742,
                "current_assets": 9545838657, "total_assets": 18410221901, "equity": 8031429798, "total_equity": 8032544219,
                "long_term_debt": 1542076348, "short_term_debt": 5330641186 + 178796516, "payables": 2343539038,
                "current_liabilities": 8169490543, "total_liabilities": 10377677682},
    "cashflow": {"depreciation_amortization": 477509751, "cfo": 777594355, "cfi": -3708874743, "cff": 2289340385,
                 "net_change_cash": -641940002, "fx_effect": -77548855, "cash_end": 1091755742, "capex": 2979726835,
                 "dividends_paid": 282421523},
}
SEGMENTS = {"Dairy": [4330, 3341, 15310, 11644], "Fermented": [1716, 1162, 6929, 4822], "Juice": [1647, 1105, 6254, 4526],
            "Concentrates & Agri": [145, 322, 1401, 3152], "3rd Party Distribution": [10, 39, 90, 159]}


def _need_poppler():
    if not tools_available()["pdftoppm"]:
        try:
            import pytest
            pytest.skip("poppler not installed")
        except ImportError:
            print("SKIP: poppler not installed")
            raise SystemExit(0)


def _current(res):
    return {st: {i["std_key"]: i for d in res.drafts if d["current"] and d["stmt_type"] == st for i in d["items"]} for st in EXPECT}


def _validate(res, ticker="JUFO.CA"):
    svc = DataCenterService(LocalStore(tempfile.mkdtemp()))
    doc, _ = svc.add_document(ticker, "release.pdf", open(EN, "rb").read(), doc_type="annual")
    out = {}
    for d in res.drafts:
        if d["current"]:
            r = svc.save_statement(ticker=ticker, kind="corporate", stmt_type=d["stmt_type"], period_type=d["period_type"],
                                   period_end=d["period_end"], period_start=d["period_start"], consolidation=d["consolidation"],
                                   currency=d["currency"], unit=d["unit"], items=d["items"], source_doc_id=doc["id"])
            out[d["stmt_type"]] = r.issues
    return out


def _check_release(res, pages, alternates):
    assert res.page_map == pages, res.page_map
    assert res.alternates == alternates, res.alternates                           # the "excluding merge" version is flagged, not used
    assert bool(alternates) == any("second income statement" in w for w in res.warnings)
    assert not [w for w in res.warnings if "second income statement" not in w], res.warnings
    assert len(res.checks) == 18 and all(c["ok"] for c in res.checks), [c for c in res.checks if not c["ok"]]
    cur = _current(res)
    for st, exp in EXPECT.items():
        for k, v in exp.items():
            assert abs(cur[st][k]["value"] - v) < 0.5, (st, k, cur[st].get(k, {}).get("value"), v)
    assert all(d["consolidation"] == "consolidated" for d in res.drafts)
    flows = {d["stmt_type"]: d for d in res.drafts if d["current"]}
    assert all(d["period_end"] == "2025-12-31" and d["period_type"] == "annual" for d in flows.values())
    assert flows["income"]["period_start"] == flows["cashflow"]["period_start"] == "2025-01-01" and flows["balance"]["period_start"] is None
    # judgement calls are disclosed, never silent
    assert cur["cashflow"]["cfo"]["method"] == "rule" and "AFTER income tax paid" in cur["cashflow"]["cfo"]["note"]
    assert cur["income"]["tax_expense"]["method"] == "sum" and "Sum of 2" in cur["income"]["tax_expense"]["note"]
    assert cur["balance"]["short_term_debt"]["method"] == "sum"
    assert "Net finance cost" in cur["income"]["interest_expense"]["note"]
    assert "PPE depreciation only" in cur["cashflow"]["depreciation_amortization"]["note"] or \
        "fixed assets only" in cur["cashflow"]["depreciation_amortization"]["note"]
    # comparative column (FY24) is read too, with its own period
    prior = {i["std_key"]: i["value"] for d in res.drafts if not d["current"] and d["stmt_type"] == "income" for i in d["items"]}
    assert prior["revenue"] == 24302616048 and prior["gross_profit"] == 7389699424
    prior_cf = {i["std_key"]: i["value"] for d in res.drafts if not d["current"] and d["stmt_type"] == "cashflow" for i in d["items"]}
    assert prior_cf["cfo"] == 2123341191
    assert {d["period_end"] for d in res.drafts if not d["current"]} == {"2024-12-31"}
    # segment table
    seg = res.segments
    assert seg and seg.columns == ["4Q25", "4Q24", "FY25", "FY24"] and seg.fy_current == 2 and all(c["ok"] for c in seg.checks)
    assert len(seg.rows) == 5
    assert [int(x) for x in seg.total] == [7848, 5969, 29984, 24303]
    # nothing was verified automatically and the validator finds nothing wrong
    for st, issues in _validate(res).items():
        assert issues == [], (st, issues)


def test_english_release():
    _need_poppler()
    res = extract_document(EN)
    _check_release(res, {"income": 6, "balance": 8, "cashflow": 9}, {"income": [7]})
    assert {k: [int(x) for x in v] for k, v in res.segments.rows.items()} == SEGMENTS


def test_arabic_release_matches_english_exactly():
    _need_poppler()
    en, ar = extract_document(EN), extract_document(AR, lang="ara+eng")
    _check_release(ar, {"income": 5, "balance": 6, "cashflow": 7}, {})
    e, a = _current(en), _current(ar)
    for st in EXPECT:
        assert set(e[st]) == set(a[st]), (st, set(e[st]) ^ set(a[st]))
        for k in e[st]:
            assert abs(e[st][k]["value"] - a[st][k]["value"]) < 0.5, (st, k)
    assert [list(v) for v in en.segments.rows.values()] == [list(v) for v in ar.segments.rows.values()]
    assert en.segments.total == ar.segments.total and en.segments.columns == ar.segments.columns
    # the Arabic labels were genuinely matched (not an English fallback): original labels are Arabic
    assert any(any("\u0600" <= ch <= "\u06ff" for ch in i["label_original"]) for st in a.values() for i in st.values())


def test_catalog_history_equals_what_the_extractor_reads():
    """The reported segment history shown in the Driver model tab must be exactly the filing's table."""
    _need_poppler()
    from drivermodel.catalog import entity
    hist = entity("JUFO.CA")["reported_history"]
    seg = extract_document(EN).segments
    fy24, fy25 = seg.columns.index("FY24"), seg.columns.index("FY25")
    assert hist["periods"] == ["FY24", "FY25"]
    assert {k: [int(v[fy24]), int(v[fy25])] for k, v in seg.rows.items()} == hist["segments"]
    assert [int(seg.total[fy24]), int(seg.total[fy25])] == hist["total"]
    assert list(hist["segments"]) == entity("JUFO.CA")["segments"]


def test_arabic_release_does_not_need_the_language_setting_for_text_layer_pdfs():
    _need_poppler()
    a1 = _current(extract_document(AR, lang="eng"))
    a2 = _current(extract_document(AR, lang="ara+eng"))
    assert {st: {k: v["value"] for k, v in d.items()} for st, d in a1.items()} == {st: {k: v["value"] for k, v in d.items()} for st, d in a2.items()}


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn(); print("PASS", name)
