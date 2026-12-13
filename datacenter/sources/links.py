"""Collect <a href> links (with their text) from an HTML page - standard library only."""
from __future__ import annotations

import urllib.parse
from html.parser import HTMLParser


class _Collector(HTMLParser):
    def __init__(self, base: str):
        super().__init__(convert_charrefs=True)
        self.base, self.links, self._href, self._text, self._title = base, [], None, [], ""

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "a" and a.get("href"):
            self._href, self._text, self._title = a["href"], [], a.get("title") or ""
        elif tag in ("iframe", "embed") and a.get("src"):
            self.links.append((self._abs(a["src"]), a.get("title") or ""))

    def handle_data(self, data):
        if self._href is not None:
            self._text.append(data)

    def handle_endtag(self, tag):
        if tag == "a" and self._href is not None:
            text = " ".join(" ".join(self._text).split()) or self._title
            self.links.append((self._abs(self._href), text))
            self._href = None

    def _abs(self, href: str) -> str:
        return urllib.parse.urldefrag(urllib.parse.urljoin(self.base, href.strip()))[0]


def extract_links(html: str, base_url: str) -> list[tuple[str, str]]:
    """[(absolute_url, anchor_text)] in page order, duplicates removed (first anchor wins)."""
    c = _Collector(base_url)
    c.feed(html)
    seen, out = set(), []
    for url, text in c.links:
        if url.startswith(("http://", "https://")) and url not in seen:
            seen.add(url)
            out.append((url, text))
    return out


def registered_domain(host: str) -> str:
    parts = host.lower().split(".")
    if len(parts) >= 3 and ".".join(parts[-2:]) in ("com.eg", "gov.eg", "org.eg", "edu.eg", "net.eg", "co.uk"):
        return ".".join(parts[-3:])
    return ".".join(parts[-2:])
