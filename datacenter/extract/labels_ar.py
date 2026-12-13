"""Arabic label -> standard line item (same structure as labels_en).

Labels are normalised (diacritics and tatweel removed, alef/yaa/taa-marbuta unified) before matching, then matched
exactly or word-by-word fuzzily. Rows that do not match are returned to the reviewer, never guessed.
NOTE: validated on strings and synthetic right-to-left layouts only - not yet on a real scanned Arabic filing.
"""
from __future__ import annotations

import difflib

from .textnorm import norm_arabic

A, N = "abs", "as_is"

_RAW = {
    "income": {
        "ايرادات التشغيل": ("revenue", N), "الايرادات": ("revenue", N), "ايرادات": ("revenue", N), "صافي المبيعات": ("revenue", N),
        "المبيعات": ("revenue", N), "ايرادات النشاط": ("revenue", N), "صافي الايرادات": ("revenue", N),
        "تكلفه المبيعات": ("cogs", A), "تكلفه الايرادات": ("cogs", A), "تكلفه النشاط": ("cogs", A),
        "مجمل الربح": ("gross_profit", N), "اجمالي الربح": ("gross_profit", N), "مجمل الربح او الخساره": ("gross_profit", N),
        "ربح التشغيل": ("operating_income", N), "ارباح التشغيل": ("operating_income", N), "الربح التشغيلي": ("operating_income", N),
        "نتيجه التشغيل": ("operating_income", N),
        "تكاليف التمويل": ("interest_expense", A), "مصروفات تمويليه": ("interest_expense", A), "فوائد مدينه": ("interest_expense", A),
        "مصروفات فوائد": ("interest_expense", A), "تكلفه التمويل": ("interest_expense", A),
        "صافي ربح الفتره قبل ضرائب الدخل": ("pretax_income", N), "صافي الربح قبل ضريبه الدخل": ("pretax_income", N),
        "الربح قبل الضريبه": ("pretax_income", N), "صافي ربح العام قبل ضرائب الدخل": ("pretax_income", N),
        "صافي ربح السنه قبل ضرائب الدخل": ("pretax_income", N), "الربح قبل ضريبه الدخل": ("pretax_income", N),
        "ضرائب الدخل": ("tax_expense", A), "ضريبه الدخل": ("tax_expense", A), "مصروف ضريبه الدخل": ("tax_expense", A),
        "مصروفات ضريبه الدخل": ("tax_expense", A),
        "صافي ربح الفتره": ("profit_for_period", N), "صافي ربح العام": ("profit_for_period", N), "صافي ربح السنه": ("profit_for_period", N),
        "صافي الربح": ("profit_for_period", N), "ربح الفتره": ("profit_for_period", N), "ربح العام": ("profit_for_period", N),
        "نصيب السهم في الارباح": ("eps", N), "ربحيه السهم": ("eps", N), "نصيب السهم من الارباح": ("eps", N),
    },
    "balance": {
        "نقديه وما في حكمها": ("cash", N), "النقديه وما في حكمها": ("cash", N), "النقديه بالصندوق ولدي البنوك": ("cash", N),
        "نقديه بالبنوك والصندوق": ("cash", N),
        "عملاء واوراق قبض": ("receivables", N), "العملاء واوراق القبض": ("receivables", N), "عملاء": ("receivables", N),
        "المدينون التجاريون": ("receivables", N), "عملاء وارصده مدينه اخري": ("receivables", N),
        "المخزون": ("inventory", N), "مخزون": ("inventory", N),
        "اجمالي الاصول المتداوله": ("current_assets", N), "مجموع الاصول المتداوله": ("current_assets", N),
        "الاصول الثابته": ("ppe_net", N), "اصول ثابته": ("ppe_net", N), "الاصول الثابته بالصافي": ("ppe_net", N),
        "اجمالي الاصول": ("total_assets", N), "مجموع الاصول": ("total_assets", N),
        "موردون واوراق دفع": ("payables", N), "الموردون واوراق الدفع": ("payables", N), "موردون": ("payables", N),
        "اجمالي الالتزامات المتداوله": ("current_liabilities", N), "مجموع الالتزامات المتداوله": ("current_liabilities", N),
        "اجمالي الالتزامات": ("total_liabilities", N), "مجموع الالتزامات": ("total_liabilities", N),
        "اجمالي حقوق الملكيه": ("total_equity", N), "مجموع حقوق الملكيه": ("total_equity", N),
        "اجمالي حقوق المساهمين": ("total_equity", N),
        "قروض قصيره الاجل": ("short_term_debt", N), "قروض وتسهيلات قصيره الاجل": ("short_term_debt", N),
        "قروض طويله الاجل": ("long_term_debt", N), "قروض وتسهيلات طويله الاجل": ("long_term_debt", N),
    },
    "cashflow": {
        "صافي التدفقات النقديه الناتجه من انشطه التشغيل": ("cfo", N), "صافي التدفقات النقديه من انشطه التشغيل": ("cfo", N),
        "صافي النقديه الناتجه من انشطه التشغيل": ("cfo", N),
        "صافي التدفقات النقديه الناتجه من انشطه الاستثمار": ("cfi", N), "صافي التدفقات النقديه من انشطه الاستثمار": ("cfi", N),
        "صافي النقديه المستخدمه في انشطه الاستثمار": ("cfi", N),
        "صافي التدفقات النقديه الناتجه من انشطه التمويل": ("cff", N), "صافي التدفقات النقديه من انشطه التمويل": ("cff", N),
        "صافي النقديه المستخدمه في انشطه التمويل": ("cff", N),
        "صافي التغير في النقديه وما في حكمها": ("net_change_cash", N), "صافي التغيير في النقديه وما في حكمها": ("net_change_cash", N),
        "اثر التغير في اسعار الصرف": ("fx_effect", N), "تاثير التغير في اسعار الصرف": ("fx_effect", N),
        "النقديه وما في حكمها في نهايه الفتره": ("cash_end", N), "النقديه وما في حكمها في اخر الفتره": ("cash_end", N),
        "النقديه وما في حكمها في نهايه العام": ("cash_end", N), "النقديه وما في حكمها اخر العام": ("cash_end", N),
        "اهلاك الاصول الثابته واستهلاك الاصول غير الملموسه": ("depreciation_amortization", N),
        "الاهلاك والاستهلاك": ("depreciation_amortization", N), "اهلاك واستهلاك": ("depreciation_amortization", N),
        "مدفوعات لشراء اصول ثابته": ("capex", A), "مدفوعات لاقتناء اصول ثابته": ("capex", A),
        "مدفوعات لاقتناء اصول ثابته ومشروعات تحت التنفيذ": ("capex", A), "شراء اصول ثابته": ("capex", A),
        "توزيعات ارباح مدفوعه للمساهمين": ("dividends_paid", A), "توزيعات الارباح المدفوعه": ("dividends_paid", A),
        "توزيعات ارباح مدفوعه": ("dividends_paid", A),
    },
}
# keys are normalised once with the same function applied to document labels
_RAW["income"].update({
    "نتائج انشطه التشغيل": ("operating_income", N), "نتائج التشغيل": ("operating_income", N),
    "صافي المصروفات التمويليه": ("interest_expense", A), "صافي ربح العام قبل ضريبه الدخل": ("pretax_income", N),
    "الضريبه المؤجله": ("tax_expense", A), "نصيب مساهمي الشركه القابضه": ("net_income", N),
    "نصيب مساهمي الشركه الام": ("net_income", N)})
