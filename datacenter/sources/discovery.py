"""Retrieve new filings for one ticker: discover -> skip what is known -> download -> store -> extract into REVIEW drafts.

Guarantees: nothing is ever verified here; a draft entered or edited by a person is never overwritten; every document keeps its
source URL, publication date and retrieval time; a document whose content differs from an earlier one for the same period is
flagged as a possible restatement.
"""
from __future__ import annotations

import json
import os
import tempfile
from dataclasses import dataclass, field
from datetime import datetime, timezone

from ..extract.document import draft_origin, extract_document
from ..extract.ocr import has_text_layer
from .adapters import Candidate, DirectLinksAdapter, LinkPageAdapter, doc_ext
from .http import Blocked, FetchError, PoliteSession, looks_like
from .registry import BANK_TICKERS, SourceConfig, load_config

AUTO_ENTRY = {"auto-discovery", "Automatic extraction", "OCR extraction"}
DOC_TYPE = {"annual": "annual", "semiannual": "semiannual", "nine_month": "nine_month", "quarterly": "quarterly"}


@dataclass
class DiscoveryReport:
    ticker: str
    started: str = ""
    pages_read: list = field(default_factory=list)
    found: int = 0
    known: int = 0
    candidates: list = field(default_factory=list)       # dry run: what was found and how it was classified
    new: list = field(default_factory=list)              # documents stored this run
    skipped: list = field(default_factory=list)          # (url, reason)
    problems: list = field(default_factory=list)         # (url, reason)
    restatements: list = field(default_factory=list)     # documents whose content differs from an earlier one for the same period
    drafts: list = field(default_factory=list)           # (document, statement, outcome)

    def as_dict(self) -> dict:
        return {"ticker": self.ticker, "at": self.started, "found": self.found, "known": self.known, "new": len(self.new),
                "drafts": sum(1 for d in self.drafts if d[2] in ("created", "updated_draft", "new_version")),
                "problems": [list(p) for p in self.problems], "skipped": [list(s) for s in self.skipped][:50],
                "restatements": self.restatements, "documents": [d["filename"] for d in self.new]}


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _sort_key(c: Candidate):
    return (c.cls.published.isoformat() if c.cls.published else "", c.cls.fiscal_year or 0)


def discover(svc, ticker: str, *, config: SourceConfig | None = None, session: PoliteSession | None = None, extract: str = "text",
             max_new: int = 20, kinds=("statements", "earnings_release"), dry_run: bool = False) -> DiscoveryReport:
    """extract: 'off' (store only) | 'text' (read PDFs with a text layer and Excel; skip scanned PDFs) | 'full' (OCR scanned PDFs too)."""
    rep = DiscoveryReport(ticker, started=_now())
    cfg = config or load_config(svc, ticker)
    session = session or PoliteSession()
    if not (cfg.pages or cfg.docs):
        rep.problems.append(("", "no source URL is configured for this ticker (add one in the Data Center > Sources tab)"))
        _remember(svc, rep, dry_run)
        return rep

    cands: dict[str, Candidate] = {}
    for adapter in ([LinkPageAdapter(cfg.pages)] if cfg.pages else []) + ([DirectLinksAdapter(cfg.docs)] if cfg.docs else []):
        res = adapter.discover(session)
        rep.pages_read += res.pages_read
        rep.problems += res.problems
        for c in res.candidates:
            direct = c.adapter == "direct"
            if c.url in cands:
                continue
            if not direct and c.cls.kind not in kinds:
                rep.skipped.append((c.url, f"not a financial statement / earnings release ({c.cls.kind})"))
                continue
            cands[c.url] = c
    rep.found = len(cands)
    seen = set((svc.kv_get(f"discovery:seen:{ticker}") or {}).get("urls", [])) | svc.known_source_urls(ticker)
    fresh = [c for c in cands.values() if c.url not in seen]
    rep.known = len(cands) - len(fresh)
    fresh.sort(key=_sort_key, reverse=True)
    if dry_run:
        rep.candidates = [{"url": c.url, "anchor": c.anchor, "kind": c.cls.kind, "period": c.cls.period_hint, "doc_type": c.cls.doc_type,
                           "language": c.cls.language, "published": c.cls.published.isoformat() if c.cls.published else "",
                           "already_stored": c.url in seen} for c in cands.values()]
        return rep
    if len(fresh) > max_new:
        rep.skipped += [(c.url, f"over the limit of {max_new} new documents per run - will be picked up next run") for c in fresh[max_new:]]
        fresh = fresh[:max_new]

    seen_urls = set((svc.kv_get(f"discovery:seen:{ticker}") or {}).get("urls", []))
    for c in fresh:
        try:
            r = session.get(c.url)
        except Blocked as e:
            rep.problems.append((c.url, f"not downloaded: {e}")); continue
        except FetchError as e:
            rep.problems.append((c.url, f"download failed: {e}")); continue
        if r.status != 200:
            rep.problems.append((c.url, f"HTTP {r.status}")); continue
        kind = "pdf" if (c.ext == ".pdf" or "pdf" in r.content_type) else "xlsx"
        if not looks_like(kind, r.body):
            rep.problems.append((c.url, f"the link does not deliver a real {kind.upper()} file (got {r.content_type or 'unknown type'})")); continue
        pub = c.cls.published.isoformat() if c.cls.published else (r.headers.get("last-modified") and _http_date(r.headers["last-modified"])) or ""
        period_end = c.cls.period_hint if (c.cls.period_hint or "")[:2] == "20" and len(c.cls.period_hint) == 10 else ""
        notes = json.dumps({"period_hint": c.cls.period_hint, "kind": c.cls.kind, "language": c.cls.language,
                            "anchor": c.anchor[:200], "found_on": c.page_url}, ensure_ascii=False)
        doc, created = svc.add_document(ticker, c.filename, r.body, source_url=c.url, publication_date=pub,
                                        doc_type=DOC_TYPE.get(c.cls.doc_type, "other"), period_end=period_end,
                                        origin=f"discovery:{c.adapter}", notes=notes,
                                        content_type=r.content_type or ("application/pdf" if kind == "pdf" else ""))
        seen_urls.add(c.url)
        if not created:
            rep.skipped.append((c.url, f"identical content already stored as '{doc['filename']}'"))
            continue
        rep.new.append(doc)
        for old in svc.documents(ticker):                                   # same period + kind + language, different content
            n = _notes(old)
            if old["id"] != doc["id"] and c.cls.period_hint and n.get("period_hint") == c.cls.period_hint \
                    and n.get("kind") == c.cls.kind and n.get("language") == c.cls.language and old["sha256"] != doc["sha256"]:
                rep.restatements.append({"new": doc["filename"], "earlier": old["filename"], "period": c.cls.period_hint})
                break
        if extract != "off":
            _extract_and_save(svc, ticker, doc, r.body, c, extract, rep)
    svc.kv_set(f"discovery:seen:{ticker}", {"urls": sorted(seen_urls)})
    _remember(svc, rep, dry_run)
    return rep


