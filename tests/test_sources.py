"""Filing retrieval, tested offline against a local web server that behaves like a company investor-relations site."""
import contextlib
import io
import json
import os
import sys
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))

from datacenter.service import DataCenterService
from datacenter.sources.classify import classify
from datacenter.sources.discovery import discover
from datacenter.sources.http import Blocked, PoliteSession
from datacenter.sources.registry import BANK_TICKERS, NAMES, SourceConfig, coverage, load_config, save_override
from datacenter.stores import LocalStore

EN = (ROOT / "tests" / "data" / "juhayna_fy25_en.pdf").read_bytes()
AR = (ROOT / "tests" / "data" / "juhayna_fy25_ar.pdf").read_bytes()
T = "JUFO.CA"


def xlsx_bytes():
    import test_extract_excel as X
    p = os.path.join(tempfile.mkdtemp(), "fs.xlsx")
    X.build(p)
    return open(p, "rb").read()


INDEX = """<html><body><nav><a href="/about/">About us</a></nav>
<a href="/files/4Q25-Earnings-Release-English-Final-version.pdf">FY25 Earnings Release (English)</a>
<a href="/files/ER-FY25-ARB-Final_.pdf">تقرير نتائج الأعمال</a>
<a href="/files/Investor-Presentation-FY25.pdf">Investor presentation</a>
<a href="/files/sustainability-report-2025.pdf">Sustainability report</a>
<a href="/private/secret-FS-FY24.pdf">FY24 Financial Statements</a>
<a href="/files/fake-FY24-financial-statements.pdf">FY24 Financial Statements</a>
<a href="/files/missing-FY23-financial-statements.pdf">FY23 Financial Statements</a>
<a href="/files/huge-FY22-financial-statements.pdf">FY22 Financial Statements</a>
<a href="/investors/results/">Quarterly results</a></body></html>"""


def make_routes():
    pdf_stub = b"%PDF-1.4\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF"
    return {
        "/robots.txt": (200, "text/plain", b"User-agent: *\nDisallow: /private/\n"),
        "/investors/": (200, "text/html; charset=utf-8", INDEX.encode()),
        "/investors/results/": (200, "text/html", b'<a href="FS-FY25-Test-Co.xlsx">Financial statements FY25 (Excel)</a>'),
        "/files/4Q25-Earnings-Release-English-Final-version.pdf": (200, "application/pdf", EN),
        "/files/ER-FY25-ARB-Final_.pdf": (200, "application/pdf", AR),
        "/files/Investor-Presentation-FY25.pdf": (200, "application/pdf", pdf_stub),
        "/files/sustainability-report-2025.pdf": (200, "application/pdf", pdf_stub),
        "/private/secret-FS-FY24.pdf": (200, "application/pdf", pdf_stub),
        "/files/fake-FY24-financial-statements.pdf": (200, "text/html", b"<html>please log in</html>"),
        "/investors/results/FS-FY25-Test-Co.xlsx": (200, "application/octet-stream", xlsx_bytes()),
        "/files/huge-FY22-financial-statements.pdf": (200, "application/pdf", b"%PDF" + b"0" * 3_000_000),
    }


@contextlib.contextmanager
def serve(routes=None):
    routes = routes if routes is not None else make_routes()
    log = []

    class H(BaseHTTPRequestHandler):
        def do_GET(self):
            log.append(self.path)
            status, ctype, body = routes.get(self.path, (404, "text/plain", b"not found"))
            self.send_response(status)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            try:
                self.wfile.write(body)
            except (BrokenPipeError, ConnectionResetError):        # the client refused an oversized file mid-way: expected
                pass

        def log_message(self, *a):
            pass

    srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        yield f"http://127.0.0.1:{srv.server_address[1]}", log, routes
    finally:
        srv.shutdown()
        srv.server_close()


def session(**kw):
    kw.setdefault("min_interval", 0)
    kw.setdefault("allow_private", True)            # tests talk to localhost
    kw.setdefault("sleep", lambda s: None)
    kw.setdefault("max_bytes", 2_000_000)
    return PoliteSession(**kw)


def fresh():
    return DataCenterService(LocalStore(tempfile.mkdtemp()))


def configured(svc, base):
    save_override(svc, T, [base + "/investors/"], [])


