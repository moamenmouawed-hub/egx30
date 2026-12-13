import sys, tempfile
from datetime import date
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from datacenter.service import DataCenterService
from datacenter.stores import LocalStore
from datacenter.adapter_to_model import build_model_frames
from datacenter.schema import fields_for
from datacenter.validate import validate, errors

T = "SWDY.CA"

def inc(rev=1000, cogs=700, **kw):
    d = dict(revenue=rev, cogs=cogs, gross_profit=rev - cogs, operating_expenses=100, operating_income=rev - cogs - 100,
             interest_expense=20, pretax_income=180, tax_expense=40, profit_for_period=140, net_income=130)
    d.update(kw); return d

def bal(**kw):
    d = dict(cash=100, receivables=200, inventory=150, current_assets=500, ppe_net=600, total_assets=1200,
             payables=180, current_liabilities=300, short_term_debt=50, long_term_debt=250, total_liabilities=700,
             equity=450, total_equity=500)
    d.update(kw); return d

def cfs(**kw):
    d = dict(cfo=200, cfi=-120, cff=-40, net_change_cash=40, cash_end=100, depreciation_amortization=60, capex=130,
             dividends_paid=30)
    d.update(kw); return d

def items(d): return [dict(std_key=k, label_original=f"orig {k}", value=v) for k, v in d.items()]

def mk(svc, doc, stype, data, year=2023, unit="millions", basis="consolidated", ptype="annual", start=None):
    ps = None if stype == "balance" else (start or f"{year}-01-01")
    return svc.save_statement(ticker=T, kind="corporate", stmt_type=stype, period_type=ptype,
                              period_end=f"{year}-12-31", period_start=ps, consolidation=basis, currency="EGP",
                              unit=unit, items=items(data), source_doc_id=doc["id"], entered_by="t")

def fresh():
    svc = DataCenterService(LocalStore(tempfile.mkdtemp()))
    doc, _ = svc.add_document(T, "fs2023.pdf", b"%PDF fake", source_url="https://x/y", doc_type="annual")
    return svc, doc

def codes(res): return {i["code"] for i in res.issues}

def test_doc_dedupe():
    svc, doc = fresh()
    d2, created = svc.add_document(T, "copy.pdf", b"%PDF fake")
    assert not created and d2["id"] == doc["id"]
    assert svc.document_bytes(doc) == b"%PDF fake"

def test_clean_statements_have_no_errors():
    svc, doc = fresh()
    for st, d in (("income", inc()), ("balance", bal()), ("cashflow", cfs())):
        r = mk(svc, doc, st, d); assert not errors(r.issues), r.issues

def test_balance_check_catches_typo():
    svc, doc = fresh()
    r = mk(svc, doc, "balance", bal(total_assets=1210)); assert "BS001" in codes(r)

def test_cashflow_and_income_identities():
    svc, doc = fresh()
    assert "CF001" in codes(mk(svc, doc, "cashflow", cfs(net_change_cash=55)))
    assert "IS002" in codes(mk(svc, doc, "income", inc(profit_for_period=150)))
    assert "IS001" in codes(mk(svc, doc, "income", inc(gross_profit=999)))

def test_missing_required_and_zero_is_valid():
    svc, doc = fresh()
    d = bal(); d.pop("inventory")
    assert "MISS001" in codes(mk(svc, doc, "balance", d))
    assert not errors(mk(svc, doc, "balance", bal(inventory=0, current_assets=350, total_assets=1050,
                                                     total_liabilities=700, total_equity=350, equity=300)).issues)

def test_period_validation():
    svc, doc = fresh()
    assert "PER003" in codes(mk(svc, doc, "income", inc(), start="2023-07-01"))
    assert "PER002" in codes(svc.save_statement(ticker=T, kind="corporate", stmt_type="income", period_type="annual",
        period_end="2022-12-31", period_start=None, consolidation="consolidated", currency="EGP", unit="EGP",
        items=items(inc()), source_doc_id=doc["id"]))
    assert "PER004" in {i["code"] for i in validate(dict(stmt_type="balance", period_type="annual", period_end="2999-12-31",
        consolidation="consolidated", unit="EGP", currency="EGP", items=[], source_doc_id="x"), "corporate")}

def test_signs_and_source():
    svc, doc = fresh()
    assert "SIGN001" in codes(mk(svc, doc, "cashflow", cfs(capex=-130)))
    r = svc.save_statement(ticker=T, kind="corporate", stmt_type="balance", period_type="annual", period_end="2023-12-31",
        period_start=None, consolidation="consolidated", currency="EGP", unit="EGP", items=items(bal()), source_doc_id=None)
    assert "SRC001" in codes(r)

