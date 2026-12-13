"""One entry point for every supported filing format."""
from __future__ import annotations

from pathlib import Path

from .statements import ExtractionResult


def extract_document(path: str, *, lang: str = "eng", cache_dir: str | None = None, progress=None,
                     prefer_text: bool = True) -> ExtractionResult:
    """PDF (text layer read directly, scanned pages OCR'd) or Excel (.xlsx / .xlsm) -> draft statements."""
    ext = Path(path).suffix.lower()
    if ext in (".xlsx", ".xlsm"):
        from .excel import extract_excel
        return extract_excel(path, progress=progress)
    if ext == ".xls":
        raise ValueError("Old .xls files are not supported - open it in Excel, save as .xlsx and upload that.")
    if ext == ".pdf":
        from .statements import extract_statements
        return extract_statements(path, cache_dir=cache_dir, lang=lang, progress=progress, prefer_text=prefer_text)
    raise ValueError(f"Unsupported file type '{ext}'. Use PDF or Excel (.xlsx).")


def draft_origin(draft: dict) -> str:
    """'extracted:excel' / 'extracted:ocr' (any recognised-by-OCR figure) / 'extracted:pdf' (embedded text)."""
    if isinstance(draft.get("page"), str):
        return "extracted:excel"
    return "extracted:ocr" if any(i.get("ocr_conf", 100) < 100 for i in draft["items"]) else "extracted:pdf"
