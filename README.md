# x-digest

Every morning, collects your X bookmarks, the XChat messages you send yourself and your Apple Notes
"Content Ideas" note. Claude sorts each item into five sections (AI, CS & Engineering · Science, Intelligence
& Robotics · Startups, Business & Opportunities · Content, Writing & Personal Brand · Misc & Curiosities),
labels it Read later / Try / Reach out / Idea and writes a one-line summary. The result is published as a
password-protected site from `docs/` via GitHub Pages. Runs on your Mac; nothing plaintext is pushed.

## Commands

```bash
.venv/bin/xdigest setup              # store XChat PIN + site password in Keychain
.venv/bin/xdigest import-session     # (re)use the X login from your browser: paste auth_token + ct0 cookies
.venv/bin/xdigest run                # scrape → sort → build docs/ → push (what the daily job runs)
XDIGEST_HEADED=1 .venv/bin/xdigest run   # same, with the browser visible
.venv/bin/xdigest build [--push]     # re-apply overrides and rebuild, no scraping, no Claude calls
.venv/bin/xdigest sort [--all] [--push]  # sort unsorted items with Claude (--all: re-sort everything)
.venv/bin/xdigest install-schedule   # daily at 08:00 via launchd; retries at 12:00, 17:00, 21:00 if that run failed
.venv/bin/xdigest uninstall-schedule
```

## Sorting

Sorting uses the Claude Code CLI (`claude -p`, Haiku) signed in with your Claude plan: no API key and no
per-token bill (any `ANTHROPIC_API_KEY` is removed from its environment). It runs with no tools and no MCP servers;
only new items are sent, in batches of 30. If Claude is unavailable, items fall back to the keyword rules in
`xdigest/rules.yaml` and are retried on the next run. Note lines that are only headings ("Daily", "2. Science…")
are kept but not shown.

- Change how it sorts: edit the instructions in `xdigest/sorter.py`, then `xdigest sort --all --push`.
- Move a single item: add `"<item id>": "<section>"` (`ai`, `science`, `startups`, `content`, `misc`) to
  `~/Library/Application Support/x-digest/overrides.json` (ids look like `bm:123…` / `dm:…` / `note:…`),
  then `xdigest build --push`.

## Tidbit

Each run also sends new items to your Tidbit feed as private posts (`xdigest/tidbit.py`).

- Every item becomes a note post: its own text, as written, never sent to an AI model. The section is the topic label.
- An item linking to an outside page also sends the page's URL, so Tidbit can summarise it as a second post.
  Pages Tidbit can't read (tool pages, paywalls) are skipped there, but the note still arrives.
- Note headings and lines under five words are not sent.

```bash
.venv/bin/xdigest tidbit-setup [--backfill]  # store the ingest secret in Keychain; --backfill also sends existing items
.venv/bin/xdigest tidbit-push                # send anything not sent yet, now
.venv/bin/xdigest tidbit-archive             # put the items from before setup on the X Digest page only, not the feed
```

Sent ids are kept in `~/Library/Application Support/x-digest/tidbit_sent.json`. If Tidbit is unreachable,
the digest still publishes, you get a notification, and the items are retried next run.

## When something breaks

The scheduled run keeps the Mac awake while it works (`caffeinate`), waits up to two minutes for the network after a
wake, and sends new items to Tidbit before pushing the site, so a slow push can't hold them back. If it fails it tries
again at 12:00, 17:00 and 21:00; once a run succeeds, the rest of that day's slots do nothing. A digest commit that
couldn't be pushed is pushed by the next run.

You get a macOS notification. Logs: `~/Library/Application Support/x-digest/logs/`.
- "log in again" → run `xdigest import-session` with fresh cookies from your browser.
- "N not sorted yet" → Claude was unreachable or you hit your plan's limit; they're retried tomorrow,
  or run `xdigest sort --push`.
- "PIN rejected" → `xdigest setup` and enter the current XChat PIN (it won't retry a wrong PIN on its own).
- "No Bookmarks data captured" / "no messages were readable" → X changed its page; selectors live at the top of
  `xdigest/scrape/dms.py` and in `xdigest/scrape/bookmarks.py`.
