"""Streamlit front-end for the Data Center tab + the cached bridge into the valuation code."""
from __future__ import annotations

import hmac
import logging
import os
import tempfile
from datetime import date

import pandas as pd
import streamlit as st

from .adapter_to_model import build_model_frames
from .schema import (CONSOLIDATION, DOC_TYPES, FIELD_BY_KEY, PERIOD_TYPES, STMT_TYPES, UNITS, fields_for,
                     kind_of, required_keys)
from .service import DataCenterService, period_key, stmt_key
from .stores import LocalStore, SupabaseStore
from .validate import errors, parse_date

log = logging.getLogger("datacenter")


# ------------------------------------------------------------------ plumbing
def _secret(section: str, key: str, default=None):
    try:
        return st.secrets[section][key]
    except Exception:
        return os.environ.get(f"{section}_{key}".upper(), default)


@st.cache_resource(show_spinner=False)
def get_service() -> DataCenterService:
    url, key = _secret("supabase", "url"), _secret("supabase", "key")
    err = None
    store = None
    if url and key:
        try:
            store = SupabaseStore(url, key, _secret("supabase", "bucket", "datacenter-docs"))
        except Exception as e:  # bad key, missing package, network
            log.exception("Supabase init failed")
            err = f"Supabase connection failed ({type(e).__name__}). Using temporary local storage."
    if store is None:
        store = LocalStore()
    svc = DataCenterService(store)
    svc.init_error = err
    return svc


def _bump():
    st.session_state["dc_nonce"] = st.session_state.get("dc_nonce", 0) + 1
    st.cache_data.clear()


@st.cache_data(ttl=300, show_spinner=False)
def _frames(ticker: str, basis, nonce: int, _svc: DataCenterService):
    return build_model_frames(_svc.verified_for_model(ticker), basis)


def official_frames(ticker: str, basis: str | None = None):
    """(income, balance, cashflow, report) built from VERIFIED statements only. Never raises."""
    try:
        return _frames(ticker, basis, st.session_state.get("dc_nonce", 0), get_service())
    except Exception as e:
        log.exception("official_frames failed")
        e_ = pd.DataFrame()
        return e_, e_, e_, {"error": f"{type(e).__name__}: {e}", "bases_available": [], "years": [],
                            "excluded": [], "derived": [], "basis": None}


def _can_write(svc: DataCenterService) -> bool:
    pw = _secret("datacenter", "editor_password")
    if svc.store.persistent and not pw:
        st.info("🔒 Read-only. Add `editor_password` under `[datacenter]` in the app secrets to enable editing.")
        return False
    if not pw or st.session_state.get("dc_auth"):
        return True
    with st.expander("🔒 Editor access"):
        p = st.text_input("Editor password", type="password", key="dc_pw")
        if p and hmac.compare_digest(p.encode(), str(pw).encode()):
            st.session_state["dc_auth"] = True
            st.rerun()
        elif p:
            st.error("Incorrect password.")
    return False


def _show_issues(issues: list[dict]):
    if not issues:
        st.success("All automated checks passed.")
        return
    for i in issues:
        (st.error if i["severity"] == "error" else st.warning)(f"**{i['code']}** · {i['message']}")
    if not errors(issues):
        st.caption("Warnings do not block verification, but review them against the source document.")


def _status_badge(s: dict) -> str:
    return "✅ verified" if s["status"] == "verified" else "⏳ needs review"


def _label(s: dict) -> str:
    return (f"{STMT_TYPES[s['stmt_type']]} · {s['period_end']} · {s['consolidation']} · "
            f"{s['period_type']} · v{s['version']} · {_status_badge(s)}")


