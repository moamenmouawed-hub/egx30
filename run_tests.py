"""Run every test in an isolated process. Usage:  python run_tests.py   (no pytest needed)

Tests that need an external file or system tool (the Abu Qir PDF, Tesseract) print SKIP instead of failing.
Set EGX_TEST_PDF=/path/to/Abu-Qir-FS-as-of-31-12-2025-English-version.pdf to include the OCR tests (first run ~4 min).
"""
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SUITES = [
    "tests/test_structure.py",          # files, __init__.py, imports resolve, requirements declared
    "tests/test_datacenter.py",         # validation, versioning, restatements, adapter, local store
    "tests/test_drivermodel_abuk.py",   # engine reproduces the workbook; safe expression evaluator
    "tests/test_app_boot.py",           # executes the real egx30_app.py for every ticker
    "tests/smoke_ui.py",                # Data Center UI
    "tests/smoke_drivermodel_ui.py",    # Driver model UI for all catalog entities
    "tests/test_extract_textlayer.py",  # table parser + text-layer PDF path (no OCR, self-contained)
    "tests/test_extract_excel.py",      # Excel filings: units, dates, note column, validator
    "tests/test_extract_arabic.py",     # Arabic labels/digits and a synthetic right-to-left page
    "tests/smoke_extract_excel_ui.py",  # extraction panel on an Excel filing
    "tests/test_sources.py",            # retrieval: robots.txt, throttling, classification, dedupe, restatements, safety (local IR-site simulator)
    "tests/smoke_sources_ui.py",        # the Sources tab
    "tests/test_extract_juhayna.py",    # real English + Arabic text-layer filings must give identical figures
    "tests/smoke_extract_juhayna_ui.py",  # extraction panel on the Arabic release
    "tests/test_extract_abuk.py",       # OCR extraction on the real filing (skips if PDF/tools missing)
    "tests/smoke_extract_ui.py",        # OCR panel in the UI (skips if PDF missing)
]


def main() -> int:
    failed = []
    for s in SUITES:
        r = subprocess.run([sys.executable, s], cwd=ROOT, capture_output=True, text=True)
        tail = (r.stdout.strip().splitlines() or [""])[-1]
        status = "PASS" if r.returncode == 0 else "FAIL"
        if r.returncode == 0 and "SKIP" in r.stdout:
            status = "SKIP"
        print(f"{status:5s} {s:36s} {tail[:90]}")
        if r.returncode != 0:
            failed.append(s)
            print((r.stderr or r.stdout)[-1500:])
    print("\nALL TESTS PASSED" if not failed else f"\nFAILED: {failed}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
