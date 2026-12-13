"""OCR layer: poppler (pdftoppm) renders pages, Tesseract returns word boxes. No Python OCR packages needed.

System packages (Streamlit Cloud: packages.txt): poppler-utils, tesseract-ocr, tesseract-ocr-ara (Arabic filings).
Text-layer PDFs should use pdf_text_layer() first; OCR is the fallback when a page has no text layer.
"""
from __future__ import annotations

import csv
import hashlib
import html
import io
import json
import re
import shutil
import subprocess
import tempfile
from dataclasses import asdict, dataclass, field
from pathlib import Path

from PIL import Image


@dataclass
class Word:
    text: str
    conf: float
    left: int
    top: int
    width: int
    height: int

    @property
    def right(self): return self.left + self.width
    @property
    def cy(self): return self.top + self.height / 2


@dataclass
class PageOCR:
    page: int
    dpi: int
    rotation: int
    width: int
    height: int
    words: list[Word] = field(default_factory=list)


def quality(p: "PageOCR") -> int:
    """Number of confidently read words - used to pick the right page rotation."""
    return sum(1 for w in p.words if w.conf >= 70)


def tools_available() -> dict:
    return {"tesseract": shutil.which("tesseract") is not None, "pdftoppm": shutil.which("pdftoppm") is not None}


def languages() -> list[str]:
    try:
        out = subprocess.run(["tesseract", "--list-langs"], capture_output=True, text=True, timeout=20).stdout
        return [l.strip() for l in out.splitlines()[1:] if l.strip()]
    except Exception:
        return []


def pdf_text_layer(pdf: str, page: int) -> str:
    """Embedded text, if any (empty for scans). Uses pdftotext."""
    try:
        return subprocess.run(["pdftotext", "-f", str(page), "-l", str(page), "-layout", pdf, "-"],
                              capture_output=True, text=True, timeout=60).stdout.strip()
    except Exception:
        return ""


def page_count(pdf: str) -> int:
    out = subprocess.run(["pdfinfo", pdf], capture_output=True, text=True, timeout=30).stdout
    for line in out.splitlines():
        if line.startswith("Pages:"):
            return int(line.split()[1])
    raise RuntimeError("Could not read page count")


