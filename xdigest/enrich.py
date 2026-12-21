from __future__ import annotations

import html as htmllib
import logging
import re
import urllib.request
from typing import Callable, Optional
from urllib.parse import urlparse

from .models import Item

log = logging.getLogger(__name__)
UA = "Mozilla/5.0 (Macintosh) x-digest"
MAX_BYTES = 512 * 1024

X_HOSTS = {"x.com", "twitter.com", "mobile.twitter.com", "t.co"}

Fetch = Callable[[str], "tuple[str, Optional[str]]"]


def _clean(s: str, limit: int = 300) -> str:
    return re.sub(r"\s+", " ", htmllib.unescape(s)).strip()[:limit]


def _meta(html: str, key: str, attr: str) -> str:
    for tag in re.findall(r"<meta\b[^>]*>", html, re.I):
        if re.search(rf'{attr}\s*=\s*["\']{re.escape(key)}["\']', tag, re.I):
            m = re.search(r'content\s*=\s*"([^"]*)"', tag, re.I) or re.search(r"content\s*=\s*'([^']*)'", tag, re.I)
            if m:
                return _clean(m.group(1))
    return ""


def parse_meta(html: str) -> tuple[str, str]:
    title = _meta(html, "og:title", "property") or _meta(html, "twitter:title", "name")
    if not title:
        m = re.search(r"<title[^>]*>(.*?)</title>", html, re.I | re.S)
        title = _clean(m.group(1)) if m else ""
    desc = _meta(html, "og:description", "property") or _meta(html, "description", "name")
    return title, desc


def default_fetch(url: str, timeout: int = 8) -> tuple[str, Optional[str]]:
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "text/html"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        final = r.geturl()
        if "html" not in (r.headers.get("Content-Type") or ""):
            return final, None
        return final, r.read(MAX_BYTES).decode(r.headers.get_content_charset() or "utf-8", "replace")


def enrich_links(items: list[Item], fetch: Fetch | None = None, timeout: int = 8) -> None:
    fetch = fetch or (lambda u: default_fetch(u, timeout))
    for item in items:
        for link in item.links:
            if link.title:
                continue
            try:
                final, html = fetch(link.url)
            except Exception as e:  # network errors must never kill the run
                log.info("enrich failed for %s: %s", link.url, e)
                continue
            link.url = final or link.url
            host = (urlparse(link.url).hostname or "").lower().removeprefix("www.")
            if html and host not in X_HOSTS:  # X pages are a JS shell titled just "X"
                link.title, link.description = parse_meta(html)
