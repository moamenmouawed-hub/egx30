"""Static audit: required files, package __init__.py files, and that every import in the project resolves
(first-party modules exist; third-party modules are declared in requirements.txt)."""
import ast
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FIRST_PARTY = {"datacenter", "drivermodel", "_stubs", "test_datacenter", "test_app_boot"}
PIP_NAME = {"PIL": "pillow", "yfinance": "yfinance", "streamlit": "streamlit", "numpy": "numpy", "pandas": "pandas",
            "plotly": "plotly", "openpyxl": "openpyxl", "supabase": "supabase", "pytest": "pytest"}
REQUIRED_FILES = [
    "egx30_app.py", "requirements.txt", "requirements-dev.txt", "packages.txt", "supabase_schema.sql", "README.md",
    ".gitignore", ".streamlit/secrets.toml.example", ".streamlit/config.toml", "run_tests.py", "conftest.py", "pytest.ini",
    "datacenter/__init__.py", "datacenter/schema.py", "datacenter/validate.py", "datacenter/stores.py",
    "datacenter/service.py", "datacenter/adapter_to_model.py", "datacenter/ui.py",
    "datacenter/extract/__init__.py", "datacenter/extract/ocr.py", "datacenter/extract/tables.py",
    "datacenter/extract/labels_en.py", "datacenter/extract/labels_ar.py", "datacenter/extract/textnorm.py",
    "datacenter/extract/statements.py", "datacenter/extract/notes.py", "datacenter/extract/excel.py", "datacenter/extract/document.py", "datacenter/extract/segments.py",
    "datacenter/sources/__init__.py", "datacenter/sources/http.py", "datacenter/sources/classify.py", "datacenter/sources/links.py",
    "datacenter/sources/adapters.py", "datacenter/sources/registry.py", "datacenter/sources/discovery.py", "datacenter/sources/run.py",
    ".github/workflows/retrieve-filings.yml", "tests/test_sources.py", "tests/smoke_sources_ui.py",
    "drivermodel/__init__.py", "drivermodel/expr.py", "drivermodel/macro.py", "drivermodel/engine.py",
    "drivermodel/catalog.py", "drivermodel/ui.py", "drivermodel/profiles/__init__.py", "drivermodel/profiles/abuk.py",
    "tests/data/abuk_workbook_golden.json", "tests/data/abuk_statement_words.json",
    "tests/test_extract_textlayer.py", "tests/test_extract_excel.py", "tests/test_extract_arabic.py",
    "tests/smoke_extract_excel_ui.py", "tests/smoke_extract_juhayna_ui.py", "tests/test_extract_juhayna.py",
    "tests/data/juhayna_fy25_en.pdf", "tests/data/juhayna_fy25_ar.pdf",
]


def _py_files():
    return [p for p in ROOT.rglob("*.py") if not any(part in ("__pycache__", ".datacenter_local") for part in p.parts)]


def _declared():
    names = set()
    for f in ("requirements.txt", "requirements-dev.txt"):
        for line in (ROOT / f).read_text().splitlines():
            line = line.split("#")[0].strip()
            if line and not line.startswith("-"):
                names.add(line.replace(">", "=").replace("<", "=").split("=")[0].strip().lower())
    return names


def test_required_files_exist():
    missing = [f for f in REQUIRED_FILES if not (ROOT / f).exists()]
    assert not missing, f"missing files: {missing}"


def test_every_package_directory_has_init():
    for pkg in ("datacenter", "drivermodel"):
        for d in [ROOT / pkg, *[x for x in (ROOT / pkg).rglob("*") if x.is_dir() and "__pycache__" not in x.parts]]:
            if any(f.suffix == ".py" for f in d.iterdir()):
                assert (d / "__init__.py").exists(), f"{d.relative_to(ROOT)} has Python files but no __init__.py"