def file_sha(pdf: str) -> str:
    h = hashlib.sha256()
    with open(pdf, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _render(pdf: str, page: int, dpi: int, workdir: Path) -> Path:
    prefix = workdir / f"p{page}"
    subprocess.run(["pdftoppm", "-r", str(dpi), "-f", str(page), "-l", str(page), "-gray", "-png", pdf, str(prefix)],
                   check=True, capture_output=True, timeout=120)
    found = sorted(workdir.glob(f"p{page}-*.png"))
    if not found:
        raise RuntimeError(f"pdftoppm produced no image for page {page}")
    return found[0]


def _tesseract(img: Path, lang: str, psm: int) -> list[Word]:
    try:
        r = subprocess.run(["tesseract", str(img), "stdout", "-l", lang, "--psm", str(psm), "tsv"],
                           capture_output=True, text=True, timeout=180)
    except FileNotFoundError:
        raise RuntimeError("Tesseract is not installed (add tesseract-ocr to packages.txt) - this page has no text layer, "
                           "so it needs OCR.") from None
    if r.returncode != 0 and "Failed loading language" in (r.stderr or ""):
        raise RuntimeError(f"Tesseract language data for '{lang}' is not installed (add tesseract-ocr-ara to packages.txt "
                           "for Arabic).")
    words = []
    for row in csv.DictReader(io.StringIO(r.stdout), delimiter="\t", quoting=csv.QUOTE_NONE):
        if row.get("level") != "5" or not (row.get("text") or "").strip():
            continue
        words.append(Word(row["text"].strip(), float(row["conf"]), int(row["left"]), int(row["top"]),
                          int(row["width"]), int(row["height"])))
    return words


def has_text_layer(pdf: str, page: int, min_chars: int = 40) -> bool:
    return len(re.sub(r"\s+", "", pdf_text_layer(pdf, page))) >= min_chars


def words_from_text_layer(pdf: str, page: int, scale: float = 300 / 72) -> PageOCR:
    """Word boxes straight from the PDF's embedded text (poppler pdftotext -bbox), scaled to a 300-dpi grid so the
    table parser behaves exactly as it does for OCR output. Confidence is 100 (no recognition step)."""
    out = subprocess.run(["pdftotext", "-bbox", "-f", str(page), "-l", str(page), pdf, "-"],
                         capture_output=True, text=True, timeout=120).stdout
    m = re.search(r'<page width="([\d.]+)" height="([\d.]+)"', out)
    if not m:
        raise RuntimeError(f"pdftotext returned no page geometry for page {page}")
    words = []
    for x0, y0, x1, y1, txt in re.findall(r'<word xMin="([\d.]+)" yMin="([\d.]+)" xMax="([\d.]+)" yMax="([\d.]+)">(.*?)</word>', out):
        txt = html.unescape(txt).strip()
        if txt:
            words.append(Word(txt, 100.0, int(float(x0) * scale), int(float(y0) * scale),
                              max(1, int((float(x1) - float(x0)) * scale)), max(1, int((float(y1) - float(y0)) * scale))))
    words = _fix_visual_arabic(pdf, page, words)
    return PageOCR(page, 300, 0, int(float(m.group(1)) * scale), int(float(m.group(2)) * scale), words)


def _fix_visual_arabic(pdf: str, page: int, words: list[Word]) -> list[Word]:
    """pdftotext -bbox may deliver Arabic words with their letters in visual (reversed) order. The plain-text mode delivers
    them in logical order, so compare the two: whichever orientation of the box words appears in the logical text more often
    is the right one for the whole page."""
    from .textnorm import ARABIC_RE, normalize_text
    LETTER = re.compile(r"[\u0621-\u064a\u0671-\u06d3\ufb50-\ufdff\ufe70-\ufefc]")      # letters only: digits stay as they are
    arabic = [w for w in words if len(LETTER.findall(normalize_text(w.text))) >= 2]
    if len(arabic) < 3:
        return words
    logical = subprocess.run(["pdftotext", "-f", str(page), "-l", str(page), pdf, "-"], capture_output=True, text=True,
                             timeout=120).stdout
    vocab = set(normalize_text(x) for x in logical.split())
    as_is = sum(normalize_text(w.text) in vocab for w in arabic)
    rev = sum(normalize_text(w.text)[::-1] in vocab for w in arabic)
    if rev <= as_is:
        return words
    return [Word(normalize_text(w.text)[::-1], w.conf, w.left, w.top, w.width, w.height)
            if len(LETTER.findall(normalize_text(w.text))) >= 2 else w for w in words]


def read_page(pdf: str, page: int, dpi: int = 300, lang: str = "eng", rotation: int | None = None,
              cache_dir=None, prefer_text: bool = True) -> PageOCR:
    """Words of one page: from the embedded text layer when there is one, otherwise by OCR."""
    if prefer_text and has_text_layer(pdf, page):
        return words_from_text_layer(pdf, page)
    return ocr_page(pdf, page, dpi, lang, rotation=rotation, cache_dir=cache_dir)


def ocr_page(pdf: str, page: int, dpi: int = 300, lang: str = "eng", psm: int = 6, rotation: int | None = None,
             cache_dir: str | Path | None = None) -> PageOCR:
    """OCR one page. rotation=None auto-detects (tries 0/90/270 when page yields almost no words)."""
    cache = None
    if cache_dir:
        Path(cache_dir).mkdir(parents=True, exist_ok=True)
        cache = Path(cache_dir) / f"{file_sha(pdf)[:12]}_p{page}_d{dpi}_{lang}.json"
        if cache.exists():
            d = json.loads(cache.read_text())
            return PageOCR(d["page"], d["dpi"], d["rotation"], d["width"], d["height"], [Word(**w) for w in d["words"]])
    with tempfile.TemporaryDirectory() as td:
        img = _render(pdf, page, dpi, Path(td))
        best = None
        for rot in ([rotation] if rotation is not None else [0, 90, 270]):
            path = img
            if rot:
                im = Image.open(img).rotate(rot, expand=True)
                path = Path(td) / f"rot{rot}.png"
                im.save(path)
            w, h = Image.open(path).size
            words = _tesseract(path, lang, psm)
            cand = PageOCR(page, dpi, rot, w, h, words)
            if best is None or quality(cand) > 1.3 * quality(best):   # rotate only on a clear gain
                best = cand
            if rotation is None and len(words) >= 15 and quality(cand) >= 0.6 * len(words):
                break
    if cache:
        cache.write_text(json.dumps({"page": best.page, "dpi": best.dpi, "rotation": best.rotation, "width": best.width,
                                     "height": best.height, "words": [asdict(w) for w in best.words]}))
    return best
