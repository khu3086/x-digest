from __future__ import annotations

import re
from pathlib import Path
from urllib.parse import urlparse

import yaml

from .models import Item

DEFAULT_RULES = Path(__file__).with_name("rules.yaml")
CASHTAG = re.compile(r"(?<![\w$])\$([A-Za-z]{1,6})\b")
SPLIT_TITLE = re.compile(r"\s+[|\-–—:·]\s+")


def load_rules(path: Path | None = None) -> dict:
    return yaml.safe_load(Path(path or DEFAULT_RULES).read_text())


def _host_path(url: str) -> str:
    p = urlparse(url)
    host = (p.hostname or "").lower().removeprefix("www.")
    return host + p.path.lower()


def _domain_match(url: str, entry: str) -> bool:
    hp = _host_path(url)
    host, _, path = hp.partition("/")
    e_host, _, e_path = entry.lower().partition("/")
    if not (host == e_host or host.endswith("." + e_host)):
        return False
    return path.startswith(e_path) if e_path else True


def _kw_pattern(kw: str) -> re.Pattern:
    kw = kw.lower()
    left = r"(?<!\w)" if kw[0].isalnum() else ""
    right = r"(?!\w)" if kw[-1].isalnum() else ""
    return re.compile(left + re.escape(kw) + right)


def _haystack(item: Item) -> str:
    parts = [item.text] + [f"{l.title} {l.description}" for l in item.links]
    return " ".join(parts).lower()


def classify(item: Item, rules: dict) -> tuple[str, list[str]]:
    fixed = (rules.get("source_categories") or {}).get(item.source)
    if fixed:
        return fixed, list(item.tags)
    text_lower = item.text.lower()
    if item.source == "dm":  # manual #tags are the user's own notes-to-self, not other people's tweets
        for tag, cat in rules.get("hashtags", {}).items():
            if re.search(r"(?<![\w#])" + re.escape(tag.lower()) + r"(?![\w-])", text_lower):
                return cat, [tag]

    order = list(rules["categories"])
    scores = {c: 0 for c in order}
    tags: list[str] = []

    for cat, entries in (rules.get("domains") or {}).items():
        for entry in entries:
            if any(_domain_match(l.url, entry) for l in item.links):
                scores[cat] += 3
                tags.append(f"{cat}:{entry}")

    hay = _haystack(item)
    for cat, kws in (rules.get("keywords") or {}).items():
        for kw in kws:
            if _kw_pattern(kw).search(hay):
                scores[cat] += 1
                tags.append(f"{cat}:{kw}")

    cash_cat = rules.get("cashtag_category")
    if cash_cat:
        for sym in CASHTAG.findall(item.text):
            scores[cash_cat] += 2
            tags.append(f"{cash_cat}:${sym.upper()}")

    best = max(order, key=lambda c: (scores[c], -order.index(c)))
    if scores[best] == 0:
        return rules["fallback"], []
    return best, tags


def extract_companies(item: Item, rules: dict | None = None) -> list[str]:
    rules = rules or load_rules()
    out: list[str] = []
    for sym in CASHTAG.findall(item.text):
        out.append(sym.upper())
    known = [e for es in (rules.get("domains") or {}).values() for e in es] + rules.get("not_companies", [])
    for link in item.links:
        hp = _host_path(link.url)
        m = re.match(r"ycombinator\.com/companies/([\w-]+)", hp)
        if m:
            out.append(m.group(1).replace("-", " ").title())
            continue
        if any(_domain_match(link.url, k) for k in known):
            continue
        if link.title:
            out.append(SPLIT_TITLE.split(link.title.strip(), 1)[0].strip())
    seen: set[str] = set()
    return [c for c in out if c and not (c.lower() in seen or seen.add(c.lower()))]


def display_title(item: Item) -> str:
    for l in item.links:
        if l.title:
            return l.title
    text = re.sub(r"https?://\S+", "", item.text).strip()
    if text:
        m = re.match(r"(.+?[.!?])(\s|$)", text, re.S)
        first = (m.group(1) if m else text).strip()
        return first[:140]
    return item.links[0].url if item.links else item.url