# ----------------------------------------------------------------------------------------------------------------- tests
def test_classification_of_real_file_names():
    cases = {
        "https://www.juhayna.com/app/uploads/2025/08/1755119574_355_792576_juhayna1h25earningsrelease.pdf": ("earnings_release", "semiannual", "1H2025", None, "2025-08-13"),
        "https://www.juhayna.com/app/uploads/2025/11/1762723654_210_759176_juhayna9m25earningsreleaseenglish.pdf": ("earnings_release", "nine_month", "9M2025", "en", "2025-11-09"),
        "https://juhayna.com/app/uploads/2025/03/1742945270_652_729111_fy24earningreleaseenglish.pdf": ("earnings_release", "annual", "FY2024", "en", "2025-03-25"),
        "https://juhayna.com/app/uploads/2024/06/1717312967_977_713365_er1q24eng.pdf": ("earnings_release", "quarterly", "1Q2024", "en", "2024-06-02"),
        "https://x.com/4Q25-Earnings-Release-English-Final-version.pdf": ("earnings_release", "quarterly", "4Q2025", "en", None),
        "https://x.com/ER-FY25-ARB-Final_.pdf": ("earnings_release", "annual", "FY2025", "ar", None),
        "https://x.com/Abu-Qir-FS-as-of-31-12-2025-English-version.pdf": ("statements", "other", "2025-12-31", "en", None),
        "https://www.cibeg.com/-/media/project/downloads/investor-relations/ir-library/earning-releases/2026/3q26-press-release.pdf": ("earnings_release", "quarterly", "3Q2026", None, None),
        "https://talaatmoustafa.com/upload/Consolidated%20financial%20statements%20for%20the%20year%20ended%2031-12-2025-English.pdf": ("statements", "annual", "2025-12-31", "en", None),
        "https://talaatmoustafa.com/Upload/TMG%20Holding%209M26%20ER%20-%20EN%20-%20vF.pdf": ("earnings_release", "nine_month", "9M2026", "en", None),
        "https://talaatmoustafa.com/upload/TMG%20Holding%20FY25%20ER%20-%20AR.pdf": ("earnings_release", "annual", "FY2025", "ar", None),
        "https://www.elsewedyelectric.com/media/5098/elsewedy-electric-er-2q2023-en.pdf": ("earnings_release", "quarterly", "2Q2023", "en", None),
        "https://www.cibeg.com/-/media/project/downloads/investor-relations/ir-library/ir-and-esg-presentations/2025/ir-ppt---1q25.pdf": ("presentation", "quarterly", "1Q2025", None, None),
    }
    for url, (kind, dtype, period, lang, pub) in cases.items():
        c = classify(url)
        assert (c.kind, c.doc_type, c.period_hint, c.language, c.published.isoformat() if c.published else None) == (kind, dtype, period, lang, pub), (url, c)
    assert classify("https://x/y.pdf", "Financial Statements for the Period Ended June 30, 2026").period_hint == "2026-06-30"
    assert classify("https://x/y.pdf", "Investor Presentation").kind == "presentation"
    assert classify("https://x/sustainability-report-2025.pdf").kind == "other"
    assert classify("https://x/fs.pdf", "القوائم المالية عن السنة المنتهية 2025").kind == "statements"


def test_discovery_end_to_end():
    with serve() as (base, log, _):
        svc = fresh()
        configured(svc, base)
        rep = discover(svc, T, session=session(), extract="text")
        names = sorted(d["filename"] for d in rep.new)
        assert names == ["4Q25-Earnings-Release-English-Final-version.pdf", "ER-FY25-ARB-Final_.pdf", "FS-FY25-Test-Co.xlsx"], names
        assert rep.found == 7 and len(rep.pages_read) == 2                      # index + the 'results' sub page; /about/ not followed
        reasons = " | ".join(f"{u}: {r}" for u, r in rep.problems)
        assert "secret-FS-FY24.pdf" in reasons and "robots.txt" in reasons
        assert "fake-FY24" in reasons and "real PDF" in reasons
        assert "missing-FY23" in reasons and "HTTP 404" in reasons
        assert "huge-FY22" in reasons and "limit" in reasons
        skipped = " | ".join(f"{u}: {r}" for u, r in rep.skipped)
        assert "Investor-Presentation" in skipped and "sustainability-report" in skipped
        assert "/private/secret-FS-FY24.pdf" not in log and "/about/" not in log          # robots.txt and relevance respected
        assert log.count("/robots.txt") == 1
        docs = {d["filename"]: d for d in svc.documents(T)}
        for d in docs.values():                                                           # provenance is always recorded
            assert d["source_url"].startswith(base) and d["retrieved_at"] and d["origin"] == "discovery:links"
            assert json.loads(d["notes"])["found_on"].startswith(base)
        assert json.loads(docs["ER-FY25-ARB-Final_.pdf"]["notes"])["language"] == "ar"
        # statements extracted into REVIEW drafts, never verified; the Arabic copy of the same release is recognised as a duplicate
        by_doc = {}
        for doc, st, outcome in rep.drafts:
            by_doc.setdefault(doc, {})[st] = outcome
        assert all(v == "created" for v in by_doc["FS-FY25-Test-Co.xlsx"].values()) and len(by_doc["FS-FY25-Test-Co.xlsx"]) == 3
        assert sorted(set(by_doc["4Q25-Earnings-Release-English-Final-version.pdf"].values()) |
                      set(by_doc["ER-FY25-ARB-Final_.pdf"].values())) == ["created", "duplicate"]
        stm = svc.all_statements(T)
        assert len(stm) == 6 and all(s["status"] == "needs_review" and s["entered_by"] == "auto-discovery" for s in stm)
        assert svc.verified_for_model(T) == []
        last = svc.kv_get(f"discovery:last:{T}")
        assert last["new"] == 3 and last["drafts"] == 6


