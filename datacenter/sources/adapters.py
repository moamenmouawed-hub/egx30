"""Source adapters: turn a company page (or a list of direct links) into classified document candidates."""
from __future__ import annotations

import re
import urllib.parse
from dataclasses import dataclass, field

from .classify import Classification, classify
from .http import Blocked, FetchError, PoliteSession
from .links import extract_links, registered_domain

DOC_EXT = (".pdf", ".xlsx", ".xlsm")
FOLLOW = re.compile(r"invest|financ|result|report|disclos|earning|statement|filing|annual|quarter|مستثمر|نتائج|قوائم|إفصاح|افصاح|تقارير", re.I)


@dataclass
class Candidate:
    url: str
    anchor: str
    page_url: str
    cls: Classification
    adapter: str
    ext: str = ""

    @property
    def filename(self) -> str:
        return urllib.parse.unquote(urllib.parse.urlparse(self.url).path.rsplit("/", 1)[-1]) or "document"


@dataclass
class DiscoverResult:
    candidates: list = field(default_factory=list)
    pages_read: list = field(default_factory=list)
    problems: list = field(default_factory=list)       # (url, reason)


def doc_ext(url: str) -> str:
    path = urllib.parse.urlparse(url).path.lower()
    return next((e for e in DOC_EXT if path.endswith(e)), "")


class LinkPageAdapter:
    """Reads a company's investor / financial-results page(s), follows a few relevant links on the same site, and lists the
    PDF / Excel documents it finds. Works for any plain-HTML page. Pages built entirely in JavaScript need the scheduled
    job with a browser (not included) - they simply list no documents here."""
    name = "links"

    def __init__(self, seed_urls: list[str], max_pages: int = 12, max_depth: int = 1, follow=FOLLOW):
        self.seeds, self.max_pages, self.max_depth, self.follow = list(seed_urls), max_pages, max_depth, follow

    def discover(self, session: PoliteSession) -> DiscoverResult:
        out, seen_pages, seen_docs = DiscoverResult(), set(), set()
        queue = [(u, 0) for u in self.seeds]
        domains = {registered_domain(urllib.parse.urlparse(u).hostname or "") for u in self.seeds}
        while queue and len(seen_pages) < self.max_pages:
            url, depth = queue.pop(0)
            if url in seen_pages:
                continue
            seen_pages.add(url)
            try:
                r = session.get(url, max_bytes=5 << 20)
            except Blocked as e:
                out.problems.append((url, f"not read: {e}"))
                continue
            except FetchError as e:
                out.problems.append((url, f"fetch failed: {e}"))
                continue
            if r.status != 200:
                out.problems.append((url, f"HTTP {r.status}"))
                continue
            if doc_ext(r.final_url) or "pdf" in r.content_type:       # a seed that is itself a document
                self._add(out, seen_docs, r.final_url, "", url)
                continue
            out.pages_read.append(url)
            html = r.body.decode(r.headers.get("x-charset", "") or "utf-8", "replace")
            for href, text in extract_links(html, r.final_url):
                if doc_ext(href):
                    self._add(out, seen_docs, href, text, url)
                elif depth < self.max_depth and registered_domain(urllib.parse.urlparse(href).hostname or "") in domains \
                        and (self.follow.search(href) or self.follow.search(text)) and href not in seen_pages:
                    queue.append((href, depth + 1))
        return out

    def _add(self, out, seen, url, anchor, page):
        if url not in seen:
            seen.add(url)
            out.candidates.append(Candidate(url, anchor, page, classify(url, anchor), self.name, doc_ext(url)))


class DirectLinksAdapter:
    """Links you paste yourself (for example a file copied from the EGX disclosure page)."""
    name = "direct"

    def __init__(self, urls: list[str]):
        self.urls = list(urls)

    def discover(self, session: PoliteSession) -> DiscoverResult:
        out = DiscoverResult()
        for u in dict.fromkeys(self.urls):
            ext = doc_ext(u)
            out.candidates.append(Candidate(u, "", "(direct link)", classify(u, ""), self.name, ext or ".pdf"))
        return out
