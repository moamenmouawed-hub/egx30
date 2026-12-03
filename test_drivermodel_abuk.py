"""Validation: the generic engine + ABUK profile must reproduce the workbook's ABUK_Model values."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import openpyxl
from drivermodel.engine import run_all
from drivermodel.profiles.abuk import PROFILE

XL = Path("/mnt/user-data/uploads/EGX30_Financial_Model.xlsx")

def close(a, b, tol=1e-6):
    return abs(a - b) <= tol * max(1.0, abs(b))

def workbook_profile():
    """The profile with the workbook's original (estimated) dividend/payables split, for exact comparison."""
    import copy
    p = copy.deepcopy(PROFILE)
    p["constants"]["open_divpay"], p["constants"]["open_payables"] = 2500.0, 3859.298
    return p


def test_matches_workbook():
    m = openpyxl.load_workbook(XL, data_only=True)["ABUK_Model"]
    r = run_all(workbook_profile())
    # (scenario, first row of that block's 'Revenue total', net income, ebitda, cash, equity, fcff, fv year-end)
    blocks = {"bear": (69, 87, 81, 97, 105, 109, 117, 118), "base": (142, 160, 154, 170, 178, 182, 190, 191),
              "bull": (215, 233, 227, 243, 251, 255, 263, 264)}
    for scen, (rrev, rni, reb, rcash, req, rfcf, rfv, rtoday) in blocks.items():
        res = r[scen]
        for t in range(6):
            col = 3 + t
            for name, row in (("revenue", rrev), ("ni", rni), ("ebitda", reb), ("cash", rcash), ("equity", req),
                              ("fcff", rfcf)):
                assert close(res.lines[name][t], m.cell(row, col).value), (scen, name, t, res.lines[name][t], m.cell(row, col).value)
            assert close(res.fv_year_end[t], m.cell(rfv, col).value), (scen, "fv", t)
            assert res.lines["balance_check"][t] == 0, (scen, t, res.lines["balance_check"][t])
        assert close(res.fv_today, m.cell(rtoday, 2).value), (scen, res.fv_today, m.cell(rtoday, 2).value)
        assert not res.warnings, res.warnings
    assert close(r["weighted_today"], m["B8"].value)
    for t in range(6):
        assert close(r["weighted_year_end"][t], m.cell(8, 3 + t).value)

def test_sensitivities_match_static_table():
    m = openpyxl.load_workbook(XL, data_only=True)["ABUK_Model"]
    cases = [("urea", -0.10, 39), ("gas", -1.0, 40), ("fx", -0.10, 41), ("util", -0.05, 42),
             ("tbill", -0.02, 43), ("local_share", -0.10, 44)]
    for key, sh, row in cases:
        v = run_all(workbook_profile(), {key: sh})["base"].fv_today
        assert abs(v - m.cell(row, 3).value) < 0.006, (key, v, m.cell(row, 3).value)  # workbook table is stored to 2 dp

def test_filing_split_of_dividends_payable_does_not_change_value():
    """Filing: dividends payable 3,170.8 (not 2,500). Total liabilities are unchanged, so fair value must not move."""
    a, b = run_all(workbook_profile()), run_all(PROFILE)
    for s in ("bear", "base", "bull"):
        assert abs(a[s].fv_today - b[s].fv_today) < 1e-6, s
        assert all(abs(x) < 0.01 for x in b[s].lines["balance_check"])
    assert abs(a["weighted_today"] - b["weighted_today"]) < 1e-6


if __name__ == "__main__":
    test_matches_workbook(); print("PASS matches workbook (3 scenarios x 6 years x 7 lines + FV + weighting)")
    test_sensitivities_match_static_table(); print("PASS sensitivities match")
    test_filing_split_of_dividends_payable_does_not_change_value(); print("PASS filing dividends-payable split leaves value unchanged")