def test_second_run_downloads_nothing_new():
    with serve() as (base, log, _):
        svc = fresh()
        configured(svc, base)
        discover(svc, T, session=session(), extract="off")
        before = [p for p in log if p.endswith((".pdf", ".xlsx"))]
        rep = discover(svc, T, session=session(), extract="off")
        after = [p for p in log if p.endswith((".pdf", ".xlsx"))]
        assert rep.new == [] and rep.known == 3
        stored = {"/files/4Q25-Earnings-Release-English-Final-version.pdf", "/files/ER-FY25-ARB-Final_.pdf", "/investors/results/FS-FY25-Test-Co.xlsx"}
        assert not stored & set(after[len(before):]), "a stored document was downloaded again"


def test_same_content_under_a_new_url_is_skipped_and_remembered():
    with serve() as (base, log, routes):
        svc = fresh()
        configured(svc, base)
        discover(svc, T, session=session(), extract="off")
        routes["/files/FY25-ER-English-copy.pdf"] = (200, "application/pdf", EN)
        routes["/investors/"] = (200, "text/html", INDEX.replace("</body>", '<a href="/files/FY25-ER-English-copy.pdf">copy</a></body>').encode())
        rep = discover(svc, T, session=session(), extract="off")
        assert rep.new == [] and any("identical content" in r for _, r in rep.skipped)
        n = log.count("/files/FY25-ER-English-copy.pdf")
        discover(svc, T, session=session(), extract="off")
        assert log.count("/files/FY25-ER-English-copy.pdf") == n, "an already-seen URL must not be downloaded again"


def test_changed_content_for_the_same_period_is_flagged_as_possible_restatement():
    with serve() as (base, log, routes):
        svc = fresh()
        configured(svc, base)
        discover(svc, T, session=session(), extract="off")
        routes["/files/ER-FY25-ARB-Revised.pdf"] = (200, "application/pdf", AR + b"\n%revised version\n")
        routes["/investors/"] = (200, "text/html", INDEX.replace("</body>", '<a href="/files/ER-FY25-ARB-Revised.pdf">revised</a></body>').encode())
        rep = discover(svc, T, session=session(), extract="off")
        assert len(rep.new) == 1 and rep.restatements == [{"new": "ER-FY25-ARB-Revised.pdf", "earlier": "ER-FY25-ARB-Final_.pdf", "period": "FY2025"}], rep.restatements


def test_a_draft_entered_by_a_person_is_never_overwritten():
    with serve() as (base, log, _):
        svc = fresh()
        configured(svc, base)
        doc, _ = svc.add_document(T, "manual.pdf", b"%PDF-manual", doc_type="annual")
        from datacenter.extract.document import extract_document
        base_items = [i for d in extract_document(str(ROOT / "tests" / "data" / "juhayna_fy25_en.pdf")).drafts
                      if d["current"] and d["stmt_type"] == "income" for i in d["items"]]
        mine = [dict(i, value=i["value"] + 1 if i["std_key"] == "revenue" else i["value"]) for i in base_items]
        man = svc.save_statement(ticker=T, kind="corporate", stmt_type="income", period_type="annual", period_end="2025-12-31",
                                 period_start="2025-01-01", consolidation="consolidated", currency="EGP", unit="EGP", items=mine,
                                 source_doc_id=doc["id"], entered_by="Ahmed")
        rep = discover(svc, T, session=session(), extract="text")
        income = [o for _, st, o in rep.drafts if st == "income"]
        assert any("kept" in o for o in income), income
        kept = svc.store.get_statement(man.statement["id"])
        assert kept["entered_by"] == "Ahmed" and next(i["value"] for i in kept["items"] if i["std_key"] == "revenue") == 29984446223.0


