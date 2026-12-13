"""Text normalisation shared by the PDF, OCR and Excel extractors (English and Arabic)."""
from __future__ import annotations

import re
import unicodedata

_DIGITS = {**{0x0660 + i: str(i) for i in range(10)}, **{0x06F0 + i: str(i) for i in range(10)}}   # Arabic-Indic / Persian
_PUNCT = {0x066C: ",", 0x060C: ",", 0x066B: ".", 0x2212: "-", 0x2013: "-", 0x2014: "-"}
_BIDI = re.compile("[\u200e\u200f\u202a-\u202e\u2066-\u2069\ufeff]")
ARABIC_RE = re.compile("[\u0600-\u06ff\u0750-\u077f\ufb50-\ufdff\ufe70-\ufeff]")
_TASHKEEL = re.compile("[\u064b-\u065f\u0670\u0640]")                 # diacritics + tatweel
_ALEF = str.maketrans({"أ": "ا", "إ": "ا", "آ": "ا", "ٱ": "ا", "ى": "ي", "ة": "ه", "ؤ": "و", "ئ": "ي"})


def normalize_text(s: str) -> str:
    """Arabic-Indic digits -> ASCII, Arabic separators -> ASCII, direction marks removed."""
    s = unicodedata.normalize("NFKC", s)            # presentation forms (e.g. the lam-alef ligature) -> plain letters
    return _BIDI.sub("", s.translate({**_DIGITS, **_PUNCT}))


def has_arabic(s: str) -> bool:
    return bool(ARABIC_RE.search(s))


def norm_arabic(label: str) -> str:
    """Canonical form for label matching: no diacritics, unified letter forms, no digits/punctuation."""
    s = normalize_text(label)
    s = _TASHKEEL.sub("", s).translate(_ALEF)
    s = re.sub(r"\(\s*\d+\s*\)", " ", s)                              # note references
    s = re.sub(r"[^\u0600-\u06ffa-zA-Z ]+", " ", s)
    s = re.sub(r"\s+", " ", s).strip()
    # Many PDF text layers deliver the lam-alef ligature reversed ("الالتزامات" -> "االلتزامات", "عملاء" -> "عمالء"). The same
    # swap is applied to the label keys, so a clean and an artefact-bearing document both match.
    return s.replace("لا", "ال")