def test_all_imports_resolve():
    declared, problems = _declared(), []
    for f in _py_files():
        tree = ast.parse(f.read_text(), filename=str(f))
        pkg_dir = f.parent
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom) and node.level:            # relative import: target must exist
                base = pkg_dir
                for _ in range(node.level - 1):
                    base = base.parent
                target = base / (node.module.replace(".", "/") if node.module else "")
                ok = target.with_suffix(".py").exists() or (target / "__init__.py").exists() or \
                     (node.module is None and all((base / a.name).with_suffix(".py").exists() or (base / a.name / "__init__.py").exists()
                                                   for a in node.names))
                if not ok:
                    problems.append(f"{f.relative_to(ROOT)}: unresolved relative import {'.' * node.level}{node.module or ''}")
                continue
            mods = []
            if isinstance(node, ast.Import):
                mods = [a.name for a in node.names]
            elif isinstance(node, ast.ImportFrom) and node.module:
                mods = [node.module]
            for m in mods:
                top = m.split(".")[0]
                if top in sys.stdlib_module_names:
                    continue
                if top in FIRST_PARTY or (ROOT / top).is_dir() or (ROOT / f"{top}.py").exists() or (ROOT / "tests" / f"{top}.py").exists():
                    sub = ROOT.joinpath(*m.split("."))
                    if top in ("datacenter", "drivermodel") and not (sub.with_suffix(".py").exists() or (sub / "__init__.py").exists()):
                        problems.append(f"{f.relative_to(ROOT)}: first-party module '{m}' does not exist")
                    continue
                if PIP_NAME.get(top, top).lower() not in declared:
                    problems.append(f"{f.relative_to(ROOT)}: '{m}' is not declared in requirements")
    assert not problems, "\n".join(problems)


def test_package_exports_used_by_the_app_exist():
    src = (ROOT / "egx30_app.py").read_text()
    assert "from datacenter import official_frames, render_data_center" in src
    assert "from drivermodel.ui import render_driver_model" in src
    ui = (ROOT / "datacenter" / "ui.py").read_text()
    assert "def official_frames" in ui and "def render_data_center" in ui
    assert "def render_driver_model" in (ROOT / "drivermodel" / "ui.py").read_text()


def test_no_deprecated_streamlit_arguments():
    """use_container_width was deprecated (width="stretch" / "content" replaces it) and spams the Cloud logs."""
    bad = [str(f.relative_to(ROOT)) for f in _py_files() if f.name != "test_structure.py" and "use_container_width" in f.read_text()]
    assert not bad, f"replace use_container_width with width='stretch' in: {bad}"


def test_streamlit_version_floor_matches_api_used():
    reqs = (ROOT / "requirements.txt").read_text().lower()
    assert "streamlit>=1.50" in reqs.replace(" ", "")


def test_scheduled_retrieval_workflow_is_wired_correctly():
    wf = (ROOT / ".github" / "workflows" / "retrieve-filings.yml").read_text()
    for needle in ("cron:", "workflow_dispatch", "python -m datacenter.sources.run", "secrets.SUPABASE_URL", "secrets.SUPABASE_KEY",
                   "poppler-utils", "tesseract-ocr-ara", "pip install -r requirements.txt"):
        assert needle in wf, needle
    assert "SUPABASE_KEY:" in wf and "ghp_" not in wf and "eyJ" not in wf          # secrets come from GitHub, never inline
    sql = (ROOT / "supabase_schema.sql").read_text()
    assert "dc_kv" in sql and "dc_documents" in sql and "dc_statements" in sql


def test_retrieval_uses_only_the_standard_library_for_http():
    for f in (ROOT / "datacenter" / "sources").glob("*.py"):
        src = f.read_text()
        assert "import requests" not in src and "import httpx" not in src and "import bs4" not in src, f.name


def test_secrets_are_not_committed():
    gi = (ROOT / ".gitignore").read_text()
    assert ".streamlit/secrets.toml" in gi
    assert not (ROOT / ".streamlit" / "secrets.toml").exists()
    example = (ROOT / ".streamlit" / "secrets.toml.example").read_text()
    assert "YOUR-" in example                      # placeholders only, never real keys


def test_every_catalog_entity_is_known_to_the_app():
    sys.path.insert(0, str(ROOT))
    from drivermodel.catalog import CATALOG
    import re
    app = set(re.findall(r'"([A-Z]{3,5}\.CA)":', (ROOT / "egx30_app.py").read_text()))
    assert app <= set(CATALOG), f"app tickers without a driver catalog entry: {sorted(app - set(CATALOG))}"


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn(); print("PASS", name)
