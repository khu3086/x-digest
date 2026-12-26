from __future__ import annotations

import argparse
import getpass
import json
import logging
import os
import sys
from datetime import datetime, timezone

from . import notify, paths, pipeline, schedule, secrets, tidbit
from .publish import publish
from .site_build import build
from .rules import load_rules
from .sorter import is_sorted, sort_items
from .store import load_items, load_overrides, save_items

SITE_DIR = paths.REPO / "docs"
MIN_PASSWORD = 10


def valid_site_password(pw: str) -> bool:
    return len(pw) >= MIN_PASSWORD


def _load_state() -> dict:
    f = paths.STATE_DIR / "state.json"
    try:
        return json.loads(f.read_text())
    except (OSError, ValueError):
        return {}


def _save_state(state: dict) -> None:
    (paths.STATE_DIR / "state.json").write_text(json.dumps(state, indent=1))


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _publish(items, push: bool = True) -> None:
    pw = secrets.get(secrets.SITE_PASSWORD)
    if not pw:
        raise RuntimeError("No site password stored (run `xdigest setup`)")
    build(items, SITE_DIR, pw, _now())
    if push:
        publish(paths.REPO)


def _scrape(known: set[str]):
    from .scrape import bookmarks, dms
    from .scrape.browser import ensure_logged_in, open_context

    headless = os.environ.get("XDIGEST_HEADED") != "1"
    state = _load_state()
    items, errors = [], []
    pw, ctx = open_context(headless=headless)
    try:
        page = ctx.pages[0] if ctx.pages else ctx.new_page()
        ensure_logged_in(page)  # LoginRequired aborts the whole run
        try:
            found, reached_end = bookmarks.scrape(page, known, backfill=not state.get("bookmarks_backfill_done"))
            items += found
            if reached_end and not state.get("bookmarks_backfill_done"):
                state["bookmarks_backfill_done"] = True
                _save_state(state)
        except Exception as e:
            logging.exception("bookmarks failed")
            errors.append(f"bookmarks: {type(e).__name__}: {e}")
        if os.environ.get("XDIGEST_SKIP_DMS") != "1":
            try:
                items += dms.scrape(page, secrets.get(secrets.PIN), known)
            except Exception as e:
                logging.exception("dms failed")
                errors.append(f"dms: {type(e).__name__}: {e}")
    finally:
        ctx.close()
        pw.stop()
    pattern = load_rules().get("apple_notes_title")
    if pattern and os.environ.get("XDIGEST_SKIP_NOTES") != "1":
        try:
            from .sources import apple_notes
            items += apple_notes.scrape(pattern)
        except Exception as e:
            logging.exception("apple notes failed")
            errors.append(f"notes: {type(e).__name__}: {e}")
    if errors:
        raise pipeline.PartialScrape(items, errors)
    return items


def cmd_setup(_args) -> int:
    from .scrape.browser import open_context

    print("A browser window will open. Log into X there, then come back here and press Enter.")
    pw, ctx = open_context(headless=False)
    page = ctx.pages[0] if ctx.pages else ctx.new_page()
    page.goto("https://x.com/login")
    input("Press Enter once you're logged in and can see your home timeline… ")
    ctx.close()
    pw.stop()
    pin = getpass.getpass("XChat PIN (leave empty to keep current): ")
    if pin:
        secrets.set(secrets.PIN, pin)
    if pin:
        from .scrape.dms import clear_pin_marker
        clear_pin_marker()
    while True:
        site = getpass.getpass(f"Website password, at least {MIN_PASSWORD} characters (empty = keep current): ")
        if not site or valid_site_password(site):
            break
        print("Too short. The encrypted data is public, so use a long passphrase.")
    if site:
        secrets.set(secrets.SITE_PASSWORD, site)
    print("Saved. Try it now with: xdigest run")
    return 0


def cmd_import_session(_args) -> int:
    """Use the X login from your normal browser (auth_token + ct0 cookies) instead of signing in here."""
    from .scrape.browser import ensure_logged_in, import_session, open_context

    auth_token = getpass.getpass("auth_token cookie: ").strip()
    ct0 = getpass.getpass("ct0 cookie: ").strip()
    pw, ctx = open_context(headless=True)
    try:
        import_session(ctx, auth_token, ct0)
        ensure_logged_in(ctx.pages[0] if ctx.pages else ctx.new_page())
    finally:
        ctx.close()
        pw.stop()
    print("Session imported and working.")
    return 0


def _publish_and_forward(items) -> None:
    # Tidbit goes first and on its own: a failed site push must not hold back the feed, and a Tidbit
    # failure is reported but never fails the digest run.
    try:
        _forward(items)
    finally:
        _publish(items)


def _forward(items) -> None:
    try:
        done, errors = tidbit.forward(items)
    except Exception as e:  # noqa: BLE001
        done, errors = 0, [f"{type(e).__name__}: {e}"]
    if done:
        logging.info("sent %d items to Tidbit", done)
    if errors:
        logging.error("tidbit: %s", "; ".join(errors))
        notify.send("X digest → Tidbit failed", "; ".join(errors)[:200] + " (retried next run)")


def _today() -> str:
    return datetime.now().date().isoformat()


