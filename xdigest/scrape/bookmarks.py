from __future__ import annotations

import html
import logging
import random
import re
from datetime import datetime

from ..models import Item, Link
from .browser import ScrapeError
from .scroll import ScrollTracker

log = logging.getLogger(__name__)
BOOKMARKS_URL = "https://x.com/i/bookmarks"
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
    """Returns (new items, reached_end). Raises ScrapeError if X sent no bookmarks data at all."""
    responses: list[dict] = []

    def on_response(resp):
        if "/Bookmarks" in resp.url and resp.request.resource_type in ("xhr", "fetch"):
            try:
                responses.append(resp.json())
            except Exception as e:
                log.warning("could not read bookmarks response: %s", e)

    page.on("response", on_response)
    try:
        page.goto(BOOKMARKS_URL, wait_until="domcontentloaded")
        page.wait_for_timeout(4000)
        tracker = ScrollTracker(known_ids, backfill)
        consumed = 0
        for _ in range(max_scrolls):
            fresh, consumed = responses[consumed:], len(responses)
            batch = [it for r in fresh for it in parse_timeline(r)]
            verdict = tracker.feed(batch, end=any(is_end_page(r) for r in fresh))
            if verdict != "continue":
                break
            page.mouse.wheel(0, 2500)
            page.wait_for_timeout(int(max(pace + random.uniform(-0.5, 0.5), 0) * 1000))
        else:
            log.warning("bookmarks: hit scroll cap (%d); will continue backfill next run", max_scrolls)
    finally:
        page.remove_listener("response", on_response)
    if not responses:
        raise ScrapeError("No Bookmarks data captured from x.com (page layout or API changed?)")
    log.info("bookmarks: %d new, reached_end=%s", len(tracker.found), tracker.reached_end)
    return tracker.found, tracker.reached_end
