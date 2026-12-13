"""Command line / scheduled-job entry point.

    python -m datacenter.sources.run --all                       # every ticker that has a source configured
    python -m datacenter.sources.run --tickers JUFO.CA ABUK.CA   # some tickers
    python -m datacenter.sources.run --all --dry-run             # list what would be fetched, store nothing

Storage: SUPABASE_URL / SUPABASE_KEY (service_role) in the environment -> permanent storage; otherwise a local folder.
"""
from __future__ import annotations

import argparse
import json
import os
import sys

from ..service import DataCenterService
from ..stores import LocalStore, SupabaseStore
from .discovery import discover
from .http import DEFAULT_UA, PoliteSession
from .registry import NAMES, load_config


def service_from_env() -> DataCenterService:
    url, key = os.environ.get("SUPABASE_URL"), os.environ.get("SUPABASE_KEY")
    store = SupabaseStore(url, key, os.environ.get("SUPABASE_BUCKET", "datacenter-docs")) if url and key else LocalStore()
    return DataCenterService(store)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--tickers", nargs="*", default=[])
    ap.add_argument("--all", action="store_true")
    ap.add_argument("--extract", choices=["off", "text", "full"], default="text")
    ap.add_argument("--max-new", type=int, default=20)
    ap.add_argument("--interval", type=float, default=3.0, help="seconds between requests to the same site")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--report", default="")
    a = ap.parse_args(argv)
    svc = service_from_env()
    contact = os.environ.get("RETRIEVAL_CONTACT", "")
    session = PoliteSession(user_agent=DEFAULT_UA.replace("contact via repository owner", contact or "contact via repository owner"),
                            min_interval=a.interval)
    tickers = list(NAMES) if a.all else a.tickers
    if not tickers:
        ap.error("give --tickers ... or --all")
    reports, errors = [], 0
    for t in tickers:
        cfg = load_config(svc, t)
        if not (cfg.pages or cfg.docs):
            print(f"{t:8s} no source configured - skipped")
            continue
        rep = discover(svc, t, config=cfg, session=session, extract=a.extract, max_new=a.max_new, dry_run=a.dry_run)
        errors += len(rep.problems)
        print(f"{t:8s} found {rep.found:3d} | already known {rep.known:3d} | new {len(rep.new):2d} | drafts "
              f"{sum(1 for d in rep.drafts if d[2] in ('created', 'updated_draft', 'new_version')):2d} | problems {len(rep.problems)}"
              + (f" | POSSIBLE RESTATEMENT: {rep.restatements}" if rep.restatements else ""))
        for u, why in rep.problems:
            print(f"           ! {u or '-'}: {why}")
        reports.append(rep.as_dict() | ({"candidates": rep.candidates} if a.dry_run else {}))
    if a.report:
        with open(a.report, "w", encoding="utf-8") as f:
            json.dump(reports, f, indent=1, ensure_ascii=False)
    return 0


if __name__ == "__main__":
    sys.exit(main())