_RAW["balance"].update({
    "عملاء وارصده مدينه اخري": ("receivables", N), "الاصول المتداوله": ("current_assets", N),
    "حقوق الملكيه لمساهمي الشركه الام": ("equity", N), "حقوق الملكيه": ("total_equity", N),
    "دائنون وارصده دائنه اخري": ("payables", N), "الالتزامات المتداوله": ("current_liabilities", N)})
_RAW["cashflow"].update({
    "اهلاك الاصول الثابته": ("depreciation_amortization", N),
    "صافي التدفقات النقديه الناتجه من الانشطه التشغيليه": ("cfo", N),
    "صافي التدفقات النقديه المستخدمه في الانشطه الاستثماريه": ("cfi", N),
    "صافي التدفقات النقديه الناتجه من المستخدمه في الانشطه التمويليه": ("cff", N),
    "التغير في النقديه وما في حكمها خلال السنه": ("net_change_cash", N), "التغير في النقديه وما في حكمها خلال الفتره": ("net_change_cash", N),
    "اثر التغير في فروق العمله": ("fx_effect", N), "النقديه وما في حكمها في ديسمبر": ("cash_end", N),
    "اقتناء اصول ثابته ومشروعات تحت التنفيذ": ("capex", A)})
MAPS_AR = {st: {norm_arabic(k): v for k, v in d.items()} for st, d in _RAW.items()}
CONTEXT_AR = {"balance": {
    (norm_arabic("قروض"), "non current liabilities"): ("long_term_debt", N),
    (norm_arabic("قروض"), "current liabilities"): ("short_term_debt", N),
    (norm_arabic("تسهيلات ائتمانية"), "current liabilities"): ("short_term_debt", N)}}
