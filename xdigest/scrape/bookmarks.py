from __future__ import annotations

import logging
import random
import re
from datetime import datetime

from ..models import Item, Link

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
    text = TCO.sub("", note or legacy.get("full_text", "")).strip()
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


def scrape(page, known_ids: set[str], max_scrolls: int = 400, pace: float = 1.5) -> list[Item]:
    batches: list[list[Item]] = []

    def on_response(resp):
        if "/Bookmarks" in resp.url and resp.request.resource_type in ("xhr", "fetch"):
            try:
                batches.append(parse_timeline(resp.json()))
            except Exception as e:
                log.warning("could not parse bookmarks response: %s", e)

    page.on("response", on_response)
    page.goto(BOOKMARKS_URL, wait_until="domcontentloaded")
    page.wait_for_timeout(4000)

    found: dict[str, Item] = {}
    consumed = 0
    idle = 0
    for _ in range(max_scrolls):
        new_batches = batches[consumed:]
        consumed = len(batches)
        hit_known = False
        added = 0
        for batch in new_batches:
            for it in batch:
                if it.id in known_ids:
                    hit_known = True
                elif it.id not in found:
                    found[it.id] = it
                    added += 1
        if hit_known:
            break
        idle = idle + 1 if added == 0 else 0
        if idle >= 3:
            break
        page.mouse.wheel(0, 2500)
        page.wait_for_timeout(int((pace + random.uniform(-0.5, 0.5)) * 1000))
    page.remove_listener("response", on_response)
    log.info("bookmarks: %d new", len(found))
    return list(found.values())
