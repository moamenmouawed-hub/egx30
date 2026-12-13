"""A polite HTTP client for public filing pages (standard library only).

* robots.txt is honoured (a site that cannot be checked is skipped, not hammered)
* per-host throttle (default one request every 3 s), retries with back-off, Retry-After respected
* size limit, content sniffing, no compression, redirect hops re-validated
* SSRF guard: URLs that resolve to private / loopback / link-local addresses are refused (tests opt out explicitly)
"""
from __future__ import annotations

import ipaddress
import socket
import time
import urllib.error
import urllib.parse
import urllib.request
import urllib.robotparser
from dataclasses import dataclass, field

DEFAULT_UA = "EGX30-Analyzer/1.0 (research tool; reads public filings; contact via repository owner)"


class FetchError(Exception):
    pass


class Blocked(FetchError):
    """Refused before any request was made (robots.txt, unsafe address, bad scheme)."""


@dataclass
class Response:
    url: str
    final_url: str
    status: int
    headers: dict
    body: bytes = b""

    @property
    def content_type(self) -> str:
        return (self.headers.get("content-type") or "").split(";")[0].strip().lower()


class _Redirects(urllib.request.HTTPRedirectHandler):
    def __init__(self, check, limit=5):
        self._check, self._limit, self._hops = check, limit, 0

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        self._hops += 1
        if self._hops > self._limit:
            raise FetchError("too many redirects")
        self._check(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


class PoliteSession:
    def __init__(self, user_agent: str = DEFAULT_UA, min_interval: float = 3.0, timeout: float = 30.0,
                 max_bytes: int = 60 * 1024 * 1024, retries: int = 3, respect_robots: bool = True,
                 allow_private: bool = False, sleep=time.sleep, clock=time.monotonic):
        self.user_agent, self.min_interval, self.timeout = user_agent, min_interval, timeout
        self.max_bytes, self.retries, self.respect_robots, self.allow_private = max_bytes, retries, respect_robots, allow_private
        self._sleep, self._clock = sleep, clock
        self._last: dict[str, float] = {}
        self._robots: dict[str, urllib.robotparser.RobotFileParser | None] = {}
        self.requests_made = 0

    # ------------------------------------------------------------- safety
    def _check_url(self, url: str):
        p = urllib.parse.urlparse(url)
        if p.scheme not in ("http", "https") or not p.hostname:
            raise Blocked(f"unsupported URL: {url}")
        if not self.allow_private:
            try:
                infos = socket.getaddrinfo(p.hostname, p.port or (443 if p.scheme == "https" else 80), type=socket.SOCK_STREAM)
            except socket.gaierror as e:
                raise FetchError(f"cannot resolve {p.hostname}: {e}") from None
            for info in infos:
                if not ipaddress.ip_address(info[4][0]).is_global:
                    raise Blocked(f"{p.hostname} resolves to a non-public address")

    def _throttle(self, host: str):
        wait = self._last.get(host, -1e9) + self.min_interval - self._clock()
        if wait > 0:
            self._sleep(wait)
        self._last[host] = self._clock()

    # ------------------------------------------------------------- robots
    def can_fetch(self, url: str) -> bool:
        if not self.respect_robots:
            return True
        p = urllib.parse.urlparse(url)
        origin = f"{p.scheme}://{p.netloc}"
        if origin not in self._robots:
            self._robots[origin] = self._load_robots(origin)
        rp = self._robots[origin]
        if rp is None:
            return False                       # robots.txt could not be read reliably: do not fetch
        return rp.can_fetch(self.user_agent, url)

    def _load_robots(self, origin: str):
        try:
            r = self._request(origin + "/robots.txt", 1 << 20, check_robots=False, retries=1)
        except FetchError as e:
            if isinstance(e, Blocked):
                raise
            return None
        rp = urllib.robotparser.RobotFileParser()
        if r.status in (401, 403) or 400 <= r.status < 500:
            rp.parse([])                       # no (usable) robots.txt: everything allowed
        elif r.status >= 500:
            return None
        else:
            rp.parse(r.body.decode("utf-8", "replace").splitlines())
        return rp

    # ------------------------------------------------------------- fetch
    def get(self, url: str, max_bytes: int | None = None) -> Response:
        return self._request(url, max_bytes or self.max_bytes, check_robots=True)

    def _request(self, url: str, max_bytes: int, check_robots: bool, retries: int | None = None) -> Response:
        self._check_url(url)
        if check_robots and not self.can_fetch(url):
            raise Blocked(f"robots.txt does not allow {url} (or could not be read)")
        host = urllib.parse.urlparse(url).netloc
        last_err: Exception | None = None
        for attempt in range((retries if retries is not None else self.retries)):
            self._throttle(host)
            req = urllib.request.Request(url, headers={"User-Agent": self.user_agent, "Accept-Encoding": "identity",
                                                       "Accept": "text/html,application/pdf,application/vnd.openxmlformats-officedocument.spreadsheetml.sheet,*/*;q=0.5"})
            opener = urllib.request.build_opener(_Redirects(self._check_url))
            try:
                self.requests_made += 1
                with opener.open(req, timeout=self.timeout) as resp:
                    body = self._read(resp, max_bytes)
                    return Response(url, resp.geturl(), resp.status, {k.lower(): v for k, v in resp.headers.items()}, body)
            except urllib.error.HTTPError as e:
                if e.code in (429, 500, 502, 503, 504) and attempt + 1 < (retries if retries is not None else self.retries):
                    ra = e.headers.get("Retry-After", "")
                    self._sleep(min(float(ra), 60.0) if ra.replace(".", "", 1).isdigit() else 2.0 * (attempt + 1))
                    last_err = e
                    continue
                return Response(url, url, e.code, {k.lower(): v for k, v in (e.headers or {}).items()}, b"")
            except (urllib.error.URLError, socket.timeout, TimeoutError, ConnectionError) as e:
                last_err = e
                self._sleep(2.0 * (attempt + 1))
        raise FetchError(f"{url}: {type(last_err).__name__}: {last_err}")

    @staticmethod
    def _read(resp, max_bytes: int) -> bytes:
        declared = resp.headers.get("Content-Length")
        if declared and declared.isdigit() and int(declared) > max_bytes:
            raise FetchError(f"file is {int(declared) / 1e6:.0f} MB, above the {max_bytes / 1e6:.0f} MB limit")
        chunks, size = [], 0
        while True:
            chunk = resp.read(1 << 16)
            if not chunk:
                return b"".join(chunks)
            size += len(chunk)
            if size > max_bytes:
                raise FetchError(f"download exceeded the {max_bytes / 1e6:.0f} MB limit")
            chunks.append(chunk)


def looks_like(kind: str, body: bytes) -> bool:
    """Content sniffing: a link that says .pdf must really be a PDF, an .xlsx a zip with workbook parts."""
    if kind == "pdf":
        return body[:1024].lstrip().startswith(b"%PDF")
    if kind == "xlsx":
        return body[:4] == b"PK\x03\x04" and (b"xl/" in body[:200000] or b"[Content_Types].xml" in body[:2000])
    return False
