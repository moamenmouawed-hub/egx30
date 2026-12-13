"""Where to look for each ticker's filings.

Company investor-relations pages are the uniform source (listed companies must publish statements on their own websites as
well as on the EGX screens). Entries below contain only URLs that were seen in public search results or supplied by the
user; everything else is blank on purpose and is filled in from the Data Center ("Sources" tab) - stored in the database, so
no code change or redeploy is needed. A URL is never invented.
"""
from __future__ import annotations

from dataclasses import dataclass, field

NAMES = {
    "COMI.CA": "Commercial International Bank", "HRHO.CA": "EFG Holding", "TMGH.CA": "Talaat Moustafa Group",
    "SWDY.CA": "Elsewedy Electric", "EAST.CA": "Eastern Company", "ETEL.CA": "Telecom Egypt", "ABUK.CA": "Abu Qir Fertilizers",
    "ORWE.CA": "Oriental Weavers", "EFIH.CA": "e-finance", "PHDC.CA": "Palm Hills", "ESRS.CA": "Ezz Steel", "FWRY.CA": "Fawry",
    "MFPC.CA": "MOPCO", "SKPC.CA": "Sidi Kerir Petrochemicals", "JUFO.CA": "Juhayna", "CLHO.CA": "Cleopatra Hospital",
    "AMOC.CA": "Alexandria Mineral Oils", "ORAS.CA": "Orascom Construction", "EKHO.CA": "Ezz Aldekhela", "HELI.CA": "Heliopolis Housing",
    "CCAP.CA": "Qalaa Holdings", "EMFD.CA": "Emaar Misr", "ADIB.CA": "Abu Dhabi Islamic Bank Egypt", "ISPH.CA": "Ibnsina Pharma",
    "TALM.CA": "Taaleem Management", "OCDI.CA": "SODIC", "MNHD.CA": "Madinet Nasr Housing", "EFID.CA": "Edita Food Industries",
    "EGAL.CA": "Egypt Aluminium", "HDBK.CA": "Housing & Development Bank",
}
BANK_TICKERS = {"COMI.CA", "ADIB.CA", "HDBK.CA"}

# pages = HTML pages that list filings; docs = direct document links. note says where each came from.
DEFAULTS: dict[str, dict] = {
    "ABUK.CA": dict(
        docs=["https://abuqir.net/wp-content/uploads/2026/03/Abu-Qir-FS-as-of-31-12-2025-English-version.pdf",
              "https://www.egx.com.eg/downloads/News/192036_144845.pdf"],
        note="Dec-2025 statements: link supplied by the user (company site). Interim statements to 30-Jun-2026: EGX disclosure file seen in search results."),
    "JUFO.CA": dict(
        pages=["https://www.juhayna.com/en/?page_id=8351"],
        docs=["https://www.juhayna.com/app/uploads/2025/03/1742945270_652_729111_fy24earningreleaseenglish.pdf",
              "https://www.juhayna.com/app/uploads/2025/08/1755119574_355_792576_juhayna1h25earningsrelease.pdf",
              "https://www.juhayna.com/app/uploads/2025/11/1762723654_210_759176_juhayna9m25earningsreleaseenglish.pdf"],
        note="IR page named in the company's own release (not yet fetched); release PDFs seen in search results."),
    "COMI.CA": dict(
        docs=["https://www.cibeg.com/-/media/project/downloads/investor-relations/ir-library/earning-releases/2026/3q26-press-release.pdf",
              "https://www.cibeg.com/-/media/project/downloads/investor-relations/ir-library/earning-releases/2025/3q25-press-release.pdf",
              "https://www.cibeg.com/-/media/project/downloads/investor-relations/ir-library/earning-releases/2025/2q25-press-release.pdf"],
        note="Earnings releases from the bank's IR library, seen in search results. Add the IR-library page itself to find future releases automatically."),
    "TMGH.CA": dict(
        pages=["https://talaatmoustafa.com/investor-relations/"],
        docs=["https://talaatmoustafa.com/upload/Consolidated%20financial%20statements%20for%20the%20year%20ended%2031-12-2025-English.pdf",
              "https://talaatmoustafa.com/upload/Separate%20financial%20statements%20for%20the%20year%20ended%2031-12-2025-English.pdf",
              "https://talaatmoustafa.com/Upload/TMG%20Holding%209M26%20ER%20-%20EN%20-%20vF.pdf",
              "https://talaatmoustafa.com/upload/TMG%20Holding%201Q26%20ER%20-%20EN.pdf",
              "https://talaatmoustafa.com/upload/TMG%20Holding%20FY25%20ER%20-%20AR.pdf"],
        note="Investor-relations page and file links seen in search results on the company's own site."),
    "SWDY.CA": dict(
        pages=["https://ir.elsewedyelectric.com/"],
        note="Company investor-relations site seen in search results (lists 9M 2026 results). If it renders its file list with JavaScript, paste the direct file links instead."),
    "FWRY.CA": dict(
        pages=["https://www.fawry.com/investor-relations/disclosures/"],
        note="Disclosures page seen in search results (mirrors EGX disclosures)."),
}


@dataclass
class SourceConfig:
    ticker: str
    name: str
    pages: list = field(default_factory=list)
    docs: list = field(default_factory=list)
    note: str = ""
    overridden: bool = False

    @property
    def status(self) -> str:
        return "configured" if (self.pages or self.docs) else "needs a source URL"


def load_config(svc, ticker: str) -> SourceConfig:
    d = DEFAULTS.get(ticker, {})
    cfg = SourceConfig(ticker, NAMES.get(ticker, ticker), list(d.get("pages", [])), list(d.get("docs", [])), d.get("note", ""))
    try:
        o = svc.kv_get(f"sources:{ticker}") if svc is not None else None
    except Exception:
        o = None
    if o:
        cfg.pages, cfg.docs = list(o.get("pages", [])), list(o.get("docs", []))
        cfg.note, cfg.overridden = o.get("note", cfg.note), True
    return cfg


def save_override(svc, ticker: str, pages: list[str], docs: list[str], note: str = ""):
    clean = lambda xs: [u.strip() for u in xs if u and u.strip().startswith(("http://", "https://"))]
    svc.kv_set(f"sources:{ticker}", {"pages": clean(pages), "docs": clean(docs), "note": note})


def coverage(svc) -> list[dict]:
    """One row per ticker: configured sources and the outcome of the last retrieval run."""
    rows = []
    for t in NAMES:
        cfg = load_config(svc, t)
        try:
            last = svc.kv_get(f"discovery:last:{t}") or {}
        except Exception:
            last = {}
        rows.append({"Ticker": t, "Company": cfg.name, "Pages": len(cfg.pages), "Direct links": len(cfg.docs), "Status": cfg.status,
                     "Last run": (last.get("at") or "")[:16].replace("T", " "), "New docs": last.get("new", ""),
                     "Drafts saved": last.get("drafts", ""), "Problems": len(last.get("problems", [])) if last else ""})
    return rows