def test_draft_edit_duplicate_restatement_flow():
    svc, doc = fresh()
    r1 = mk(svc, doc, "income", inc()); assert r1.outcome == "created"
    assert mk(svc, doc, "income", inc()).outcome == "duplicate"
    # same figures in different units are the same data
    # identical figures expressed in another unit are the same data, not a restatement
    assert mk(svc, doc, "income", {k: v * 1000 for k, v in inc().items()}, unit="thousands").outcome == "duplicate"
    r2 = mk(svc, doc, "income", inc(rev=1010, cogs=700)); assert r2.outcome == "updated_draft" and r2.statement["id"] == r1.statement["id"]
    svc.verify(r1.statement["id"], "Ahmed", "corporate")
    r3 = mk(svc, doc, "income", inc(rev=1100, cogs=700))
    assert r3.outcome == "new_version" and r3.statement["version"] == 2 and "RST001" in codes(r3)
    assert any(c[0] == "revenue" for c in r3.changes)
    # pending restatement is NOT used; verified v1 still is
    used = svc.verified_for_model(T); assert len(used) == 1 and used[0]["version"] == 1
    svc.verify(r3.statement["id"], "Ahmed", "corporate")
    assert svc.verified_for_model(T)[0]["version"] == 2

def test_cannot_verify_with_errors_or_without_reviewer():
    svc, doc = fresh()
    r = mk(svc, doc, "balance", bal(total_assets=1210))
    for who in ("Ahmed", ""):
        try: svc.verify(r.statement["id"], who, "corporate"); assert False
        except ValueError: pass
    assert svc.verified_for_model(T) == []

def test_cross_statement_cash_warning():
    svc, doc = fresh()
    mk(svc, doc, "balance", bal())
    r = mk(svc, doc, "cashflow", cfs(cash_end=150)); assert "XS001" in codes(r)

def full_year(svc, doc, year, scale=1, unit="millions", basis="consolidated"):
    out = []
    for st, d in (("income", inc()), ("balance", bal()), ("cashflow", cfs())):
        r = mk(svc, doc, st, {k: v * scale for k, v in d.items()}, year=year, unit=unit, basis=basis)
        assert not errors(r.issues), r.issues
        svc.verify(r.statement["id"], "Ahmed", "corporate"); out.append(r)

def test_adapter_shapes_units_and_no_mixing():
    svc, doc = fresh()
    full_year(svc, doc, 2022); full_year(svc, doc, 2023, scale=1.1)
    full_year(svc, doc, 2021, basis="standalone")
    i, b, c, rep = build_model_frames(svc.verified_for_model(T))
    assert rep["basis"] == "consolidated" and rep["years"] == ["2022-12-31", "2023-12-31"]
    assert set(rep["bases_available"]) == {"consolidated", "standalone"}
    ts = sorted(i.columns)[-1]
    assert abs(i.loc["Total Revenue", ts] - 1100 * 1e6) < 1
    assert c.loc["Capital Expenditure", ts] < 0 and c.loc["Cash Dividends Paid", ts] < 0
    assert abs(i.loc["EBITDA", ts] - (200 + 60) * 1.1 * 1e6) < 1
    assert abs(c.loc["Free Cash Flow", ts] - (200 - 130) * 1.1 * 1e6) < 1
    assert abs(b.loc["Total Debt", ts] - 300 * 1.1 * 1e6) < 1
    s = build_model_frames(svc.verified_for_model(T), basis="standalone")
    assert s[3]["years"] == ["2021-12-31"]
    # contract: exactly how the existing app reads it
    import pandas as pd
    sr = i.loc["Total Revenue"].dropna(); sr.index = pd.to_datetime(sr.index).year
    assert list(sr.sort_index().index) == [2022, 2023]

def test_adapter_excludes_incomplete_unverified_and_non_egp():
    svc, doc = fresh()
    for st, d in (("income", inc()), ("balance", bal())):          # no cash flow
        r = mk(svc, doc, st, d); svc.verify(r.statement["id"], "A", "corporate")
    i, b, c, rep = build_model_frames(svc.verified_for_model(T))
    assert i.empty and rep["basis"] is None and any("cashflow" in e for e in rep["excluded"])
    mk(svc, doc, "cashflow", cfs())                                  # draft only -> still excluded
    assert build_model_frames(svc.verified_for_model(T))[0].empty

def test_bank_required_fields_differ():
    names = {f.key for f in fields_for("income", "bank")}
    assert "net_interest_income" in names and "gross_profit" not in names

def test_local_store_roundtrip_persists_on_disk():
    root = tempfile.mkdtemp()
    s1 = DataCenterService(LocalStore(root)); doc, _ = s1.add_document(T, "a.pdf", b"x")
    mk(s1, doc, "income", inc())
    s2 = DataCenterService(LocalStore(root))
    assert len(s2.all_statements(T)) == 1 and s2.documents(T)[0]["sha256"] == doc["sha256"]

if __name__ == "__main__":
    n = 0
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn(); n += 1; print("PASS", name)
    print(n, "tests passed")
