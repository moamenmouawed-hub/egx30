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
    """Run extraction on a stored PDF or Excel filing and save the *drafts* for review. Nothing is verified here."""
    from .extract.document import extract_document
    from .extract.ocr import tools_available
    name = doc["filename"].lower()
    is_pdf, is_xlsx = name.endswith(".pdf"), name.endswith((".xlsx", ".xlsm"))
    with st.expander("🔎 Extract statements from this document"):
        if not (is_pdf or is_xlsx):
            st.info("Automatic extraction supports PDF and Excel (.xlsx). For other files enter the figures manually below.")
            return
        tools = tools_available()
        if is_pdf and not tools["pdftoppm"]:
            st.info("PDF reading needs `poppler-utils` (and `tesseract-ocr` for scanned pages). Add them to `packages.txt` in the repo.")
            return
        lang, prefer_text = "eng", True
        if is_pdf:
            langs = {"English": "eng", "Arabic": "ara", "Arabic + English": "ara+eng"}
            lang = langs[st.selectbox("Document language", list(langs), key=f"dc_exlang_{doc['id']}")]
            prefer_text = not st.checkbox("Force OCR (ignore any embedded text)", key=f"dc_exocr_{doc['id']}")
            if lang != "eng":
                st.caption("Arabic extraction is new: check every figure against the source document.")
            st.caption("PDFs that contain text are read in seconds. Scanned PDFs are OCR'd page by page (about 3-5 minutes for 50 pages).")
        else:
            st.caption("Excel files are read in seconds. Units such as 'EGP in thousands' are detected from the sheet header.")
        key = f"dc_ext_{doc['id']}"
        if st.button("Run extraction", key=f"dc_runext_{doc['id']}"):
            bar = st.progress(0.0, text="Starting")
            suffix = os.path.splitext(doc["filename"])[1] or (".pdf" if is_pdf else ".xlsx")
            with tempfile.NamedTemporaryFile(suffix=suffix, delete=False) as f:
                f.write(svc.document_bytes(doc))
                path = f.name
            try:
                st.session_state[key] = extract_document(path, lang=lang, cache_dir=_ocr_cache_dir(), prefer_text=prefer_text,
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
        st.write(f"Statements found at: {res.page_map} · reporting period: "
                 + (f"{res.period['start']} → {res.period['end']} ({res.period['days']} days)" if res.period else "see each statement below"))
        bad = [c for c in res.checks if not c["ok"]]
        if res.checks:
            (st.error if bad else st.success)(f"Balance-sheet footing: {len(res.checks) - len(bad)}/{len(res.checks)} subtotal checks pass."
                                              + (" Re-read the failing lines against the PDF." if bad else ""))
        cur = [d for d in res.drafts if d["current"]]
        for d in cur:
            st.markdown(f"**{STMT_TYPES[d['stmt_type']]}** · {'sheet' if isinstance(d['page'], str) else 'page'} {d['page']} · "
                        f"period end {d['period_end']} · units: {d['unit']} · basis detected: {d.get('consolidation') or 'unknown'}"
                        + (f" · period read from: {d['period_source']}" if d.get("period_source") else ""))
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
        seg = getattr(res, "segments", None)
        if seg is not None:
            st.markdown(f"**Segment revenue** · {seg.unit} · page {seg.page}")
            sdf = pd.DataFrame(seg.rows, index=seg.columns).T
            sdf.loc["Total"] = seg.total
            st.dataframe(sdf)
            if seg.checks and all(c["ok"] for c in seg.checks):
                st.success("Segments add up to the reported total in every column."
                           + (f" Column {seg.columns[seg.fy_current]} equals the income-statement revenue." if seg.fy_current is not None else ""))
            else:
                st.error("The segment table does not add up - re-read it against the document.")
            for w in seg.warnings:
                st.warning(w)
            st.caption("Shown for reference: segment tables are not stored as statements. Use them to calibrate the segment drivers.")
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
                                           entered_by="Automatic extraction",
                                           origin="extracted:excel" if isinstance(d["page"], str) else
                                           ("extracted:ocr" if any(i.get("ocr_conf", 100) < 100 for i in d["items"]) else "extracted:pdf"))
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


def _retrieval_session():
    from .sources.http import PoliteSession
    return PoliteSession(min_interval=2.0, timeout=30,
                         allow_private=os.environ.get("EGX_ALLOW_PRIVATE_HOSTS_FOR_TESTS") == "1")