def _editor(kind: str, stype: str, existing: list[dict], key: str) -> list[dict]:
    req = set(required_keys(stype, kind))
    ex = {i["std_key"]: i for i in existing}
    df = pd.DataFrame([{
        "Line item": f.label + (f"  ({f.hint})" if f.hint else ""),
        "Req.": "●" if f.key in req else "",
        "Original label in document": ex.get(f.key, {}).get("label_original", ""),
        "Value": ex.get(f.key, {}).get("value"),
        "_key": f.key,
    } for f in fields_for(stype, kind)])
    edited = st.data_editor(
        df, key=key, hide_index=True, disabled=["Line item", "Req.", "_key"],
        column_order=["Line item", "Req.", "Original label in document", "Value"],
        column_config={"Value": st.column_config.NumberColumn("Value (in the unit above)", format="%.2f")})
    extras = ("page", "method", "ocr_conf", "note")
    return [{"std_key": r["_key"], "label_original": r["Original label in document"], "value": r["Value"],
             **{k: ex[r["_key"]][k] for k in extras if r["_key"] in ex and k in ex[r["_key"]]}}
            for _, r in edited.iterrows()]


def _ocr_cache_dir() -> str:
    return os.environ.get("DATACENTER_OCR_CACHE", os.path.join(tempfile.gettempdir(), "dc_ocr_cache"))


def _extraction_panel(svc, sym: str, kind: str, doc: dict):
    """Run OCR/table extraction on a stored PDF and save the *drafts* for review. Nothing is verified here."""
    from .extract.ocr import tools_available
    from .extract.statements import extract_statements
    with st.expander("🔎 Extract statements from this document (OCR)"):
        tools = tools_available()
        if not all(tools.values()):
            st.info("OCR needs system packages. Add `poppler-utils` and `tesseract-ocr` (and `tesseract-ocr-ara` for "
                    "Arabic) to `packages.txt` in the GitHub repo.")
            return
        if not doc["filename"].lower().endswith(".pdf"):
            st.info("Automatic extraction currently supports PDF files. Enter Excel figures manually below.")
            return
        key = f"dc_ext_{doc['id']}"
        st.caption("Reads every page (about 3-5 minutes for a 50-page scan). Results are drafts that need review.")
        if st.button("Run extraction", key=f"dc_runext_{doc['id']}"):
            bar = st.progress(0.0, text="Starting")
            with tempfile.NamedTemporaryFile(suffix=".pdf", delete=False) as f:
                f.write(svc.document_bytes(doc))
                path = f.name
            try:
                st.session_state[key] = extract_statements(path, cache_dir=_ocr_cache_dir(),
                                                           progress=lambda x, m: bar.progress(min(float(x), 1.0), text=m))
            except Exception as e:
                log.exception("extraction failed")
                st.error(f"Extraction failed: {type(e).__name__}: {e}")
                return
            finally:
                os.unlink(path)
            bar.empty()
        res = st.session_state.get(key)
        if res is None:
            return
        for w in res.warnings:
            st.warning(w)
        st.write(f"Statements found on pages: {res.page_map} · reporting period: "
                 + (f"{res.period['start']} → {res.period['end']} ({res.period['days']} days)" if res.period else "not detected"))
        bad = [c for c in res.checks if not c["ok"]]
        if res.checks:
            (st.error if bad else st.success)(f"Balance-sheet footing: {len(res.checks) - len(bad)}/{len(res.checks)} subtotal checks pass."
                                              + (" Re-read the failing lines against the PDF." if bad else ""))
        cur = [d for d in res.drafts if d["current"]]
        for d in cur:
            st.markdown(f"**{STMT_TYPES[d['stmt_type']]}** · page {d['page']} · period end {d['period_end']} · "
                        f"basis detected: {d.get('consolidation') or 'unknown'}")
            st.dataframe(pd.DataFrame([{"Line item": FIELD_BY_KEY[i["std_key"]].label, "Value": i["value"],
                                        "Original label": i["label_original"], "Page": i.get("page"),
                                        "How": i.get("method"), "OCR conf.": i.get("ocr_conf"), "Note": i.get("note", "")}
                                       for i in d["items"]]), hide_index=True,
                         column_config={"Value": st.column_config.NumberColumn(format="%.2f")})
            for i in d["items"]:
                if i.get("note"):
                    st.caption(f"ℹ️ {FIELD_BY_KEY[i['std_key']].label}: {i['note']}")
            if res.unmapped.get(d["stmt_type"]):
                with st.expander(f"Rows not mapped to a standard item ({len(res.unmapped[d['stmt_type']])})"):
                    st.dataframe(pd.DataFrame([{"Page": p, "Label": l, "Values": str(v)} for p, l, v in res.unmapped[d["stmt_type"]]]),
                                 hide_index=True)
        if not cur:
            return
        basis_default = next((d["consolidation"] for d in cur if d.get("consolidation")), "consolidated")
        basis = st.selectbox("Basis of these statements", list(CONSOLIDATION), format_func=CONSOLIDATION.get,
                             index=list(CONSOLIDATION).index(basis_default), key=f"dc_exbasis_{doc['id']}")
        if st.button("💾 Save extracted drafts for review", key=f"dc_exsave_{doc['id']}"):
            for d in cur:
                if not d["period_end"] or not d["period_type"]:
                    st.error(f"{STMT_TYPES[d['stmt_type']]}: period end/type not detected - enter this statement manually.")
                    continue
                try:
                    r = svc.save_statement(ticker=sym, kind=kind, stmt_type=d["stmt_type"], period_type=d["period_type"],
                                           period_end=d["period_end"], period_start=d["period_start"], consolidation=basis,
                                           currency=d["currency"], unit=d["unit"], items=d["items"], source_doc_id=doc["id"],
                                           entered_by="OCR extraction", origin="extracted:ocr")
                    st.write(f"{STMT_TYPES[d['stmt_type']]}: {r.outcome}")
                    _show_issues(r.issues)
                except Exception as e:
                    log.exception("saving extracted draft failed")
                    st.error(f"Could not save {d['stmt_type']}: {type(e).__name__}: {e}")
            _bump()