PREFIX_AR = {"income": [(norm_arabic("نصيب السهم"), "eps"), (norm_arabic("ربحية السهم"), "eps")]}
NOTES_AR = {norm_arabic("صافي المصروفات التمويلية"): "Net finance cost (finance income netted off) - not gross interest expense. Confirm.",
            norm_arabic("اهلاك الاصول الثابتة"): "Depreciation of fixed assets only; other amortisation lines are not included. Confirm."}


TITLES_AR = {
    "balance": [norm_arabic(x) for x in ("قائمة المركز المالي", "قائمة المركز المالى", "الميزانية")],
    "income": [norm_arabic(x) for x in ("قائمة الأرباح أو الخسائر", "قائمة الدخل", "قائمة الأرباح والخسائر", "قائمة الارباح او الخسائر")],
    "cashflow": [norm_arabic(x) for x in ("قائمة التدفقات النقدية", "التدفقات النقدية")],
}
SIGNALS_AR = {
    "balance": ((norm_arabic("إجمالي الأصول"), norm_arabic("حقوق الملكية")), (norm_arabic("مجموع الأصول"), norm_arabic("حقوق الملكية"))),
    "income": ((norm_arabic("مجمل الربح"), norm_arabic("ضريبة الدخل")), (norm_arabic("مجمل الربح"), norm_arabic("ضرائب الدخل"))),
    "cashflow": ((norm_arabic("أنشطة التشغيل"), norm_arabic("أنشطة الاستثمار"), norm_arabic("أنشطة التمويل")),),
}


def map_label_ar(stmt_type: str, label: str, section: str | None = None):
    """Return (std_key, transform, how, note) or None. `section` is the balance-sheet section (English key)."""
    table = MAPS_AR[stmt_type]
    n = norm_arabic(label)
    ctx = CONTEXT_AR.get(stmt_type, {}).get((n, section or ""))
    if ctx:
        return (*ctx, "section", None)
    if n in table:
        return (*table[n], "exact", NOTES_AR.get(n))
    for prefix, key in PREFIX_AR.get(stmt_type, []):
        if n.startswith(prefix):
            return (key, N, "prefix", None)
    wa = n.split()
    best = None
    for k in table:
        wb = k.split()
        if len(wa) == len(wb) and all(x == y or difflib.SequenceMatcher(None, x, y).ratio() >= 0.8 for x, y in zip(wa, wb)):
            score = difflib.SequenceMatcher(None, n, k).ratio()
            if best is None or score > best[0]:
                best = (score, k)
    if best:
        return (*table[best[1]], f"fuzzy:{best[1]}", None)
    return None
