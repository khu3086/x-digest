from __future__ import annotations

import html
import logging
import random
import re
from datetime import datetime, timezone
from urllib.parse import urlparse

from ..models import Item, Link
from .browser import ScrapeError
from .scroll import ScrollTracker

log = logging.getLogger(__name__)
BOOKMARKS_URL = "https://x.com/i/history"  # X moved bookmarks under History → Bookmarks (Dec 2026)
STATUS = re.compile(r"^/(\w+)/status/(\d+)")
X_HOSTS = {"x.com", "twitter.com", "mobile.twitter.com"}

# Runs in the page: one entry per visible post. The first /status/ link in a post is its own
# (a quoted post's link comes later); the first [lang] block is its text. Quoted posts render as
# nested <article>s and are skipped.
EXTRACT_JS = r"""
() => [...document.querySelectorAll('article')].filter(a => !a.parentElement.closest('article')).map(a => {
  const s = [...a.querySelectorAll('a[href*="/status/"]')].map(l => l.getAttribute('href'))
              .find(h => /^\/\w+\/status\/\d+$/.test(h)) || '';
  const t = a.querySelector('[lang]');
  return {status: s, text: t ? t.innerText : '', links: [...a.querySelectorAll('a[href]')].map(l => l.href)};
})
"""
AT_BOTTOM_JS = "() => window.scrollY + window.innerHeight >= document.documentElement.scrollHeight - 80"


def snowflake_time(tweet_id: str) -> str:
    try:
        ms = (int(tweet_id) >> 22) + 1288834974657
        return datetime.fromtimestamp(ms / 1000, tz=timezone.utc).isoformat()
    except ValueError:
        return ""


def parse_articles(raw: list[dict]) -> list[Item]:
    items: dict[str, Item] = {}
    for r in raw:
        m = STATUS.match(r.get("status") or "")
        if not m:
            continue  # ads / promos without their own status link
        author, tid = m.groups()
        if f"bm:{tid}" in items:
            continue
        links = []
        for u in r.get("links") or []:
            host = (urlparse(u).hostname or "").removeprefix("www.")
            if u.startswith("http") and host not in X_HOSTS and u not in links:
                links.append(u)
        items[f"bm:{tid}"] = Item(
            id=f"bm:{tid}", source="bookmark", text=html.unescape(TCO.sub("", r.get("text") or "")).strip(),
            url=f"https://x.com/{author}/status/{tid}", author=author, created_at=snowflake_time(tid),
            links=[Link(url=u) for u in links],
        )
    return list(items.values())
TCO = re.compile(r"\s*https://t\.co/\w+")


def _tweet_from_result(result: dict) -> dict | None:
    if result.get("__typename") == "TweetWithVisibilityResults":
        result = result.get("tweet") or {}
    return result if result.get("rest_id") and result.get("legacy") else None


def _author(t: dict) -> str:
    u = ((t.get("core") or {}).get("user_results") or {}).get("result") or {}
    return (u.get("core") or {}).get("screen_name") or (u.get("legacy") or {}).get("screen_name") or "unknown"


def _iso(created: str) -> str:
    try:
        return datetime.strptime(created, "%a %b %d %H:%M:%S %z %Y").isoformat()
    except (ValueError, TypeError):
        return ""


def _to_item(t: dict) -> Item:
    legacy = t["legacy"]
    note = (((t.get("note_tweet") or {}).get("note_tweet_results") or {}).get("result") or {}).get("text")
    text = html.unescape(TCO.sub("", note or legacy.get("full_text", ""))).strip()
    urls = [u.get("expanded_url") for u in (legacy.get("entities") or {}).get("urls", []) if u.get("expanded_url")]
    author = _author(t)
    return Item(
        id=f"bm:{t['rest_id']}", source="bookmark", text=text,
        url=f"https://x.com/{author}/status/{t['rest_id']}", author=author,
        created_at=_iso(legacy.get("created_at", "")), links=[Link(url=u) for u in urls],
    )


def parse_timeline(payload: dict) -> list[Item]:
    """Collect top-level bookmarked tweets from a Bookmarks GraphQL response (not quoted/retweeted ones)."""
    items: list[Item] = []

    def walk(node):
        if isinstance(node, dict):
            if "tweet_results" in node:
                t = _tweet_from_result((node["tweet_results"] or {}).get("result") or {})
                if t:
                    items.append(_to_item(t))
                return  # don't descend into quoted tweets
            for v in node.values():
                walk(v)
        elif isinstance(node, list):
            for v in node:
                walk(v)

    walk(payload)
    return items


def is_end_page(payload: dict) -> bool:
    """X's last bookmarks page contains only cursor entries and no tweets."""
    entries: list = []

    def walk(node):
        if isinstance(node, dict):
            if isinstance(node.get("entries"), list):
                entries.extend(node["entries"])
            for v in node.values():
                walk(v)
        elif isinstance(node, list):
            for v in node:
                walk(v)

    walk(payload)
    return bool(entries) and all(str(e.get("entryId", "")).startswith("cursor-") for e in entries)


def scrape(page, known_ids: set[str], backfill: bool = False, max_scrolls: int = 400,
           pace: float = 1.5) -> tuple[list[Item], bool]:
    """Read bookmarked posts from the page. Returns (new items, reached_end).

    Raises ScrapeError if the page shows no posts at all (layout changed or not on the bookmarks tab)."""
    page.goto(BOOKMARKS_URL, wait_until="domcontentloaded")
    page.wait_for_timeout(5000)
    try:
        page.get_by_role("tab", name=re.compile("Bookmarks", re.I)).first.click(timeout=3000)
        page.wait_for_timeout(2000)
    except Exception:
        pass  # already on the Bookmarks tab
    tracker = ScrollTracker(known_ids, backfill)
    seen_any = False
    for _ in range(max_scrolls):
        batch = parse_articles(page.evaluate(EXTRACT_JS))
        seen_any = seen_any or bool(batch)
        at_bottom = bool(page.evaluate(AT_BOTTOM_JS))
        verdict = tracker.feed(batch, end=at_bottom and tracker.idle >= 2)
        if verdict != "continue":
            break
        page.evaluate("window.scrollBy(0, 2500)")  # mouse-wheel only scrolls when hovering the feed
        page.wait_for_timeout(int(max(pace + random.uniform(-0.5, 0.5), 0) * 1000))
    else:
        log.warning("bookmarks: hit scroll cap (%d); will continue backfill next run", max_scrolls)
    if not seen_any:
        raise ScrapeError("No bookmarked posts found on x.com/i/history (page layout changed?)")
    log.info("bookmarks: %d new, reached_end=%s", len(tracker.found), tracker.reached_end)
    return tracker.found, tracker.reached_end
