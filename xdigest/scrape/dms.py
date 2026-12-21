"""Read the user's XChat conversation with themselves.

XChat (Dec 2026) renders inside shadow DOM, so page scripts walk shadow roots. The self-chat lives at
/i/chat/<user id>-<user id>; the user id comes from the `twid` login cookie. Selectors are constants
here so they can be fixed against the live page without touching the logic.
"""
from __future__ import annotations

import hashlib
import logging
import random
import re
from urllib.parse import unquote, urlparse

from .. import paths
from ..models import Item, Link
from .browser import PROFILE_LINK, ScrapeError
from .scroll import ScrollTracker

log = logging.getLogger(__name__)

CHAT_URL = "https://x.com/i/chat"
PIN_INPUT = 'input[autocomplete="one-time-code"], input[inputmode="numeric"], input[type="password"]'
MESSAGE_LIST = '[data-testid="dm-message-list"]'

# Runs in the page; returns [{id, note, card, links}] for loaded messages (walking shadow roots).
# note = text the user typed; card = text of a shared post (author, date, post text).
EXTRACT_JS = r"""
() => {
  const all = [];
  const walk = (r) => { for (const e of r.querySelectorAll('*')) { all.push(e); if (e.shadowRoot) walk(e.shadowRoot); } };
  walk(document);
  return all.filter(e => e.hasAttribute('data-dm-message-row')).map(m => {
    const noteEl = m.querySelector('[data-testid^="message-text"]:not([data-testid="message-text-toggle"])');
    const status = m.querySelector('[data-testid="message-status-slot"]');
    const note = noteEl ? noteEl.innerText.trim() : '';
    let card = m.innerText;
    if (status) card = card.replace(status.innerText, '');
    if (note) card = card.replace(note, '');
    return {id: m.getAttribute('data-dm-message-row'), note, card: card.trim(),
            links: [...m.querySelectorAll('a[href]')].map(a => a.href)};
  });
}
"""
SCROLL_UP_JS = r"""
() => {
  const all = [];
  const walk = (r) => { for (const e of r.querySelectorAll('*')) { all.push(e); if (e.shadowRoot) walk(e.shadowRoot); } };
  walk(document);
  const s = all.find(e => e.getAttribute('data-testid') === 'dm-message-scroller');
  if (!s) return false;
  // Jumping to the top (plus a wheel event) is what makes XChat load older messages; scrollBy doesn't.
  s.scrollTop = 0;
  s.dispatchEvent(new WheelEvent('wheel', {deltaY: -2000, bubbles: true}));
  return true;
}
"""

PIN_MARKER = "pin_rejected"
TCO = re.compile(r"\s*https?://t\.co/\w+")
STATUS_URL = re.compile(r"^https?://(?:www\.)?(?:x|twitter)\.com/\w+/status/\d+")
X_HOSTS = ("x.com", "twitter.com", "mobile.twitter.com")


class PinRejected(Exception):
    pass


def _marker():
    return paths.STATE_DIR / PIN_MARKER


def clear_pin_marker() -> None:
    _marker().unlink(missing_ok=True)


def my_user_id(cookies: list[dict]) -> str:
    for c in cookies:
        if c.get("name") == "twid":
            m = re.search(r"u=(\d+)", unquote(c.get("value", "")))
            if m:
                return m.group(1)
    raise ScrapeError("Could not find your X user id (twid cookie missing)")


def self_chat_url(user_id: str) -> str:
    return f"{CHAT_URL}/{user_id}-{user_id}"


def _keep_link(url: str) -> bool:
    """External links and links to posts; not profiles or other X navigation."""
    if not url.startswith("http"):
        return False
    host = (urlparse(url).hostname or "").removeprefix("www.")
    return host not in X_HOSTS or bool(STATUS_URL.match(url))


def _card_text(card: str) -> str:
    """A shared post card reads 'Author name\\nDate\\nPost text…': keep the post text."""
    lines = card.strip().splitlines()
    return "\n".join(lines[2:]).strip() if len(lines) > 2 else ""


def parse_messages(raw: list[dict], self_handle: str) -> list[Item]:
    items: list[Item] = []
    for r in raw:
        links: list[str] = []
        for u in r.get("links") or []:
            u = u.split("?")[0]
            if _keep_link(u) and u not in links:
                links.append(u)
        status = next((u for u in links if STATUS_URL.match(u)), "")
        note = r.get("note")
        if note is None:  # simple shape: {text}
            note = r.get("text") or ""
        parts = [TCO.sub("", note).strip()]
        if status and r.get("card"):
            parts.append(TCO.sub("", _card_text(r["card"])).strip())
        text = "\n\n".join(p for p in parts if p)
        if not text and not links:
            continue
        if not r.get("id") and not r.get("time"):
            continue  # no stable identity: hashing volatile UI text would re-add it every run
        mid = r.get("id") or "h" + hashlib.sha1(f"{r.get('time')}|{text}|{'|'.join(links)}".encode()).hexdigest()[:16]
        items.append(Item(id=f"dm:{mid}", source="dm", text=text, url=status or CHAT_URL, author=self_handle,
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


def scrape(page, pin: str | None, known_ids: set[str], max_scrolls: int = 200, pace: float = 3.0) -> list[Item]:
    handle = self_handle(page)
    url = self_chat_url(my_user_id(page.context.cookies("https://x.com")))
    page.goto(url, wait_until="domcontentloaded")
    _unlock(page, pin)
    if not page.url.startswith(url):  # unlocking can bounce back to the inbox
        page.goto(url, wait_until="domcontentloaded")
    try:
        page.locator(MESSAGE_LIST).first.wait_for(timeout=20000)
    except Exception:
        raise ScrapeError("Your notes-to-self chat didn't load (XChat layout changed?)")
    page.wait_for_timeout(3000)

    tracker = ScrollTracker(known_ids, backfill=False)
    for n in range(max_scrolls):
        raw = page.evaluate(EXTRACT_JS)
        if n == 0 and not raw:
            raise ScrapeError("XChat opened but no messages were readable (layout changed or still locked?)")
        if tracker.feed(parse_messages(raw, handle)) != "continue":
            break
        page.evaluate(SCROLL_UP_JS)  # older messages are above
        page.wait_for_timeout(int(max(pace + random.uniform(-0.5, 0.5), 0) * 1000))
    log.info("dms: %d new", len(tracker.found))
    return tracker.found