def _wait_for_network(host: str = "x.com", tries: int = 12, delay: float = 10.0) -> bool:
    """Right after a wake, Wi-Fi can take a while to come back. Wait up to ~2 minutes for it."""
    import socket
    import time

    for i in range(tries):
        try:
            socket.create_connection((host, 443), timeout=5).close()
            return True
        except OSError:
            if i < tries - 1:
                time.sleep(delay)
    return False


def cmd_run(args) -> int:
    scheduled = getattr(args, "scheduled", False)
    state = _load_state()
    if scheduled and state.get("last_ok") == _today():
        return 0  # a retry slot, and today's run already worked
    if not _wait_for_network():
        logging.error("no network; will retry at the next scheduled time")
        if not scheduled:
            print("No network connection.")
        return 1
    rc = pipeline.run(_scrape, _publish_and_forward)
    if rc == 0:
        state = _load_state()
        state["last_ok"] = _today()
        _save_state(state)
    return rc


def cmd_tidbit_setup(args) -> int:
    secret = getpass.getpass("Tidbit ingest secret: ").strip()
    if not secret:
        print("No secret given; nothing changed.")
        return 1
    items = load_items(paths.ITEMS)
    tidbit.setup(secret, items, backfill=args.backfill)
    print("Saved. New items go to Tidbit on each run" + (" (existing ones too, on the next push)." if args.backfill else "."))
    return 0


def cmd_tidbit_archive(_args) -> int:
    done, errors = tidbit.archive(load_items(paths.ITEMS))
    for e in errors:
        print("  failed:", e)
    print(f"{done} older items are on the X Digest page in Tidbit (not in the feed).")
    return 0 if not errors else 1


def cmd_tidbit_push(_args) -> int:
    done, errors = tidbit.forward(load_items(paths.ITEMS))
    for e in errors:
        print("  failed:", e)
    print(f"Sent {done} items to Tidbit.")
    return 0 if not errors else 1


def cmd_build(args) -> int:
    items = load_items(paths.ITEMS)
    pipeline.recategorize(items, load_overrides(paths.OVERRIDES), load_rules())
    save_items(paths.ITEMS, items)
    _publish(items, push=args.push)
    print(f"Built {SITE_DIR}")
    return 0


def cmd_sort(args) -> int:
    """Sort items with Claude: the ones not sorted yet, or all of them with --all."""
    items = load_items(paths.ITEMS)
    overrides = load_overrides(paths.OVERRIDES)
    pipeline.recategorize(items, overrides, load_rules())
    if args.all:  # keeps each item's current sort if its batch fails
        todo = len(items)
        print(f"Sorting {todo} items with Claude…")
        done, errors = sort_items(items)
        pipeline.apply_section_overrides(items, overrides)
    else:
        todo = sum(not is_sorted(i) for i in items)
        print(f"Sorting {todo} items with Claude…")
        done, errors = pipeline.sort_unsorted(items, overrides)
    save_items(paths.ITEMS, items)
    for e in errors:
        print("  failed batch:", e)
    print(f"Sorted {done}/{todo}.")
    _publish(items, push=args.push)
    print(f"Built {SITE_DIR}")
    return 0 if not errors else 1


def main(argv=None) -> int:
    paths.ensure()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s",
                        handlers=[logging.StreamHandler(), logging.FileHandler(paths.LOGS / "xdigest.log")])
    p = argparse.ArgumentParser(prog="xdigest", description="Daily X bookmarks + self-DM digest")
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("setup", help="log into X, store XChat PIN and site password").set_defaults(fn=cmd_setup)
    sub.add_parser("import-session", help="reuse your browser's X login cookies").set_defaults(fn=cmd_import_session)
    r = sub.add_parser("run", help="scrape, categorize, build and push")
    r.add_argument("--scheduled", action="store_true", help="(launchd) skip if today's run already succeeded")
    r.set_defaults(fn=cmd_run)
    b = sub.add_parser("build", help="rebuild the site from saved items (no scraping)")
    b.add_argument("--push", action="store_true")
    b.set_defaults(fn=cmd_build)
    so = sub.add_parser("sort", help="sort items with Claude (unsorted ones, or --all), then rebuild")
    so.add_argument("--all", action="store_true", help="re-sort everything, not just unsorted items")
    so.add_argument("--push", action="store_true")
    so.set_defaults(fn=cmd_sort)
    ts = sub.add_parser("tidbit-setup", help="store the Tidbit ingest secret and start forwarding items")
    ts.add_argument("--backfill", action="store_true", help="also send the items already in the digest")
    ts.set_defaults(fn=cmd_tidbit_setup)
    sub.add_parser("tidbit-push", help="send items not yet in Tidbit now").set_defaults(fn=cmd_tidbit_push)
    sub.add_parser("tidbit-archive", help="put older items on the X Digest page in Tidbit, not the feed").set_defaults(
        fn=cmd_tidbit_archive)
    s = sub.add_parser("install-schedule", help="run daily via launchd")
    s.add_argument("--hour", type=int, default=8)
    s.set_defaults(fn=lambda a: schedule.install(a.hour) or 0)
    sub.add_parser("uninstall-schedule").set_defaults(fn=lambda a: schedule.uninstall() or 0)
    args = p.parse_args(argv)
    return args.fn(args)


if __name__ == "__main__":
    sys.exit(main())
