"""Forward digest items to Tidbit (private posts in your own feed) through its `ingest` endpoint.

- Every item is sent as a note: its text becomes the post's slides as written, never sent to Gemini.
- An item that links to an outside page also sends that URL, so Tidbit can summarise the page as a second
  post. Pages Tidbit can't read (tool pages, paywalls) are skipped there, but the note still arrives.
- Note headings and one- to four-word lines ("physics") are skipped; they make empty posts.

Only items not sent before are forwarded. The first run after `xdigest tidbit-setup` starts from "now",
unless setup was given --backfill. The ingest secret lives in the Keychain, like the other secrets.
"""
from __future__ import annotations

import json
import logging
import os
import urllib.error
import urllib.request
from pathlib import Path
from urllib.parse import urlparse

from . import paths, secrets
from .models import Item
from .sorter import HEADING

log = logging.getLogger(__name__)

SECRET = "x-digest-tidbit-ingest"
URL = os.environ.get("XDIGEST_TIDBIT_URL", "https://lqjcxrexyzarqbpisiwd.supabase.co/functions/v1/ingest")
SOURCE_NAME = "X Digest"
SOURCE_URL = "https://khu3086.github.io/x-digest/"
BATCH = 50  # the endpoint's limit per request
MIN_WORDS = 5
MAX_TEXT = 20_000
LABELS = {"ai": "AI & CS", "science": "Science", "startups": "Startups", "content": "Content", "misc": "Misc"}
X_HOSTS = {"x.com", "twitter.com", "t.co", "mobile.twitter.com", "www.x.com", "www.twitter.com"}
SENT_STATUSES = {"created", "existing", "queued", "invalid"}  # "invalid" is final too: retrying won't fix it


def sent_file() -> Path:
    return paths.STATE_DIR / "tidbit_sent.json"


def _http(u: str) -> bool:
    return urlparse(u or "").scheme in ("http", "https")


def outside_link(item: Item) -> str | None:
    for link in item.links:
        host = urlparse(link.url or "").hostname or ""
        if _http(link.url) and host.lower() not in X_HOSTS:
            return link.url
    return None


def _title(item: Item) -> str:
    if item.summary.strip():
        return item.summary.strip()[:120]
    words = item.text.split()
    return " ".join(words[:12]) + ("…" if len(words) > 12 else "")


def to_payloads(item: Item) -> list[dict]:
    """The ingest items for one digest item (empty when it shouldn't become a post)."""
    if item.kind == HEADING:
        return []
    label = LABELS.get(item.section, "Misc")
    link = outside_link(item)
    out: list[dict] = []
    if link:
        out.append({"id": f"{item.id}:link", "url": link, "title": _title(item), "label": label})
    text = item.text.strip()
    if len(text.split()) < MIN_WORDS:
        text = item.summary.strip() if link else ""
    if text:
        if item.source == "bookmark" and item.author:
            text += f"\n\n— @{item.author} on X"
        if link:
            text += f"\n\nLink: {link}"
        note = {"id": item.id, "title": _title(item), "text": text[:MAX_TEXT], "label": label}
        if _http(item.url) and item.url != link:
            note["url"] = item.url
        if item.created_at:
            note["published_at"] = item.created_at
        out.append(note)
    return out


def load_sent() -> set[str] | None:
    try:
        return set(json.loads(sent_file().read_text())["sent"])
    except (OSError, ValueError, KeyError, TypeError):
        return None


def save_sent(ids: set[str]) -> None:
    f = sent_file()
    tmp = f.with_suffix(".tmp")
    tmp.write_text(json.dumps({"sent": sorted(ids)}, indent=0))
    tmp.replace(f)


def setup(secret: str, items: list[Item], backfill: bool = False) -> None:
    secrets.set(SECRET, secret)
    if load_sent() is None:
        save_sent(set() if backfill else {i.id for i in items})


def _post(secret: str, payload: dict) -> dict:
    req = urllib.request.Request(URL, data=json.dumps(payload).encode(), method="POST", headers={
        "Content-Type": "application/json", "x-ingest-secret": secret})
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.loads(r.read())


def forward(items: list[Item], post=_post) -> tuple[int, list[str]]:
    """Send items not sent before. Returns (ingest items accepted, errors). Never raises for network/HTTP errors."""
    secret = secrets.get(SECRET)
    if not secret:
        return 0, []  # not set up: forwarding is off
    sent = load_sent()
    if sent is None:  # secret present but no record: start from now rather than flood the feed
        save_sent({i.id for i in items})
        return 0, []
    todo = [i for i in items if i.id not in sent]
    skipped = {i.id for i in todo if not to_payloads(i)}
    sent |= skipped
    # An item's note and link go in the same request, so it is marked sent only when both were accepted.
    batches: list[list[tuple[Item, dict]]] = [[]]
    for i in todo:
        if i.id in skipped:
            continue
        group = [(i, p) for p in to_payloads(i)]
        if len(batches[-1]) + len(group) > BATCH:
            batches.append([])
        batches[-1] += group
    done, errors = 0, []
    for batch in filter(None, batches):
        body = {"source_name": SOURCE_NAME, "source_url": SOURCE_URL, "label": "Digest", "items": [p for _, p in batch]}
        try:
            res = post(secret, body)
        except urllib.error.HTTPError as e:
            errors.append(f"HTTP {e.code}: {e.read().decode(errors='replace')[:200]}")
            break  # auth/config problem: the next batches would fail the same way
        except (urllib.error.URLError, TimeoutError, ValueError) as e:
            errors.append(f"{type(e).__name__}: {e}")
            break
        ok: dict[str, bool] = {}
        for (i, p), r in zip(batch, res.get("results", [])):
            status = r.get("status")
            ok[i.id] = ok.get(i.id, True) and status in SENT_STATUSES
            if status == "invalid":
                log.warning("tidbit rejected %s: %s", p["id"], r.get("reason"))
            elif status in SENT_STATUSES:
                done += 1
        sent |= {k for k, v in ok.items() if v}
        save_sent(sent)
    save_sent(sent)
    return done, errors


def archive(items: list[Item], post=_post) -> tuple[int, list[str]]:
    """Send items already marked sent (the ones from before Tidbit was set up) to the X Digest source page
    only, not the feed. Notes only: a summarised link always lands in the feed. Safe to run again."""
    secret = secrets.get(SECRET)
    sent = load_sent()
    if not secret or sent is None:
        return 0, ["Tidbit isn't set up: run `xdigest tidbit-setup` first"]
    notes = [p for i in items if i.id in sent for p in to_payloads(i) if "text" in p]
    done, errors = 0, []
    for start in range(0, len(notes), BATCH):
        body = {"source_name": SOURCE_NAME, "source_url": SOURCE_URL, "label": "Digest", "feed": False,
                "items": notes[start:start + BATCH]}
        try:
            res = post(secret, body)
        except urllib.error.HTTPError as e:
            errors.append(f"HTTP {e.code}: {e.read().decode(errors='replace')[:200]}")
            break
        except (urllib.error.URLError, TimeoutError, ValueError) as e:
            errors.append(f"{type(e).__name__}: {e}")
            break
        done += sum(r.get("status") in ("created", "existing") for r in res.get("results", []))
    return done, errors
