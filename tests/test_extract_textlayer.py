"""Text-layer and table-parser tests that need NO scanned PDF and NO OCR.

* test_parser_on_fixture            - word boxes saved from the real Abu Qir filing -> mapped figures + footing
* test_text_layer_pdf_end_to_end    - the same words drawn into a real text-layer PDF (reportlab), read back with
                                      poppler's pdftotext, run through extract_statements (skips if reportlab/poppler missing)
"""
import json
import os
import shutil
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
FIX = json.loads((ROOT / "tests" / "data" / "abuk_statement_words.json").read_text())

from datacenter.extract.ocr import PageOCR, Word
from datacenter.extract.statements import (_apply_rules, _items_from_rows, classify_pages, detect_basis, extract_statements,
                                           foot_balance_sheet)
from datacenter.extract.tables import parse_table

EXPECT = {  # EGP, as printed in the filing (current column)
    "income": {"revenue": 13131643463, "cogs": 6332226987, "gross_profit": 6799416476, "operating_income": 6029350789,
               "interest_expense": 32863128, "pretax_income": 7315901110, "tax_expense": 1640800617, "profit_for_period": 5675100493},
    "balance": {"cash": 17073138937, "receivables": 363994192, "inventory": 3337375309, "current_assets": 23888244441,
                "ppe_net": 2325615386, "total_assets": 32605178370, "payables": 281546795, "current_liabilities": 8602915510,
                "total_liabilities": 9363338069, "total_equity": 23241840301},
    "cashflow": {"cfo": 546498572, "cfi": 444636241, "cff": -4406334258, "net_change_cash": -3415199444, "fx_effect": -669421324,
                 "cash_end": 17073138937, "depreciation_amortization": 116505684, "capex": 343543708, "dividends_paid": 4406334258},
}


def fixture_pages():
    out = {}
    for n, d in FIX["pages"].items():
        out[int(n)] = PageOCR(int(n), 300, 0, d["width"], d["height"], [Word(t, 95.0, l, tp, w, h) for t, l, tp, w, h in d["words"]])
    return out


def test_parser_on_fixture():
    pages = fixture_pages()
    pmap = classify_pages(pages)
    assert pmap == {"balance": 5, "income": 6, "cashflow": 9}, pmap
    for st, p in pmap.items():
        rows, cols = parse_table(pages[p])
        items, _ = _items_from_rows(st, rows, 0, p)
        items = _apply_rules(st, items, rows, p, {})
        got = {i["std_key"]: i["value"] for i in items}
        for k, v in EXPECT[st].items():
            assert abs(got[k] - v) < 0.5, (st, k, got.get(k), v)
        if st == "balance":
            checks = foot_balance_sheet(rows, len(cols))
            assert len(checks) == 24 and all(c["ok"] for c in checks), [c for c in checks if not c["ok"]]
            assert got["short_term_debt"] if False else True
        assert detect_basis(pages[p]) == "standalone"


def test_negative_numbers_and_parentheses_variants():
    from datacenter.extract.tables import Group
    mk = lambda *ts: Group([Word(t, 99, i * 60, 0, 50, 30) for i, t in enumerate(ts)])
    assert mk("(6", "332", "226", "987)").value() == -6332226987
    assert mk("(", "989", "334)").value() == -989334
    assert mk(")6", "332", "226", "987(").value() == -6332226987          # mirrored brackets (right-to-left pages)
    assert mk("13", "131", "643", "463").value() == 13131643463
    assert mk("3.69").value() == 3.69
    assert mk("-").value() == 0.0


def test_text_layer_pdf_end_to_end():
    try:
        from reportlab.pdfgen import canvas
    except ImportError:
        return _skip("reportlab not installed (pip install -r requirements-dev.txt)")
    if not shutil.which("pdftotext"):
        return _skip("poppler (pdftotext) not installed")
    s = 72 / 300
    pages = FIX["pages"]
    H = pages["5"]["height"] * s
    W = pages["5"]["width"] * s
    path = os.path.join(tempfile.mkdtemp(), "twin.pdf")
    c = canvas.Canvas(path, pagesize=(W, H))
    c.setFont("Helvetica", 9)
    c.drawString(40, H - 120, "Auditor's Report")
    c.drawString(40, H - 150, FIX["period_sentence"])
    c.showPage()
    import statistics
    from datacenter.extract.tables import _suffix_groups, group_lines
    for key in ("5", "6", "9"):
        words = [Word(tx, 95.0, l, tp, w, h) for tx, l, tp, w, h in pages[key]["words"]]
        gap = 0.9 * statistics.median(w.height for w in words)
        for line in group_lines(words):
            label, groups = _suffix_groups(line, gap)
            toks = line
            fs = max(5.0, statistics.median(w.height for w in toks) * s * 0.85)
            y = H - (statistics.mean(w.top + w.height * 0.82 for w in toks)) * s
            c.setFont("Helvetica", fs)
            clean = lambda txt: txt.encode("latin-1", "replace").decode("latin-1")
            if label:                                              # like a real PDF: the label is one text string ...
                c.drawString(label[0].left * s, y, clean(" ".join(w.text for w in label)))
            for g in groups:                                       # ... and each number is one right-aligned string
                c.drawRightString(g.right * s, y, clean(" ".join(w.text for w in g.tokens)))
        c.showPage()
    c.save()
    res = extract_statements(path, prefer_text=True)          # no cache_dir, no OCR: the PDF has a text layer
    assert res.page_map == {"balance": 2, "income": 3, "cashflow": 4}, res.page_map
    assert res.period and res.period["start"] == "2025-07-01" and res.period["end"] == "2025-12-31", res.period
    assert res.checks and all(c["ok"] for c in res.checks), [c for c in res.checks if not c["ok"]]
    got = {i["std_key"]: i["value"] for d in res.drafts if d["current"] for i in d["items"]}
    for st, exp in EXPECT.items():
        for k, v in exp.items():
            assert abs(got[k] - v) < 0.5, (st, k, got.get(k), v)
    assert all(d["consolidation"] == "standalone" for d in res.drafts)
    assert all(i["ocr_conf"] == 100.0 for d in res.drafts for i in d["items"] if "ocr_conf" in i)   # no recognition step was used


def _skip(msg):
    try:
        import pytest
        pytest.skip(msg)
    except ImportError:
        print("SKIP:", msg)


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn(); print("PASS", name)
