"""Work out what a filing link is from its URL and anchor text: kind, period, language, publication date.

Patterns come from real IR file names, e.g. juhayna1h25earningsrelease.pdf, jufo9m23ereng.pdf, er1q24eng.pdf,
fy24earningreleaseenglish.pdf, 4Q25-Earnings-Release-English-Final-version.pdf, ER-FY25-ARB-Final_.pdf,
Abu-Qir-FS-as-of-31-12-2025-English-version.pdf. Nothing is guessed: unknown fields stay None.
"""
from __future__ import annotations

import re
import urllib.parse
from dataclasses import dataclass
from datetime import date, datetime, timezone

from ..extract.textnorm import norm_arabic, normalize_text

STATEMENT_WORDS = re.compile(r"financial[ ._-]*statements?|(?<![a-z])fs(?![a-z])|financials(?![a-z])|قوائم[ ]*مالي|القوائم[ ]*المالي|balance[ ]*sheet|audited|reviewed", re.I)
EARNINGS_WORDS = re.compile(r"earnings?|results?|(?<![a-z])er(?=[ _.\d-]|$|eng|arb)|نتائج|business[ ]*review|press[ ]*release", re.I)
PRESENTATION_WORDS = re.compile(r"presentation|(?<![a-z])ppt(?![a-z])|investor[ ]*deck|roadshow|عرض[ ]*تقديمي|slides", re.I)
JUNK_WORDS = re.compile(r"sustainability|esg|governance|policy|code[ ]*of|brochure|newsletter|csr|annual[ ]*general|agm|invitation|proxy|"
                        r"dividend[ ]*notice|press[ ]*kit|catalog", re.I)
ANNUAL_REPORT = re.compile(r"annual[ ]*report|التقرير[ ]*السنوي", re.I)


_MONTHS = {m: i + 1 for i, m in enumerate(["january", "february", "march", "april", "may", "june", "july", "august", "september",
                                              "october", "november", "december"])}
_MONTH_RE = "|".join(_MONTHS)


@dataclass
class Classification:
    kind: str                      # statements | earnings_release | annual_report | presentation | other
    doc_type: str                  # annual | semiannual | nine_month | quarterly | other   (matches datacenter.schema.DOC_TYPES + nine_month)
    period_hint: str | None        # "FY2025", "1H2025", "9M2025", "4Q2025", or an explicit date "2025-12-31"
    fiscal_year: int | None
    language: str | None           # en | ar | None
    published: date | None
    confidence: str                # high | medium | low


def _year(s: str) -> int:
    y = int(s)
    return 2000 + y if y < 100 else y


def published_from_url(url: str) -> date | None:
    """WordPress style uploads embed the upload time: /app/uploads/2025/08/1755119574_355_792576_name.pdf."""
    m = re.search(r"/(1[5-9]\d{8})_\d+_\d+_", url) or re.search(r"/(1[5-9]\d{8})[_-]", url)
    if m:
        try:
            d = datetime.fromtimestamp(int(m.group(1)), tz=timezone.utc).date()
            if date(2015, 1, 1) <= d <= date(2035, 12, 31):
                return d
        except (ValueError, OSError, OverflowError):
            return None
    return None


