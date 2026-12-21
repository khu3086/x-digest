from __future__ import annotations

import argparse
import getpass
import logging
import os
import sys
from datetime import datetime, timezone

from . import paths, pipeline, schedule, secrets
from .publish import publish
from .site_build import build
from .store import load_items

SITE_DIR = paths.REPO / "docs"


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
    pw, ctx = open_context(headless=headless)
    try:
        page = ctx.pages[0] if ctx.pages else ctx.new_page()
        ensure_logged_in(page)
        items = bookmarks.scrape(page, known)
        if os.environ.get("XDIGEST_SKIP_DMS") != "1":
            items += dms.scrape(page, secrets.get(secrets.PIN), known)
        return items
    finally:
        ctx.close()
        pw.stop()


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
    site = getpass.getpass("Website password (leave empty to keep current): ")
    if site:
        secrets.set(secrets.SITE_PASSWORD, site)
    print("Saved. Try it now with: xdigest run")
    return 0


def cmd_run(_args) -> int:
    return pipeline.run(_scrape, _publish)


def cmd_build(args) -> int:
    _publish(load_items(paths.ITEMS), push=args.push)
    print(f"Built {SITE_DIR}")
    return 0


def main(argv=None) -> int:
    paths.ensure()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s",
                        handlers=[logging.StreamHandler(), logging.FileHandler(paths.LOGS / "xdigest.log")])
    p = argparse.ArgumentParser(prog="xdigest", description="Daily X bookmarks + self-DM digest")
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("setup", help="log into X, store XChat PIN and site password").set_defaults(fn=cmd_setup)
    sub.add_parser("run", help="scrape, categorize, build and push").set_defaults(fn=cmd_run)
    b = sub.add_parser("build", help="rebuild the site from saved items (no scraping)")
    b.add_argument("--push", action="store_true")
    b.set_defaults(fn=cmd_build)
    s = sub.add_parser("install-schedule", help="run daily via launchd")
    s.add_argument("--hour", type=int, default=8)
    s.set_defaults(fn=lambda a: schedule.install(a.hour) or 0)
    sub.add_parser("uninstall-schedule").set_defaults(fn=lambda a: schedule.uninstall() or 0)
    args = p.parse_args(argv)
    return args.fn(args)


if __name__ == "__main__":
    sys.exit(main())
