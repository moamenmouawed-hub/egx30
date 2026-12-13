"""Excel filing extraction: units ('EGP in thousands'), date headers, Note column, label mapping, footing, validator."""
import os
import sys
import tempfile
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from datacenter.extract.document import extract_document
from datacenter.service import DataCenterService
from datacenter.stores import LocalStore
from datacenter.validate import errors

D25, D24 = datetime(2025, 12, 31), datetime(2024, 12, 31)

BALANCE = [  # label, note, 2025, 2024  (EGP thousands)
    ("Non-current assets", None, None, None), ("Fixed assets", 4, 600000, 540000), ("Intangible assets", 5, 20000, 18000),
    ("Total non-current assets", None, 620000, 558000), ("Current assets", None, None, None),
    ("Inventories", 6, 150000, 135000), ("Trade and notes receivables", 7, 200000, 180000),
    ("Cash and cash equivalents", 8, 130000, 117000), ("Total current assets", None, 480000, 432000),
    ("Total assets", None, 1100000, 990000), ("Issued capital", 9, 300000, 270000), ("Retained earnings", None, 400000, 360000),
    ("Total equity", None, 700000, 630000), ("Long term loans", 10, 100000, 90000),
    ("Total non-current liabilities", None, 100000, 90000), ("Trade and notes payables", 11, 180000, 162000),
    ("Short term loans", 12, 120000, 108000), ("Total current liabilities", None, 300000, 270000),
    ("Total liabilities", None, 400000, 360000), ("Total equity and liabilities", None, 1100000, 990000)]
INCOME = [("Operating revenue", None, 900000, 810000), ("Cost of sales", None, -540000, -486000), ("Gross profit", None, 360000, 324000),
          ("Other income", None, 10000, 9000), ("Selling and administrative expenses", None, -110000, -99000),
          ("Operating profit", None, 260000, 234000), ("Finance cost", None, -20000, -18000),
          ("Net profit for the year before income tax", None, 240000, 216000), ("Income tax expense", None, -54000, -48600),
          ("Net profit for the year", None, 186000, 167400)]
CASHFLOW = [("Depreciation and amortization", None, 60000, 54000), ("Net cash flows from operating activities", None, 230000, 207000),
            ("Payments for acquisition of fixed assets", None, -90000, -81000),
            ("Net cash provided from investing activities", None, -90000, -81000),
            ("Dividends paid to shareholders", None, -80000, -72000), ("Net cash provided from financing activities", None, -80000, -72000),
            ("Net change in cash and cash equivalents", None, 60000, 54000),
            ("Cash and cash equivalents at beginning of the year", None, 70000, 63000),
            ("Cash and cash equivalents at the end of the year", None, 130000, 117000)]


def build(path, units_line="EGP in thousands"):
    from openpyxl import Workbook
    wb = Workbook()
    wb.remove(wb.active)
    for name, title, rows in (("Balance Sheet", "Test Co - Individual Statement of Financial Position as of 31 December 2025", BALANCE),
                              ("Income Statement", "Test Co - Individual Statement of Profit or Loss for the year ended 31 December 2025", INCOME),
                              ("Cash Flows", "Test Co - Individual Statement of Cash Flows for the year ended 31 December 2025", CASHFLOW)):
        ws = wb.create_sheet(name)
        ws.append([title])
        ws.append([units_line] if units_line else [])
        ws.append(["", "Note", D25, D24])
        for label, note, a, b in rows:
            ws.append([label, note, a, b])
    wb.save(path)


def test_excel_end_to_end():
    path = os.path.join(tempfile.mkdtemp(), "test_co.xlsx")
    build(path)
    res = extract_document(path)
    assert res.page_map == {"balance": "Balance Sheet", "income": "Income Statement", "cashflow": "Cash Flows"}, res.page_map
    assert res.checks and len(res.checks) == 16 and all(c["ok"] for c in res.checks), [c for c in res.checks if not c["ok"]]
    cur = [d for d in res.drafts if d["current"]]
    assert {d["stmt_type"] for d in cur} == {"balance", "income", "cashflow"}
    assert all(d["unit"] == "thousands" and d["currency"] == "EGP" for d in res.drafts)
    assert all(d["period_end"] == "2025-12-31" and d["consolidation"] == "standalone" for d in cur)
    flows = {d["stmt_type"]: d for d in cur if d["stmt_type"] != "balance"}
    assert all(d["period_type"] == "annual" and d["period_start"] == "2025-01-01" for d in flows.values())
    got = {i["std_key"]: i["value"] for d in cur for i in d["items"]}
    exp = {"revenue": 900000, "cogs": 540000, "gross_profit": 360000, "operating_income": 260000, "interest_expense": 20000,
           "pretax_income": 240000, "tax_expense": 54000, "profit_for_period": 186000, "cash": 130000, "receivables": 200000,
           "inventory": 150000, "current_assets": 480000, "ppe_net": 600000, "total_assets": 1100000, "payables": 180000,
           "current_liabilities": 300000, "total_liabilities": 400000, "total_equity": 700000, "short_term_debt": 120000,
           "long_term_debt": 100000, "cfo": 230000, "cfi": -90000, "cff": -80000, "net_change_cash": 60000, "cash_end": 130000,
           "depreciation_amortization": 60000, "capex": 90000, "dividends_paid": 80000}
    for k, v in exp.items():
        assert got[k] == v, (k, got.get(k), v)
    # the prior-year column is also extracted (not current)
    prior = {i["std_key"]: i["value"] for d in res.drafts if not d["current"] and d["stmt_type"] == "balance" for i in d["items"]}
    assert prior["total_assets"] == 990000
    # the Note column (4, 5, 6 ...) must never be read as a value
    assert all(v >= 0 or k in ("cfi", "cff", "net_change_cash") for k, v in got.items())
    # saved through the service, the figures pass every validation rule with zero issues
    svc = DataCenterService(LocalStore(tempfile.mkdtemp()))
    doc, _ = svc.add_document("TEST.CA", "test_co.xlsx", open(path, "rb").read(), doc_type="annual")
    for d in cur:
        r = svc.save_statement(ticker="TEST.CA", kind="corporate", stmt_type=d["stmt_type"], period_type=d["period_type"],
                               period_end=d["period_end"], period_start=d["period_start"], consolidation=d["consolidation"],
                               currency=d["currency"], unit=d["unit"], items=d["items"], source_doc_id=doc["id"])
        assert r.issues == [], (d["stmt_type"], r.issues)
    assert svc.verified_for_model("TEST.CA") == []                    # nothing is verified automatically


def test_missing_units_is_flagged_not_assumed_silently():
    path = os.path.join(tempfile.mkdtemp(), "no_units.xlsx")
    build(path, units_line=None)
    res = extract_document(path)
    assert any("units are not stated" in w for w in res.warnings), res.warnings
    assert all(d["unit"] == "EGP" for d in res.drafts)


def test_unsupported_and_unrecognised_inputs():
    for name, exc in (("old.xls", "xls"), ("notes.docx", "Unsupported")):
        try:
            extract_document(os.path.join(tempfile.mkdtemp(), name))
            raise AssertionError("should have raised")
        except ValueError as e:
            assert exc in str(e)
    from openpyxl import Workbook
    p = os.path.join(tempfile.mkdtemp(), "blank.xlsx")
    wb = Workbook(); wb.active.append(["hello", 1, 2]); wb.save(p)
    assert extract_document(p).warnings and not extract_document(p).drafts


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn(); print("PASS", name)