def _show_discovery(rep, dry: bool):
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Documents found", rep.found)
    c2.metric("Already stored", rep.known)
    c3.metric("New" if not dry else "Would be new", len(rep.new) if not dry else sum(1 for c in rep.candidates if not c["already_stored"]))
    c4.metric("Drafts saved", sum(1 for d in rep.drafts if d[2] in ("created", "updated_draft", "new_version")))
    if dry and rep.candidates:
        st.dataframe(pd.DataFrame([{"File": c["url"].rsplit("/", 1)[-1], "Looks like": c["kind"].replace("_", " "), "Period": c["period"],
                                    "Language": c["language"], "Published": c["published"], "Stored": "yes" if c["already_stored"] else "no",
                                    "Link text": c["anchor"][:60]} for c in rep.candidates]), hide_index=True)
    for r in rep.restatements:
        st.warning(f"Possible restatement: '{r['new']}' differs from the earlier '{r['earlier']}' for {r['period']}. "
                   "Compare them before verifying anything.")
    if rep.drafts:
        st.dataframe(pd.DataFrame(rep.drafts, columns=["Document", "Statement", "Outcome"]), hide_index=True)
        st.info("New drafts are in the **Review** tab. Nothing is verified automatically.")
    if rep.problems:
        with st.expander(f"Problems ({len(rep.problems)})"):
            for u, why in rep.problems:
                st.write(f"{u or '-'}: {why}")
    if rep.skipped and not dry:
        with st.expander(f"Skipped ({len(rep.skipped)})"):
            for u, why in rep.skipped:
                st.write(f"{u.rsplit('/', 1)[-1] if u else '-'}: {why}")


def _sources_panel(svc, sym: str, can_write: bool):
    from .sources.discovery import discover
    from .sources.registry import NAMES, coverage, load_config, save_override
    cfg = load_config(svc, sym)
    st.markdown(f"**Where to look for {NAMES.get(sym, sym)}'s filings**")
    st.caption("Listed companies must publish their statements on their own website, so the company's investor-relations page is the "
               "uniform source for every ticker. Paste the page that lists results, or links to individual PDF / Excel files "
               "(for example a file copied from the EGX disclosure page). The page is read politely: robots.txt is respected, one "
               "request every 2 seconds, nothing is logged in to.")
    pages = st.text_area("Investor-relations / results pages (one URL per line)", "\n".join(cfg.pages), key=f"dc_src_pages_{sym}", disabled=not can_write)
    docs = st.text_area("Direct document links (one per line)", "\n".join(cfg.docs), key=f"dc_src_docs_{sym}", disabled=not can_write)
    if cfg.note:
        st.caption("Note: " + cfg.note)
    if can_write and st.button("💾 Save sources", key=f"dc_src_save_{sym}"):
        save_override(svc, sym, pages.splitlines(), docs.splitlines(), cfg.note)
        _bump()
        st.success("Saved. These sources are stored in the database and used by the scheduled job too.")
    cfg = load_config(svc, sym)
    last = svc.kv_get(f"discovery:last:{sym}") or {}
    if last:
        st.caption(f"Last run {last.get('at', '')[:16].replace('T', ' ')} UTC: found {last.get('found', 0)}, new {last.get('new', 0)}, "
                   f"drafts {last.get('drafts', 0)}, problems {len(last.get('problems', []))}.")
    modes = {"Store the documents only": "off", "Also read PDFs with text, and Excel, into review drafts": "text",
             "Also OCR scanned PDFs (slow)": "full"}
    mode = modes[st.selectbox("After downloading", list(modes), index=1, key=f"dc_src_mode_{sym}")]
    b1, b2 = st.columns(2)
    if cfg.status != "configured":
        st.info("No source is configured for this ticker yet - add a page or document link above.")
    else:
        if b1.button("🔎 Check (nothing is stored)", key=f"dc_src_check_{sym}"):
            with st.spinner("Reading the source pages..."):
                _show_discovery(discover(svc, sym, config=cfg, session=_retrieval_session(), dry_run=True), dry=True)
        if can_write and b2.button("⬇️ Retrieve new filings", key=f"dc_src_run_{sym}"):
            with st.spinner("Downloading and reading new documents..."):
                rep = discover(svc, sym, config=cfg, session=_retrieval_session(), extract=mode, max_new=10)
            _bump()
            _show_discovery(rep, dry=False)
    st.markdown("**Coverage - all tickers**")
    st.dataframe(pd.DataFrame(coverage(svc)), hide_index=True)
    st.caption("A scheduled GitHub job (see README) runs the same retrieval for every configured ticker, so new filings appear "
               "without anyone opening the app.")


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

    tab_latest, tab_add, tab_review, tab_arch, tab_docs, tab_src = st.tabs(
        ["Latest", "➕ Add data", "🔍 Review", "🗂️ Archive", "📎 Documents", "🌐 Sources"])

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

    # ---- Sources (automatic retrieval) ------------------------------------
    with tab_src:
        _sources_panel(svc, sym, can_write)
