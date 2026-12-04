"""Validation: the generic engine + ABUK profile must reproduce the original workbook's ABUK_Model values.

Self-contained: expected values are stored in tests/data/abuk_workbook_golden.json (read from the workbook's
calculated cells), so no external file is needed.
"""
import copy
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from drivermodel.engine import run_all
from drivermodel.profiles.abuk import PROFILE

GOLDEN = json.loads((ROOT / "tests" / "data" / "abuk_workbook_golden.json").read_text())


def close(a, b, tol=1e-6):
    return abs(a - b) <= tol * max(1.0, abs(b))


def workbook_profile():
    """Profile with the workbook's original (estimated) dividend/payables split, for exact comparison."""
    p = copy.deepcopy(PROFILE)
    p["constants"]["open_divpay"], p["constants"]["open_payables"] = 2500.0, 3859.298
    return p


def test_matches_workbook():
    r = run_all(workbook_profile())
    for scen, g in GOLDEN["scenarios"].items():
        res = r[scen]
        for t in range(6):
            for name in ("revenue", "ni", "ebitda", "cash", "equity", "fcff"):
                assert close(res.lines[name][t], g[name][t]), (scen, name, t, res.lines[name][t], g[name][t])
            assert close(res.fv_year_end[t], g["fv_year_end"][t]), (scen, "fv", t)
            assert res.lines["balance_check"][t] == 0, (scen, t)
        assert close(res.fv_today, g["fv_today"]), scen
        assert not res.warnings, res.warnings
    assert close(r["weighted_today"], GOLDEN["weighted_today"])
    for t in range(6):
        assert close(r["weighted_year_end"][t], GOLDEN["weighted_year_end"][t])


def test_sensitivities_match_static_table():
    for spec, expected in GOLDEN["sensitivities_base_fv_today"].items():
        key, sh = spec.split(":")
        v = run_all(workbook_profile(), {key: float(sh)})["base"].fv_today
        assert abs(v - expected) < 0.006, (spec, v, expected)       # workbook table is stored to 2 dp


def test_filing_split_of_dividends_payable_does_not_change_value():
    """Filing: dividends payable 3,170.8 (not 2,500). Total liabilities are unchanged, so fair value must not move."""
    a, b = run_all(workbook_profile()), run_all(PROFILE)
    for s in ("bear", "base", "bull"):
        assert abs(a[s].fv_today - b[s].fv_today) < 1e-6, s
        assert all(abs(x) < 0.01 for x in b[s].lines["balance_check"])
    assert abs(a["weighted_today"] - b["weighted_today"]) < 1e-6


def test_expression_evaluator_rejects_unsafe_code():
    from drivermodel.expr import evaluate
    for bad in ("__import__('os').system('echo hi')", "(1).__class__", "open('x')", "[1,2][0]"):
        try:
            evaluate(bad, {})
        except (ValueError, KeyError, TypeError, SyntaxError):
            continue
        raise AssertionError(f"unsafe expression accepted: {bad}")


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn(); print("PASS", name)
