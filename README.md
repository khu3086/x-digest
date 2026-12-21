# x-digest

Every morning, collects your X bookmarks and the XChat messages you send yourself, sorts them
into Research / Projects / Companies / Tools / To Read / Interesting (Misc), and publishes a
password-protected site from `docs/` via GitHub Pages. Runs on your Mac; nothing plaintext is pushed.

## Commands

```bash
.venv/bin/xdigest setup              # log into X (browser window), store XChat PIN + site password in Keychain
.venv/bin/xdigest run                # scrape → sort → build docs/ → push (what the daily job runs)
XDIGEST_HEADED=1 .venv/bin/xdigest run   # same, with the browser visible
.venv/bin/xdigest build [--push]     # re-apply rules/overrides to everything and rebuild, no scraping
.venv/bin/xdigest install-schedule   # daily at 08:00 via launchd (runs on next wake if asleep)
.venv/bin/xdigest uninstall-schedule
```

## Steering the sorting

- Start a note-to-self DM with `#research`, `#project`, `#co`, `#tool`, `#read` or `#misc` to force its category.
- Edit `xdigest/rules.yaml` (domains, keywords) and run `xdigest build --push`; all items are re-sorted.
- Pin a single item: add `"<item id>": "<category>"` to
  `~/Library/Application Support/x-digest/overrides.json` (ids look like `bm:123…` / `dm:…`).

## When something breaks

You get a macOS notification. Logs: `~/Library/Application Support/x-digest/logs/`.
- "log in again" → run `xdigest setup`.
- "PIN rejected" → `xdigest setup` and enter the current XChat PIN (it won't retry a wrong PIN on its own).
- "No Bookmarks data captured" / "no messages were readable" → X changed its page; selectors live at the top of
  `xdigest/scrape/dms.py` and in `xdigest/scrape/bookmarks.py`.