def _period(low: str, ar: str):
    period, fy, doc_type = None, None, "other"
    if m := re.search(r"(?<![a-z0-9])fy[ ']?(\d{4}|\d{2})(?!\d)|(?<!\d)(20\d{2})[ ]?fy(?![a-z])", low):
        fy = _year(m.group(1) or m.group(2)); period, doc_type = f"FY{fy}", "annual"
    elif m := re.search(r"(?<!\d)([1-4])q[ ]?(\d{4}|\d{2})(?!\d)|(?<![a-z0-9])q([1-4])[ ]?(\d{4}|\d{2})(?!\d)", low):
        q, y = (m.group(1), m.group(2)) if m.group(1) else (m.group(3), m.group(4))
        fy = _year(y); period, doc_type = f"{q}Q{fy}", "quarterly"
    elif m := re.search(r"(?<!\d)(1h|2h)[ ]?(\d{4}|\d{2})(?!\d)|(?<![a-z0-9])h([12])[ ]?(\d{4}|\d{2})(?!\d)", low):
        h, y = (m.group(1)[0], m.group(2)) if m.group(1) else (m.group(3), m.group(4))
        fy = _year(y); period, doc_type = f"{h}H{fy}", "semiannual"
    elif m := re.search(r"(?<!\d)9m[ ]?(\d{4}|\d{2})(?!\d)", low):
        fy = _year(m.group(1)); period, doc_type = f"9M{fy}", "nine_month"
    elif m := re.search(r"(?<!\d)(\d{1,2})[ ./-](\d{1,2})[ ./-](20\d{2})(?!\d)|(20\d{2})[ ./-](\d{1,2})[ ./-](\d{1,2})(?!\d)", low):
        try:
            d = date(int(m.group(3)), int(m.group(2)), int(m.group(1))) if m.group(3) else date(int(m.group(4)), int(m.group(5)), int(m.group(6)))
            period, fy = d.isoformat(), d.year
        except ValueError:
            pass
    if period is None:                                              # a date written in words: "June 30, 2026" / "30 June 2026"
        m = re.search(rf"({_MONTH_RE})[ ]+(\d{{1,2}})[ ,]+(20\d{{2}})", low) or None
        m2 = re.search(rf"(\d{{1,2}})[ ]+({_MONTH_RE})[ ,]+(20\d{{2}})", low)
        try:
            if m:
                d = date(int(m.group(3)), _MONTHS[m.group(1)], int(m.group(2)))
            elif m2:
                d = date(int(m2.group(3)), _MONTHS[m2.group(2)], int(m2.group(1)))
            else:
                d = None
            if d:
                period, fy = d.isoformat(), d.year
        except ValueError:
            pass
    if doc_type == "other":
        if re.search(r"annual|year ended|twelve months|full year|السنه المنتهيه", low + " " + ar):
            doc_type = "annual"
        elif re.search(r"six months|half year|semi annual|ستة اشهر|النصف", low + " " + ar):
            doc_type = "semiannual"
        elif re.search(r"nine months|تسعه اشهر", low + " " + ar):
            doc_type = "nine_month"
        elif re.search(r"quarter|ربع", low + " " + ar):
            doc_type = "quarterly"
    if fy is None and (m := re.search(r"(?<!\d)(20[12]\d)(?!\d)", low)):
        fy = int(m.group(1))

    return period, fy, doc_type


def classify(url: str, anchor: str = "") -> Classification:
    path = urllib.parse.unquote(urllib.parse.urlparse(url).path)
    name = path.rsplit("/", 1)[-1]
    stem = re.sub(r"\.(pdf|xlsx|xlsm|xls)$", "", name, flags=re.I)
    stem = re.sub(r"^\d{10}_\d+_\d+_", "", stem)                     # drop the upload-time prefix
    text = normalize_text(f"{stem} {anchor}")
    low = re.sub(r"[_.\-/]+", " ", text.lower())
    low_name = re.sub(r"[_.\-/]+", " ", normalize_text(stem).lower())
    ar = norm_arabic(text)

    # ---- period: the file name is more reliable than the link text, so the anchor is only a fallback
    period, fy, doc_type = _period(low_name, norm_arabic(stem))
    if period is None and doc_type == "other":
        period, fy, doc_type = _period(re.sub(r"[_.\-/]+", " ", normalize_text(anchor).lower()), norm_arabic(anchor))

    # ---- kind
    if PRESENTATION_WORDS.search(low) or "عرض تقديمي" in ar:
        kind = "presentation"
    elif ANNUAL_REPORT.search(low) or "التقرير السنوي" in ar:
        kind = "annual_report"
    elif JUNK_WORDS.search(low):
        kind = "other"
    elif STATEMENT_WORDS.search(low) or STATEMENT_WORDS.search(ar):
        kind = "statements"
    elif EARNINGS_WORDS.search(low) or EARNINGS_WORDS.search(ar):
        kind = "earnings_release"
    else:
        kind = "other"

    # ---- language
    lang = None
    if has_ar := (re.search(r"arabic|arb(?![a-z])|(?<![a-z])ar(?![a-z])", low) or re.search(r"[\u0600-\u06ff]", text)):
        lang = "ar"
    if re.search(r"english|eng(?![a-z])|(?<![a-z])en(?![a-z])", low) and not (has_ar and re.search(r"[\u0600-\u06ff]", stem)):
        lang = "en" if not has_ar else lang
    pub = published_from_url(url)
    conf = "high" if (period and kind in ("statements", "earnings_release")) else ("medium" if kind in ("statements", "earnings_release") else "low")
    return Classification(kind, doc_type, period, fy, lang, pub, conf)