def test_dry_run_lists_candidates_and_stores_nothing():
    with serve() as (base, log, _):
        svc = fresh()
        configured(svc, base)
        rep = discover(svc, T, session=session(), dry_run=True)
        assert svc.documents(T) == [] and svc.kv_get(f"discovery:last:{T}") is None
        c = {x["url"].rsplit("/", 1)[-1]: x for x in rep.candidates}
        assert c["ER-FY25-ARB-Final_.pdf"]["language"] == "ar" and c["4Q25-Earnings-Release-English-Final-version.pdf"]["period"] == "4Q2025"
        assert not any(p.endswith(".pdf") and "/files/" in p for p in log), "a dry run must not download documents"


def test_unreadable_robots_txt_means_do_not_fetch():
    routes = make_routes()
    routes["/robots.txt"] = (503, "text/plain", b"down")
    with serve(routes) as (base, log, _):
        svc = fresh()
        configured(svc, base)
        rep = discover(svc, T, session=session(retries=1), extract="off")
        assert rep.new == [] and "/investors/" not in log
        assert any("robots.txt" in r for _, r in rep.problems)


def test_private_addresses_are_refused_by_default():
    with serve() as (base, log, _):
        try:
            PoliteSession(min_interval=0).get(base + "/investors/")
            raise AssertionError("a loopback URL must be refused")
        except Blocked as e:
            assert "non-public" in str(e)
        assert log == []


def test_requests_to_one_site_are_throttled():
    waits = []
    with serve() as (base, log, _):
        s = PoliteSession(min_interval=2.0, allow_private=True, sleep=waits.append, clock=lambda: 100.0, respect_robots=False)
        s.get(base + "/investors/"); s.get(base + "/investors/results/"); s.get(base + "/investors/")
        assert waits == [2.0, 2.0], waits


def test_no_source_configured_is_reported_not_guessed():
    svc = fresh()
    rep = discover(svc, "ETEL.CA", session=session())
    assert rep.new == [] and "no source URL" in rep.problems[0][1]


def test_registry_covers_all_tickers_and_overrides_persist():
    import re
    app = set(re.findall(r'"([A-Z]{3,5}\.CA)":', (ROOT / "egx30_app.py").read_text()))
    from drivermodel.catalog import CATALOG
    assert app <= set(NAMES) and set(CATALOG) == set(NAMES) and BANK_TICKERS <= set(NAMES) and len(NAMES) == 30
    svc = fresh()
    assert load_config(svc, "ETEL.CA").status == "needs a source URL"
    save_override(svc, "ETEL.CA", ["https://example.org/ir", "not-a-url", " "], ["https://example.org/a.pdf"], "test")
    c = load_config(svc, "ETEL.CA")
    assert c.pages == ["https://example.org/ir"] and c.docs == ["https://example.org/a.pdf"] and c.overridden and c.status == "configured"
    rows = {r["Ticker"]: r for r in coverage(svc)}
    assert len(rows) == 30 and rows["ETEL.CA"]["Status"] == "configured" and rows["ORAS.CA"]["Status"] == "needs a source URL"
    seeded = [t for t in NAMES if load_config(None, t).status == "configured"]
    assert set(seeded) == {"ABUK.CA", "JUFO.CA", "FWRY.CA", "COMI.CA", "TMGH.CA", "SWDY.CA"}, seeded
    for t in seeded:                                                   # only real https URLs, each with a note saying where it came from
        cfg = load_config(None, t)
        assert all(u.startswith("https://") for u in cfg.pages + cfg.docs) and cfg.note, t


def test_command_line_runs_and_skips_tickers_without_sources():
    from datacenter.sources import run
    cwd = os.getcwd()
    os.chdir(tempfile.mkdtemp())
    try:
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            assert run.main(["--tickers", "ETEL.CA", "--dry-run"]) == 0
        assert "no source configured" in buf.getvalue()
        try:
            with contextlib.redirect_stderr(io.StringIO()):
                run.main([])
            raise AssertionError("missing arguments must be an error")
        except SystemExit as e:
            assert e.code == 2
    finally:
        os.chdir(cwd)


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn(); print("PASS", name)
