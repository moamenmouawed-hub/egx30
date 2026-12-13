"""Arabic support, tested on strings and on a SYNTHETIC right-to-left page (labels on the right, Arabic-Indic digits).

Not covered here: Tesseract's Arabic recognition accuracy on a real scan (the 'ara' language pack is not installed in the
test sandbox). All Arabic drafts still need human review before verification.
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from datacenter.extract.labels_ar import map_label_ar
from datacenter.extract.labels_en import map_label
from datacenter.extract.ocr import PageOCR, Word
from datacenter.extract.statements import (_apply_rules, _items_from_rows, canonical_total, classify_pages, detect_basis,
                                           foot_balance_sheet)
from datacenter.extract.tables import detect_rtl, parse_table
from datacenter.extract.textnorm import norm_arabic, normalize_text

AR_DIGITS = str.maketrans("0123456789", "٠١٢٣٤٥٦٧٨٩")


def test_text_normalisation():
    assert normalize_text("١٣ ١٣١ ٦٤٣ ٤٦٣") == "13 131 643 463"
    assert normalize_text("٣٫٦٩") == "3.69" and normalize_text("١٬٠٠٠") == "1,000"
    assert normalize_text("\u200f123\u200e") == "123"
    assert norm_arabic("إجمالي  الأصولِ (٤)") == norm_arabic("اجمالي الاصول")
    assert norm_arabic("مُجمل الربح") == "مجمل الربح"


def test_label_mapping_arabic_and_negatives_stay_unmapped():
    cases = [("income", "إيرادات التشغيل", "revenue"), ("income", "تكلفة المبيعات", "cogs"), ("income", "مُجمل الربح", "gross_profit"),
             ("income", "صافي ربح الفترة قبل ضرائب الدخل (٣٢)", "pretax_income"), ("income", "صافي ربح الفترة", "profit_for_period"),
             ("balance", "إجمالي الأصول", "total_assets"), ("balance", "إجمالى الاصول", "total_assets"),
             ("balance", "إجمالي الأصول المتداولة", "current_assets"), ("balance", "عملاء وأوراق قبض", "receivables"),
             ("balance", "إجمالي حقوق الملكية", "total_equity"), ("balance", "قروض قصيرة الأجل", "short_term_debt"),
             ("cashflow", "صافي التدفقات النقدية الناتجة من أنشطة التشغيل", "cfo"),
             ("cashflow", "مدفوعات لاقتناء أصول ثابتة ومشروعات تحت التنفيذ", "capex")]
    for st, label, key in cases:
        hit = map_label(st, label)                                   # the English entry point routes Arabic labels
        assert hit and hit[0] == key, (label, hit)
    for st, label in (("balance", "إجمالي الأصول غير المتداولة"), ("balance", "إجمالي الالتزامات غير المتداولة"),
                      ("income", "إيرادات أخرى")):
        assert map_label(st, label) is None, label                   # a dropped/added word must never match another item


def test_canonical_totals_arabic():
    want = {"إجمالي الأصول غير المتداولة": "total non-current assets", "إجمالي الأصول المتداولة": "total current assets",
            "إجمالي الأصول": "total assets", "إجمالي حقوق الملكية": "total equity",
            "إجمالي الالتزامات غير المتداولة": "total non-current liabilities", "إجمالي الالتزامات المتداولة": "total current liabilities",
            "إجمالي الالتزامات": "total liabilities", "إجمالي حقوق الملكية والالتزامات": "total equity and liabilities",
            "المخزون": None, "Total assets": "total assets"}
    for label, name in want.items():
        assert canonical_total(label) == name, (label, canonical_total(label))


BS = [  # Arabic label, note, current, prior
    ("الأصول الثابتة", None, 600000, 540000), ("أصول غير ملموسة", None, 20000, 18000),
    ("إجمالي الأصول غير المتداولة", None, 620000, 558000), ("المخزون", None, 150000, 135000),
    ("عملاء وأوراق قبض", None, 200000, 180000), ("النقدية وما في حكمها", None, 130000, 117000),
    ("إجمالي الأصول المتداولة", None, 480000, 432000), ("إجمالي الأصول", None, 1100000, 990000),
    ("رأس المال المصدر", None, 300000, 270000), ("الأرباح المحتجزة", None, 400000, 360000),
    ("إجمالي حقوق الملكية", None, 700000, 630000), ("قروض طويلة الأجل", None, 100000, 90000),
    ("إجمالي الالتزامات غير المتداولة", None, 100000, 90000), ("موردون وأوراق دفع", None, 180000, 162000),
    ("قروض قصيرة الأجل", None, 120000, 108000), ("إجمالي الالتزامات المتداولة", None, 300000, 270000),
    ("إجمالي الالتزامات", None, 400000, 360000), ("إجمالي حقوق الملكية والالتزامات", None, 1100000, 990000)]


def _number_words(n, right, y, h=36):
    """Digits grouped in threes, printed left-to-right inside the number, right-aligned at `right` (Arabic-Indic digits)."""
    s = f"{n:,}".replace(",", " ")
    groups = s.split(" ")
    words, x = [], right
    for g in reversed(groups):
        w = 13 * len(g)
        x -= w
        words.append(Word(g.translate(AR_DIGITS), 95.0, int(x), y, w, h))
        x -= 12
    return words


def _label_words(label, right, y, h=36):
    words, x = [], right
    for tok in label.split():                                          # first word of the label is the right-most one
        w = 16 * len(tok)
        x -= w
        words.append(Word(tok, 95.0, int(x), y, w, h))
        x -= 18
    return words


def rtl_page():
    words = _label_words("قائمة المركز المالي المستقلة", 2300, 150)
    words += _label_words("الأصول", 2300, 230)
    y = 300
    for label, _, cur, prior in BS:
        words += _label_words(label, 2300, y) + _number_words(cur, 1500, y) + _number_words(prior, 1000, y)
        y += 60
    return PageOCR(1, 300, 0, 2500, 3500, words)


def test_right_to_left_page_end_to_end():
    pg = rtl_page()
    assert detect_rtl(pg.words)
    assert classify_pages({1: pg}) == {"balance": 1}
    assert detect_basis(pg) == "standalone"
    rows, cols = parse_table(pg)
    assert len(cols) == 2
    items, unmapped = _items_from_rows("balance", rows, 0, 1)
    items = _apply_rules("balance", items, rows, 1, {})
    got = {i["std_key"]: i["value"] for i in items}
    want = {"ppe_net": 600000, "inventory": 150000, "receivables": 200000, "cash": 130000, "current_assets": 480000,
            "total_assets": 1100000, "total_equity": 700000, "long_term_debt": 100000, "payables": 180000,
            "short_term_debt": 120000, "current_liabilities": 300000, "total_liabilities": 400000}
    for k, v in want.items():
        assert got[k] == v, (k, got.get(k), v)
    prior, _ = _items_from_rows("balance", rows, 1, 1)
    assert {i["std_key"]: i["value"] for i in prior}["total_assets"] == 990000
    checks = foot_balance_sheet(rows, len(cols))
    assert len(checks) == 16 and all(c["ok"] for c in checks), [c for c in checks if not c["ok"]]
    listed = [l for _, l, _ in unmapped]                                # unmapped rows are listed for the reviewer, never lost
    assert "أصول غير ملموسة" in listed and "رأس المال المصدر" in listed and "إجمالي الأصول غير المتداولة" in listed


def test_english_pages_are_not_mistaken_for_rtl():
    import json
    fx = json.loads((ROOT / "tests" / "data" / "abuk_statement_words.json").read_text())
    for d in fx["pages"].values():
        words = [Word(t, 95.0, l, tp, w, h) for t, l, tp, w, h in d["words"]]
        assert not detect_rtl(words)


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn(); print("PASS", name)
