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

from ..models import Item, Link

log = logging.getLogger(__name__)

MESSAGES_URL = "https://x.com/messages"
PROFILE_LINK = 'a[data-testid="AppTabBar_Profile_Link"]'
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
    const textEl = root.querySelector('[data-testid="message-text"], [data-testid="tweetText"]') || root;
    out.push({
      id: root.getAttribute('data-message-id') || root.id || '',
      text: (textEl.innerText || '').trim(),
      time: t ? (t.getAttribute('datetime') || '') : '',
      links: [...root.querySelectorAll('a[href]')].map(a => a.href),
    });
  }
  return out;
}
"""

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
        mid = r.get("id") or "h" + hashlib.sha1(f"{r.get('time')}|{r.get('text')}".encode()).hexdigest()[:16]
        items.append(Item(id=f"dm:{mid}", source="dm", text=text, url=MESSAGES_URL, author=self_handle,
                          created_at=r.get("time") or "", links=[Link(url=u) for u in links]))
    return items


def self_handle(page) -> str:
    href = page.locator(PROFILE_LINK).first.get_attribute("href", timeout=15000) or ""
    return href.strip("/").split("/")[0]


def _unlock(page, pin: str | None) -> None:
    box = page.locator(PIN_INPUT).first
    try:
        box.wait_for(timeout=6000)
    except Exception:
        return  # no passcode prompt
    if not pin:
        raise RuntimeError("XChat asked for a PIN but none is stored (run `xdigest setup`)")
    box.click()
    page.keyboard.type(pin, delay=120)
    page.keyboard.press("Enter")
    page.wait_for_timeout(4000)


def _open_self_conversation(page, handle: str) -> None:
    convs = page.locator(CONVERSATION)
    convs.first.wait_for(timeout=20000)
    for i in range(convs.count()):
        c = convs.nth(i)
        txt = (c.inner_text() or "").lower()
        if f"@{handle.lower()}" in txt or "(you)" in txt or "note to self" in txt:
            c.click()
            page.wait_for_timeout(3000)
            return
    raise RuntimeError("Could not find your conversation with yourself in XChat")


def scrape(page, pin: str | None, known_ids: set[str], max_scrolls: int = 200, pace: float = 1.5) -> list[Item]:
    page.goto("https://x.com/home", wait_until="domcontentloaded")
    handle = self_handle(page)
    page.goto(MESSAGES_URL, wait_until="domcontentloaded")
    _unlock(page, pin)
    _open_self_conversation(page, handle)

    found: dict[str, Item] = {}
    idle = 0
    for _ in range(max_scrolls):
        batch = parse_messages(page.evaluate(EXTRACT_JS), handle)
        added = 0
        hit_known = False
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
        scroller = page.locator(SCROLLER).first
        try:
            scroller.hover(timeout=3000)
        except Exception:
            pass
        page.mouse.wheel(0, -2500)  # older messages are above
        page.wait_for_timeout(int((pace + random.uniform(-0.5, 0.5)) * 1000))
    log.info("dms: %d new", len(found))
    return list(found.values())
