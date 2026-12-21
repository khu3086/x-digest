"""Read the user's XChat conversation with themselves.

X's chat UI changes often; all selectors live in the constants below so they can be
fixed against the live page without touching the logic.
"""
from __future__ import annotations

import hashlib
import logging
import random
import re
from urllib.parse import urlparse

from .. import paths
from ..models import Item, Link
from .browser import ScrapeError
from .scroll import ScrollTracker

log = logging.getLogger(__name__)

MESSAGES_URL = "https://x.com/i/chat"
from .browser import PROFILE_LINK  # noqa: E402
PIN_INPUT = 'input[autocomplete="one-time-code"], input[inputmode="numeric"], input[type="password"]'
CONVERSATION = '[data-testid="conversation"], a[href^="/messages/"], a[href^="/i/chat/"]'
SCROLLER = '[data-testid="DmScrollerContainer"], [data-testid="dm-message-list"], main [role="log"], main section'

# Runs in the page; returns [{id, text, time, links}] for visible message bubbles.
EXTRACT_JS = r"""
() => {
  const nodes = document.querySelectorAll(
    '[data-testid="messageEntry"], [data-testid="message-text"], [data-testid^="message-"], [data-testid="tweetText"]');
  const out = []; const seen = new Set();
  for (const n of nodes) {
    const root = n.closest('[data-testid="messageEntry"]') || n.closest('[data-testid^="message-"]') || n;
    if (seen.has(root)) continue; seen.add(root);
    const t = root.querySelector('time');
    const textEl = root.querySelector('[data-testid="message-text"], [data-testid="tweetText"]');
    out.push({
      id: root.getAttribute('data-message-id') || '',
      text: textEl ? (textEl.innerText || '').trim() : '',
      time: t ? (t.getAttribute('datetime') || '') : '',
      links: [...root.querySelectorAll('a[href]')].map(a => a.href),
    });
  }
  return out;
}
"""

PIN_MARKER = "pin_rejected"


class PinRejected(Exception):
    pass


def _marker():
    return paths.STATE_DIR / PIN_MARKER


def clear_pin_marker() -> None:
    _marker().unlink(missing_ok=True)


TCO = re.compile(r"\s*https?://t\.co/\w+")
SKIP_HOSTS = ("x.com", "twitter.com", "t.co")


def _keep_link(url: str) -> bool:
    host = (urlparse(url).hostname or "").removeprefix("www.")
    return url.startswith("http") and host not in SKIP_HOSTS


def _keep_link_dm(url: str) -> bool:
    # A DM link to a post is worth keeping; profile/nav links are not.
    return _keep_link(url) or bool(re.search(r"(x|twitter)\.com/\w+/status/\d+", url))


def parse_messages(raw: list[dict], self_handle: str) -> list[Item]:
    items: list[Item] = []
    for r in raw:
        text = TCO.sub("", r.get("text") or "").strip()
        links = []
        for u in r.get("links") or []:
            if _keep_link_dm(u) and u not in links:
                links.append(u)
        if not text and not links:
            continue
        if not r.get("id") and not r.get("time"):
            continue  # no stable identity: hashing volatile UI text would re-add it every run
        mid = r.get("id") or "h" + hashlib.sha1(f"{r.get('time')}|{text}|{'|'.join(links)}".encode()).hexdigest()[:16]
        items.append(Item(id=f"dm:{mid}", source="dm", text=text, url=MESSAGES_URL, author=self_handle,
                          created_at=r.get("time") or "", links=[Link(url=u) for u in links]))
    return items


def self_handle(page) -> str:
    href = page.locator(PROFILE_LINK).first.get_attribute("href", timeout=15000) or ""
    return href.strip("/").split("/")[0]


def _on_pin_screen(page) -> bool:
    if "/pin" in (page.url or ""):
        return True
    try:
        return page.locator(PIN_INPUT).first.is_visible()
    except Exception:
        return False


def _unlock(page, pin: str | None) -> None:
    for _ in range(8):  # the passcode screen appears a moment after load
        if _on_pin_screen(page):
            break
        page.wait_for_timeout(1000)
    else:
        return  # no passcode prompt
    if _marker().exists():
        raise PinRejected("XChat PIN was rejected earlier; not retrying (run `xdigest setup`)")
    if not pin:
        raise PinRejected("XChat asked for a PIN but none is stored (run `xdigest setup`)")
    page.keyboard.type(pin, delay=150)  # the first digit box is focused on load
    page.wait_for_timeout(6000)
    if _on_pin_screen(page):
        paths.STATE_DIR.mkdir(parents=True, exist_ok=True)
        _marker().write_text("XChat rejected the stored PIN. Run `xdigest setup` to store the right one.\n")
        raise PinRejected("XChat rejected the stored PIN (run `xdigest setup`)")


def pick_self_conversation(rows: list[str], handle: str) -> int | None:
    """Index of the row whose name/handle lines (not the message preview) are exactly the user."""
    tok = re.compile(rf"(?<![\w@])@{re.escape(handle)}(?![\w])", re.I)
    for i, row in enumerate(rows):
        head = "\n".join(row.strip().splitlines()[:2])
        if tok.search(head) or re.search(r"\(you\)|note to self", head, re.I):
            return i
    return None


def _open_self_conversation(page, handle: str) -> None:
    convs = page.locator(CONVERSATION)
    convs.first.wait_for(timeout=20000)
    rows = [convs.nth(i).inner_text() or "" for i in range(convs.count())]
    idx = pick_self_conversation(rows, handle)
    if idx is None:
        raise ScrapeError("Could not find your conversation with yourself in XChat")
    convs.nth(idx).click()
    page.wait_for_timeout(3000)


def scrape(page, pin: str | None, known_ids: set[str], max_scrolls: int = 200, pace: float = 1.5) -> list[Item]:
    page.goto("https://x.com/home", wait_until="domcontentloaded")
    handle = self_handle(page)
    page.goto(MESSAGES_URL, wait_until="domcontentloaded")
    _unlock(page, pin)
    _open_self_conversation(page, handle)

    tracker = ScrollTracker(known_ids, backfill=False)
    for n in range(max_scrolls):
        raw = page.evaluate(EXTRACT_JS)
        if n == 0 and not raw:
            raise ScrapeError("XChat conversation opened but no messages were readable (layout changed or still locked?)")
        if tracker.feed(parse_messages(raw, handle)) != "continue":
            break
        try:
            page.locator(SCROLLER).first.hover(timeout=3000)
        except Exception:
            pass
        page.mouse.wheel(0, -2500)  # older messages are above
        page.wait_for_timeout(int(max(pace + random.uniform(-0.5, 0.5), 0) * 1000))
    log.info("dms: %d new", len(tracker.found))
    return tracker.found