def _notes(doc: dict) -> dict:
    try:
        return json.loads(doc.get("notes") or "{}")
    except ValueError:
        return {}


def _http_date(s: str) -> str:
    from email.utils import parsedate_to_datetime
    try:
        return parsedate_to_datetime(s).date().isoformat()
    except (TypeError, ValueError):
        return ""


def _remember(svc, rep: DiscoveryReport, dry_run: bool):
    if not dry_run:
        try:
            svc.kv_set(f"discovery:last:{rep.ticker}", rep.as_dict())
        except Exception:
            pass


def _extract_and_save(svc, ticker, doc, body: bytes, c: Candidate, mode: str, rep: DiscoveryReport):
    suffix = c.ext or ".pdf"
    with tempfile.NamedTemporaryFile(suffix=suffix, delete=False) as f:
        f.write(body)
        path = f.name
    try:
        if suffix == ".pdf" and mode == "text" and not any(has_text_layer(path, p) for p in (1, 2, 3)):
            rep.drafts.append((doc["filename"], "-", "skipped: scanned PDF (needs OCR - run it from the Data Center or the scheduled job)"))
            return
        res = extract_document(path, lang="ara+eng" if c.cls.language == "ar" else "eng")
    except Exception as e:                                                   # a bad file must never stop the run
        rep.problems.append((c.url, f"extraction failed: {type(e).__name__}: {e}"))
        return
    finally:
        os.unlink(path)
    kind = "bank" if ticker in BANK_TICKERS else "corporate"
    latest = {(s["stmt_type"], s["period_end"], s["period_type"], s["consolidation"]): s for s in svc.latest_versions(ticker)}
    for d in res.drafts:
        if not d["current"]:
            continue
        if not (d["period_end"] and d["period_type"] and d["consolidation"]) or (d["stmt_type"] in ("income", "cashflow") and not d["period_start"]):
            rep.drafts.append((doc["filename"], d["stmt_type"], "skipped: period or basis not readable - enter it manually"))
            continue
        prev = latest.get((d["stmt_type"], d["period_end"], d["period_type"], d["consolidation"]))
        if prev and prev["status"] == "needs_review" and prev.get("entered_by") not in AUTO_ENTRY:
            rep.drafts.append((doc["filename"], d["stmt_type"], f"skipped: a draft entered by {prev.get('entered_by') or 'a person'} is kept"))
            continue
        out = svc.save_statement(ticker=ticker, kind=kind, stmt_type=d["stmt_type"], period_type=d["period_type"],
                                 period_end=d["period_end"], period_start=d["period_start"], consolidation=d["consolidation"],
                                 currency=d["currency"], unit=d["unit"], items=d["items"], source_doc_id=doc["id"],
                                 entered_by="auto-discovery", origin=draft_origin(d))
        rep.drafts.append((doc["filename"], d["stmt_type"], out.outcome))