def _doc_label(d: dict) -> str:
    return f"{d['filename']} · {DOC_TYPES.get(d['doc_type'], d['doc_type'])} · stored {d['retrieved_at'][:10]}"


def _report_result(res):
    msg = {"created": "Saved as a new statement (needs review).",
           "updated_draft": "Draft updated (needs review).",
           "new_version": f"Saved as version {res.statement['version']} - a restatement of a verified statement. "
                          "The previous verified version stays in use until this one is verified.",
           "duplicate": "Identical figures are already stored for this period - nothing was saved."}[res.outcome]
    (st.info if res.outcome == "duplicate" else st.success)(msg)
    if res.changes:
        st.dataframe(pd.DataFrame(res.changes, columns=["Line item", "Previous (EGP)", "New (EGP)"]), hide_index=True)
    _show_issues(res.issues)


# ----------------------------------------------------------------- main view
def render_data_center(sym: str, name: str, is_bank: bool):
    svc, kind = get_service(), kind_of(is_bank)
    st.markdown(f"### 🗄️ Data Center · {name}")
    if getattr(svc, "init_error", None):
        st.error(svc.init_error)
    if not svc.store.persistent:
        st.warning("Temporary storage: files and data are lost when Streamlit Cloud restarts. "
                   "Configure Supabase in the app secrets for permanent storage.")
    can_write = _can_write(svc)

    top1, top2 = st.columns([4, 1])
    top1.caption("Official-source statements only count once they are **verified**. Automated discovery of new "
                 "filings is not built yet (planned stage 4); add filings manually below.")
    if top2.button("🔄 Refresh data", key=f"dc_refresh_{sym}"):
        _bump()
        st.rerun()

    try:
        allst, docs = svc.all_statements(sym), svc.documents(sym)
    except Exception as e:
        log.exception("storage read failed")
        st.error(f"Could not read storage: {type(e).__name__}: {e}")
        return
    latest = svc.latest_versions(sym)
    docmap = {d["id"]: d for d in docs}

    m1, m2, m3 = st.columns(3)
    last = svc.last_retrieval(sym)
    m1.metric("Last document stored", last[:10] if last else "—")
    m2.metric("Verified statements", sum(s["status"] == "verified" for s in latest))
    m3.metric("Awaiting review", sum(s["status"] != "verified" for s in latest))

    tab_latest, tab_add, tab_review, tab_arch, tab_docs = st.tabs(
        ["Latest", "➕ Add data", "🔍 Review", "🗂️ Archive", "📎 Documents"])

    # ---- Latest -----------------------------------------------------------
    with tab_latest:
        if not latest:
            st.info("No statements stored yet. Use **Add data** to upload a filing and enter its figures.")
        else:
            by_period: dict[tuple, dict] = {}
            for s in latest:
                by_period.setdefault(period_key(s), {})[s["stmt_type"]] = s
            hist = {}
            for s in allst:
                if s["status"] == "verified":
                    hist.setdefault(stmt_key(s), []).append(s["version"])

            def cell(s):
                if s is None:
                    return "—"
                if s["status"] == "verified":
                    return f"✅ v{s['version']}"
                prev = hist.get(stmt_key(s))
                return f"⏳ v{s['version']} (restatement; v{max(prev)} in use)" if prev else f"⏳ v{s['version']} review"

            rows = [{"Period end": k[1], "Type": k[2], "Basis": k[3], "Income": cell(d.get("income")),
                     "Balance": cell(d.get("balance")), "Cash flow": cell(d.get("cashflow"))}
                    for k, d in sorted(by_period.items(), key=lambda kv: kv[0][1], reverse=True)]
            st.dataframe(pd.DataFrame(rows), hide_index=True)
            _, _, _, rep = official_frames(sym)
            if rep.get("years"):
                st.caption(f"Feeding the model: {rep['basis']} · {', '.join(y[:4] for y in rep['years'])}. "
                           + ("Derived by identity: " + "; ".join(rep["derived"]) + "." if rep["derived"] else ""))
            for ex in rep.get("excluded", []):
                st.caption(f"Not used: {ex}")
            stmap = {s["id"]: s for s in latest}
            order = [s["id"] for s in sorted(latest, key=lambda s: (s["period_end"], s["stmt_type"]), reverse=True)]
            pick = stmap[st.selectbox("View statement", order, format_func=lambda i: _label(stmap[i]),
                                      key=f"dc_view_{sym}")]
            d = docmap.get(pick.get("source_doc_id"))
            st.caption(f"Currency {pick['currency']} · units: {pick['unit']} · basis: {pick['consolidation']} · "
                       f"period {pick.get('period_start') or '—'} → {pick['period_end']} · "
                       f"source: {d['filename'] if d else 'missing'}"
                       + (f" · reviewed by {pick['reviewed_by']}" if pick.get("reviewed_by") else ""))
            if pick["status"] != "verified":
                st.warning("Unverified figures - not used by the model and not confirmed financial information.")
            st.dataframe(pd.DataFrame([{"Line item": FIELD_BY_KEY[i["std_key"]].label,
                                        "Original label": i["label_original"], "Value": i["value"]}
                                       for i in pick["items"] if i["std_key"] in FIELD_BY_KEY]),
                         hide_index=True, column_config={"Value": st.column_config.NumberColumn(format="%.2f")})

    # ---- Add data ---------------------------------------------------------
    with tab_add:
        if not can_write:
            st.info("Editing is disabled.")
        else:
            st.markdown("**1 · Store the source document**")
            with st.form(f"dc_upload_{sym}", clear_on_submit=True):
                f = st.file_uploader("Filing (PDF or Excel)", type=["pdf", "xlsx", "xls"])
                url = st.text_input("Original source URL (EGX / FRA / company IR)")
                pub = st.text_input("Publication date (YYYY-MM-DD, optional)")
                c1, c2 = st.columns(2)
                dtype = c1.selectbox("Document type", list(DOC_TYPES), format_func=DOC_TYPES.get)
                pend = c2.text_input("Period end (YYYY-MM-DD, optional)")
                go = st.form_submit_button("Store document")
            if go:
                if f is None:
                    st.error("Choose a file first.")
                elif (pub and not parse_date(pub)) or (pend and not parse_date(pend)):
                    st.error("Dates must look like 2024-12-31.")
                else:
                    try:
                        doc, created = svc.add_document(sym, f.name, f.getvalue(), source_url=url, publication_date=pub,
                                                        doc_type=dtype, period_end=pend, content_type=f.type or "")
                        _bump()
                        st.success("Document stored." if created else f"Already stored as '{doc['filename']}' - duplicate skipped.")
                    except Exception as e:
                        log.exception("add_document failed")
                        st.error(f"Could not store the document: {type(e).__name__}: {e}")
                    docs = svc.documents(sym)
                    docmap = {d["id"]: d for d in docs}

            st.markdown("**2 · Enter the statement**")
            if not docs:
                st.info("Store a source document first - every statement must be traceable to one.")
            else:
                doc = docmap[st.selectbox("Source document", [d["id"] for d in docs],
                                          format_func=lambda i: _doc_label(docmap[i]), key=f"dc_doc_{sym}")]
                if doc["filename"].lower().endswith(".pdf"):
                    _extraction_panel(svc, sym, kind, doc)
                c1, c2, c3 = st.columns(3)
                stype = c1.selectbox("Statement", list(STMT_TYPES), format_func=STMT_TYPES.get, key=f"dc_st_{sym}")
                ptype = c2.selectbox("Period", list(PERIOD_TYPES), format_func=PERIOD_TYPES.get, key=f"dc_pt_{sym}")
                basis = c3.selectbox("Basis", list(CONSOLIDATION), format_func=CONSOLIDATION.get, key=f"dc_bs_{sym}")
                c4, c5, c6, c7 = st.columns(4)
                cur = c4.text_input("Currency", "EGP", key=f"dc_cur_{sym}")
                unit = c5.selectbox("Units", list(UNITS), index=1, key=f"dc_un_{sym}")
                y = date.today().year - 1
                pe = c6.date_input("Period end", date(y, 12, 31), key=f"dc_pe_{sym}")
                ps = c7.date_input("Period start", date(y, 1, 1), key=f"dc_ps_{sym}",
                                   disabled=(stype == "balance"))
                existing = next((s for s in latest if s["stmt_type"] == stype and s["period_end"] == str(pe)
                                 and s["period_type"] == ptype and s["consolidation"] == basis), None)
                if existing:
                    st.info(f"A {existing['status'].replace('_', ' ')} v{existing['version']} already exists for this period. "
                            "Saving different figures updates the draft or creates a restatement version.")
                items = _editor(kind, stype, existing["items"] if existing else [],
                                f"dc_ed_{sym}_{stype}_{ptype}_{basis}_{pe}_{existing['version'] if existing else 0}")
                who = st.text_input("Entered by", key=f"dc_by_{sym}")
                if st.button("💾 Save for review", key=f"dc_save_{sym}"):
                    try:
                        res = svc.save_statement(
                            ticker=sym, kind=kind, stmt_type=stype, period_type=ptype, period_end=pe.isoformat(),
                            period_start=None if stype == "balance" else ps.isoformat(), consolidation=basis,
                            currency=cur, unit=unit, items=items, source_doc_id=doc["id"], entered_by=who)
                        _bump()
                        _report_result(res)
                    except Exception as e:
                        log.exception("save_statement failed")
                        st.error(f"Could not save: {type(e).__name__}: {e}")

    # ---- Review -----------------------------------------------------------
    with tab_review:
        if not latest:
            st.info("Nothing to review yet.")
        else:
            rvmap = {x["id"]: x for x in latest}
            rvorder = [x["id"] for x in sorted(latest, key=lambda x: (x["status"] == "verified", x["period_end"]))]
            s = rvmap[st.selectbox("Statement", rvorder, format_func=lambda i: _label(rvmap[i]), key=f"dc_rv_{sym}")]
            d = docmap.get(s.get("source_doc_id"))
            if d:
                c1, c2 = st.columns([3, 2])
                c1.caption(f"Source: {d['filename']} · published {d.get('publication_date') or '—'} · "
                           f"stored {d['retrieved_at'][:10]}")
                if d.get("source_url"):
                    c2.link_button("Open original source", d["source_url"])
                try:
                    st.download_button("⬇️ Download source document", svc.document_bytes(d), file_name=d["filename"],
                                       key=f"dc_dl_{sym}_{s['id']}")
                except Exception as e:
                    st.error(f"Document unavailable: {type(e).__name__}")
            else:
                st.error("No source document linked to this statement.")
            _show_issues(svc.revalidate(s, kind))
            if not can_write:
                st.info("Editing is disabled.")
            else:
                st.caption(f"Currency {s['currency']} · units {s['unit']} · {s['consolidation']} · "
                           f"{s.get('period_start') or '—'} → {s['period_end']}. Edit values to correct them; "
                           "a verified statement becomes a new version.")
                items = _editor(kind, s["stmt_type"], s["items"], f"dc_rev_ed_{sym}_{s['id']}_{s['version']}")
                for it in s["items"]:
                    if it.get("note") or it.get("method") in ("rule", "narrative"):
                        st.caption(f"ℹ️ {FIELD_BY_KEY[it['std_key']].label} ({it.get('method', 'manual')}, p.{it.get('page', '?')}): "
                                   f"{it.get('note', '')}")
                b1, b2 = st.columns(2)
                if b1.button("💾 Save corrections", key=f"dc_rsave_{s['id']}"):
                    try:
                        res = svc.save_statement(
                            ticker=sym, kind=kind, stmt_type=s["stmt_type"], period_type=s["period_type"],
                            period_end=s["period_end"], period_start=s.get("period_start"),
                            consolidation=s["consolidation"], currency=s["currency"], unit=s["unit"], items=items,
                            source_doc_id=s["source_doc_id"], entered_by=s.get("entered_by", ""))
                        _bump()
                        _report_result(res)
                    except Exception as e:
                        log.exception("review save failed")
                        st.error(f"Could not save: {type(e).__name__}: {e}")
                if s["status"] != "verified":
                    reviewer = b2.text_input("Reviewer name", key=f"dc_rn_{s['id']}")
                    st.caption("Verification applies to the **saved** version - save corrections first. "
                               "It is blocked while any error remains.")
                    if st.button("✅ Mark as verified", key=f"dc_ver_{s['id']}"):
                        try:
                            svc.verify(s["id"], reviewer, kind)
                            _bump()
                            st.success("Verified. It can now feed the model.")
                            st.rerun()
                        except Exception as e:
                            st.error(str(e))

    # ---- Archive ----------------------------------------------------------
    with tab_arch:
        if not allst:
            st.info("The archive is empty.")
        else:
            df = pd.DataFrame([{
                "Period end": s["period_end"], "Statement": STMT_TYPES[s["stmt_type"]], "Basis": s["consolidation"],
                "Period": s["period_type"], "Version": s["version"], "Status": _status_badge(s),
                "Reviewed by": s.get("reviewed_by") or "", "Saved": s["created_at"][:10],
                "Source file": docmap.get(s.get("source_doc_id"), {}).get("filename", "missing"),
                "Source URL": docmap.get(s.get("source_doc_id"), {}).get("source_url") or None,
            } for s in sorted(allst, key=lambda s: (s["period_end"], s["stmt_type"], s["version"]), reverse=True)])
            st.dataframe(df, hide_index=True, column_config={"Source URL": st.column_config.LinkColumn("Source URL")})
            st.download_button("⬇️ Archive (CSV)", df.to_csv(index=False).encode("utf-8-sig"),
                               file_name=f"{sym}_statement_archive.csv", key=f"dc_csv_{sym}")

    # ---- Documents --------------------------------------------------------
    with tab_docs:
        if not docs:
            st.info("No documents stored.")
        else:
            st.dataframe(pd.DataFrame([{
                "File": d["filename"], "Type": DOC_TYPES.get(d["doc_type"], d["doc_type"]),
                "Published": d.get("publication_date") or "", "Stored": d["retrieved_at"][:16].replace("T", " "),
                "Origin": d["origin"], "SHA-256": d["sha256"][:12], "Source URL": d.get("source_url") or None,
            } for d in docs]), hide_index=True, column_config={"Source URL": st.column_config.LinkColumn("Source URL")})
