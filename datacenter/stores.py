"""Persistence back-ends.

* SupabaseStore - permanent (Postgres + private file bucket). Use this on Streamlit Cloud.
* LocalStore    - SQLite + files in ./.datacenter_local. For development/tests only:
                  Streamlit Community Cloud wipes the local disk on restart.

Both expose the same small interface so the service layer is back-end agnostic.
Documents and statements are persisted as JSON-compatible dicts.
"""
from __future__ import annotations

import json
import re
import sqlite3
import threading
from abc import ABC, abstractmethod
from pathlib import Path


def safe_name(name: str) -> str:
    return re.sub(r"[^A-Za-z0-9._-]+", "_", name)[:120] or "file"


class Store(ABC):
    persistent = False
    label = "abstract"

    @abstractmethod
    def find_document(self, ticker: str, sha256: str) -> dict | None: ...
    @abstractmethod
    def add_document(self, doc: dict, content: bytes) -> dict: ...
    @abstractmethod
    def list_documents(self, ticker: str) -> list[dict]: ...
    @abstractmethod
    def get_document_bytes(self, doc: dict) -> bytes: ...
    @abstractmethod
    def insert_statement(self, stmt: dict) -> None: ...
    @abstractmethod
    def update_statement(self, stmt: dict) -> None: ...
    @abstractmethod
    def list_statements(self, ticker: str) -> list[dict]: ...
    @abstractmethod
    def get_statement(self, stmt_id: str) -> dict | None: ...
    @abstractmethod
    def kv_get(self, key: str) -> dict | None: ...
    @abstractmethod
    def kv_set(self, key: str, value: dict) -> None: ...


# --------------------------------------------------------------------- local
class LocalStore(Store):
    persistent = False
    label = "Local disk (temporary)"

    def __init__(self, root: str | Path = ".datacenter_local"):
        self.root = Path(root)
        (self.root / "files").mkdir(parents=True, exist_ok=True)
        self.db = self.root / "dc.sqlite"
        self._lock = threading.Lock()
        with self._conn() as c:
            c.execute("create table if not exists documents(id text primary key, ticker text, sha256 text, data text)")
            c.execute("create table if not exists statements(id text primary key, ticker text, data text)")
            c.execute("create table if not exists kv(key text primary key, data text)")

    def _conn(self):
        return sqlite3.connect(self.db, timeout=30)

    def find_document(self, ticker, sha256):
        with self._conn() as c:
            r = c.execute("select data from documents where ticker=? and sha256=?", (ticker, sha256)).fetchone()
        return json.loads(r[0]) if r else None

    def add_document(self, doc, content):
        path = self.root / "files" / doc["ticker"] / f"{doc['sha256'][:16]}_{safe_name(doc['filename'])}"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content)
        doc = {**doc, "storage_path": str(path.relative_to(self.root))}
        with self._lock, self._conn() as c:
            c.execute("insert into documents values(?,?,?,?)", (doc["id"], doc["ticker"], doc["sha256"], json.dumps(doc)))
        return doc

    def list_documents(self, ticker):
        with self._conn() as c:
            rows = c.execute("select data from documents where ticker=?", (ticker,)).fetchall()
        return sorted((json.loads(r[0]) for r in rows), key=lambda d: d.get("retrieved_at", ""), reverse=True)

    def get_document_bytes(self, doc):
        return (self.root / doc["storage_path"]).read_bytes()

    def insert_statement(self, stmt):
        with self._lock, self._conn() as c:
            c.execute("insert into statements values(?,?,?)", (stmt["id"], stmt["ticker"], json.dumps(stmt)))

    def update_statement(self, stmt):
        with self._lock, self._conn() as c:
            c.execute("update statements set data=? where id=?", (json.dumps(stmt), stmt["id"]))

    def list_statements(self, ticker):
        with self._conn() as c:
            rows = c.execute("select data from statements where ticker=?", (ticker,)).fetchall()
        return [json.loads(r[0]) for r in rows]

    def get_statement(self, stmt_id):
        with self._conn() as c:
            r = c.execute("select data from statements where id=?", (stmt_id,)).fetchone()
        return json.loads(r[0]) if r else None

    def kv_get(self, key):
        with self._conn() as c:
            r = c.execute("select data from kv where key=?", (key,)).fetchone()
        return json.loads(r[0]) if r else None

    def kv_set(self, key, value):
        with self._lock, self._conn() as c:
            c.execute("insert into kv(key, data) values(?, ?) on conflict(key) do update set data=excluded.data", (key, json.dumps(value)))


# ------------------------------------------------------------------ supabase
class SupabaseStore(Store):
    """Needs the tables in supabase_schema.sql and a private storage bucket.

    Use the *service_role* key and keep it in st.secrets / environment only.
    Row-level security is enabled with no public policies, so the key is the only way in.
    """
    persistent = True
    label = "Supabase (permanent)"

    def __init__(self, url: str, key: str, bucket: str = "datacenter-docs"):
        from supabase import create_client  # imported lazily so local use needs no dependency
        self.c = create_client(url, key)
        self.bucket = bucket

    def find_document(self, ticker, sha256):
        r = self.c.table("dc_documents").select("data").eq("ticker", ticker).eq("sha256", sha256).limit(1).execute()
        return r.data[0]["data"] if r.data else None

    def add_document(self, doc, content):
        path = f"{doc['ticker']}/{doc['sha256'][:16]}_{safe_name(doc['filename'])}"
        self.c.storage.from_(self.bucket).upload(path, content, {
            "content-type": doc.get("content_type") or "application/octet-stream", "upsert": "true"})
        doc = {**doc, "storage_path": path}
        self.c.table("dc_documents").insert({"id": doc["id"], "ticker": doc["ticker"], "sha256": doc["sha256"],
                                             "data": doc}).execute()
        return doc

    def list_documents(self, ticker):
        r = self.c.table("dc_documents").select("data").eq("ticker", ticker).execute()
        return sorted((x["data"] for x in r.data), key=lambda d: d.get("retrieved_at", ""), reverse=True)

    def get_document_bytes(self, doc):
        return self.c.storage.from_(self.bucket).download(doc["storage_path"])

    @staticmethod
    def _row(s):
        return {"id": s["id"], "ticker": s["ticker"], "stmt_type": s["stmt_type"], "period_end": s["period_end"],
                "period_type": s["period_type"], "consolidation": s["consolidation"], "version": s["version"],
                "status": s["status"], "data": s}

    def insert_statement(self, stmt):
        self.c.table("dc_statements").insert(self._row(stmt)).execute()

    def update_statement(self, stmt):
        self.c.table("dc_statements").update(self._row(stmt)).eq("id", stmt["id"]).execute()

    def list_statements(self, ticker):
        r = self.c.table("dc_statements").select("data").eq("ticker", ticker).execute()
        return [x["data"] for x in r.data]

    def get_statement(self, stmt_id):
        r = self.c.table("dc_statements").select("data").eq("id", stmt_id).limit(1).execute()
        return r.data[0]["data"] if r.data else None

    def kv_get(self, key):
        r = self.c.table("dc_kv").select("data").eq("key", key).limit(1).execute()
        return r.data[0]["data"] if r.data else None

    def kv_set(self, key, value):
        self.c.table("dc_kv").upsert({"key": key, "data": value}).execute()
