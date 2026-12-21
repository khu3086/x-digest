"""Apple Notes as a source: every note whose title matches becomes one item per line.

Notes are "live": the digest mirrors the note's current lines (a deleted line disappears),
unlike X items which are kept forever.
"""
from __future__ import annotations

import hashlib
import json
import re
import subprocess

from ..models import Item, Link

URL = re.compile(r"https?://\S+")
JUNK = "\uFFFC"  # attachment placeholder (images, drawings)
MIN_LEN = 3

# JXA: list notes whose title contains `pattern` (case-insensitive) as JSON.
READ_JS = r"""
function run(argv) {
  const pattern = argv[0].toLowerCase();
  const out = [];
  for (const n of Application("Notes").notes()) {
    const title = n.name();
    if (!title.toLowerCase().includes(pattern)) continue;
    out.push({id: n.id(), title: title, modified: n.modificationDate().toISOString(), text: n.plaintext()});
  }
  return JSON.stringify(out);
}
"""


def title_matches(title: str, pattern: str) -> bool:
    return pattern.lower() in title.lower()


def read_notes(pattern: str, timeout: int = 120) -> list[dict]:
    r = subprocess.run(["osascript", "-l", "JavaScript", "-e", READ_JS, pattern],
                       capture_output=True, text=True, timeout=timeout)
    if r.returncode != 0:
        raise RuntimeError(f"Could not read Apple Notes (allow access in System Settings → Privacy → Automation): "
                           f"{r.stderr.strip()[:200]}")
    return json.loads(r.stdout or "[]")


def parse_note(note: dict) -> list[Item]:
    title = note.get("title", "").strip()
    items: list[Item] = []
    seen: set[str] = set()
    for raw in (note.get("text") or "").splitlines():
        line = raw.replace(JUNK, "").strip()
        if len(line) < MIN_LEN or title.lower().startswith(line.lower()):
            continue
        links = URL.findall(line)
        text = URL.sub("", line).strip(" -–—:") or line
        key = hashlib.sha1(f"{note.get('id')}|{line.lower()}".encode()).hexdigest()[:16]
        if key in seen:
            continue
        seen.add(key)
        items.append(Item(id=f"note:{key}", source="note", text=text, url=links[0] if links else "",
                          author="Apple Notes", created_at=note.get("modified", ""),
                          links=[Link(url=u) for u in links], tags=[f"note:{title}"]))
    return items


def scrape(pattern: str) -> list[Item]:
    return [it for n in read_notes(pattern) if title_matches(n.get("title", ""), pattern) for it in parse_note(n)]
