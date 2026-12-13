"""Business logic: document intake, statement versioning, restatement detection, verification."""
from __future__ import annotations

import hashlib
import math
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone

from .schema import FIELD_BY_KEY
from .stores import Store
from .validate import errors, parse_date, to_egp, validate


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def stmt_key(s: dict) -> tuple:
    return (s["ticker"], s["stmt_type"], s["period_end"], s["period_type"], s["consolidation"])


def period_key(s: dict) -> tuple:
    return (s["ticker"], s["period_end"], s["period_type"], s["consolidation"])


def _clean_items(items: list[dict]) -> list[dict]:
    out = []
    for it in items:
        v = it.get("value")
        try:
            v = None if v is None or (isinstance(v, float) and math.isnan(v)) else float(v)
        except (TypeError, ValueError):
            v = None
        label = it.get("label_original")
        label = "" if label is None or (isinstance(label, float) and math.isnan(label)) else str(label).strip()
        if v is None and not label:
            continue
        extra = {k: it[k] for k in ("page", "method", "ocr_conf", "note") if it.get(k) not in (None, "")}
        out.append({"std_key": it["std_key"], "label_original": label, "value": v, **extra})
    return out


def _fingerprint(s: dict) -> tuple:
    egp = to_egp(s)
    return (str(s.get("currency", "")).upper(), tuple(sorted((k, round(v, 2)) for k, v in egp.items())))


@dataclass
class SaveResult:
    outcome: str                      # created | updated_draft | new_version | duplicate
    statement: dict
    issues: list = field(default_factory=list)
    changes: list = field(default_factory=list)   # restatement diff [(key, old_egp, new_egp)]


class DataCenterService:
    def __init__(self, store: Store):
        self.store = store

    # ------------------------------------------------------------ documents
    def add_document(self, ticker, filename, content: bytes, *, source_url="", publication_date="", doc_type="other",
                     period_end="", origin="manual_upload", notes="", content_type="") -> tuple[dict, bool]:
        sha = hashlib.sha256(content).hexdigest()
        existing = self.store.find_document(ticker, sha)
        if existing:
            return existing, False
        doc = dict(id=str(uuid.uuid4()), ticker=ticker, filename=filename, sha256=sha, size=len(content),
                   content_type=content_type, source_url=source_url.strip(), publication_date=str(publication_date or ""),
                   doc_type=doc_type, period_end=str(period_end or ""), origin=origin, notes=notes,
                   retrieved_at=now_iso())
        return self.store.add_document(doc, content), True

    def documents(self, ticker):
        return self.store.list_documents(ticker)

    def document_bytes(self, doc):
        return self.store.get_document_bytes(doc)

    def known_source_urls(self, ticker) -> set[str]:
        return {d["source_url"] for d in self.documents(ticker) if d.get("source_url")}

    def kv_get(self, key):
        return self.store.kv_get(key)

    def kv_set(self, key, value):
        self.store.kv_set(key, value)

    def last_retrieval(self, ticker) -> str | None:
        docs = self.documents(ticker)
        return max((d.get("retrieved_at", "") for d in docs), default=None) if docs else None

    # ----------------------------------------------------------- statements
    def all_statements(self, ticker) -> list[dict]:
        return self.store.list_statements(ticker)

    def latest_versions(self, ticker) -> list[dict]:
        best: dict[tuple, dict] = {}
        for s in self.all_statements(ticker):
            k = stmt_key(s)
            if k not in best or s["version"] > best[k]["version"]:
                best[k] = s
        return list(best.values())

    def verified_for_model(self, ticker) -> list[dict]:
        """Highest *verified* version per statement key. Unverified drafts and pending restatements are never used."""
        best: dict[tuple, dict] = {}
        for s in self.all_statements(ticker):
            if s["status"] != "verified":
                continue
            k = stmt_key(s)
            if k not in best or s["version"] > best[k]["version"]:
                best[k] = s
        return list(best.values())

    def siblings(self, stmt: dict) -> list[dict]:
        return [s for s in self.latest_versions(stmt["ticker"])
                if period_key(s) == period_key(stmt) and s["id"] != stmt["id"]]

    def revalidate(self, stmt: dict, kind: str) -> list[dict]:
        return validate(stmt, kind, self.siblings(stmt))

    def save_statement(self, *, ticker, kind, stmt_type, period_type, period_end, period_start, consolidation,
                       currency, unit, items, source_doc_id, entered_by="", origin="manual") -> SaveResult:
        cand = dict(
            id=str(uuid.uuid4()), ticker=ticker, stmt_type=stmt_type, period_type=period_type,
            period_end=str(period_end), period_start=str(period_start) if period_start else None,
            consolidation=consolidation, currency=str(currency).upper(), unit=unit,
            items=_clean_items(items), source_doc_id=source_doc_id, version=1, status="needs_review",
            issues=[], entered_by=entered_by, origin=origin, created_at=now_iso(),
            reviewed_by=None, reviewed_at=None, supersedes_id=None,
        )
        history = sorted([s for s in self.all_statements(ticker) if stmt_key(s) == stmt_key(cand)],
                         key=lambda s: s["version"])
        latest = history[-1] if history else None

        if latest and _fingerprint(latest) == _fingerprint(cand):
            return SaveResult("duplicate", latest, latest.get("issues", []))

        changes = []
        if latest is None:
            outcome = "created"
        elif latest["status"] == "needs_review":      # editing a draft: update in place, no version churn
            cand.update(id=latest["id"], version=latest["version"], created_at=latest["created_at"],
                        supersedes_id=latest.get("supersedes_id"))
            outcome = "updated_draft"
        else:                                          # restating a verified statement: new version
            cand.update(version=latest["version"] + 1, supersedes_id=latest["id"])
            old, new = to_egp(latest), to_egp(cand)
            changes = [(k, old.get(k), new.get(k)) for k in sorted(set(old) | set(new))
                       if old.get(k) is None or new.get(k) is None or abs(old[k] - new[k]) > 0.5]
            outcome = "new_version"

        cand["issues"] = validate(cand, kind, self.siblings(cand))
        if changes:
            cand["issues"].append({"severity": "warning", "code": "RST001",
                                   "message": f"Restates verified version {cand['version'] - 1}: {len(changes)} line item(s) changed."})
        if outcome == "updated_draft":
            self.store.update_statement(cand)
        else:
            self.store.insert_statement(cand)
        return SaveResult(outcome, cand, cand["issues"], changes)

    def verify(self, stmt_id: str, reviewer: str, kind: str) -> dict:
        s = self.store.get_statement(stmt_id)
        if s is None:
            raise ValueError("Statement not found.")
        if not reviewer.strip():
            raise ValueError("Enter the reviewer's name.")
        latest = max((x["version"] for x in self.all_statements(s["ticker"]) if stmt_key(x) == stmt_key(s)))
        if s["version"] != latest:
            raise ValueError("This version has been superseded by a newer one.")
        if s.get("source_doc_id") not in {d["id"] for d in self.documents(s["ticker"])}:
            raise ValueError("The linked source document was not found in the archive.")
        issues = self.revalidate(s, kind)
        errs = errors(issues)
        s["issues"] = issues
        if errs:
            self.store.update_statement(s)
            raise ValueError("Cannot verify: " + "; ".join(e["message"] for e in errs[:3]))
        s.update(status="verified", reviewed_by=reviewer.strip(), reviewed_at=now_iso())
        self.store.update_statement(s)
        return s
