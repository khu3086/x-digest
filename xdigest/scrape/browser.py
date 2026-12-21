from __future__ import annotations

from .. import paths


class LoginRequired(Exception):
    pass


def open_context(headless: bool):
    from playwright.sync_api import sync_playwright

    paths.ensure()
    pw = sync_playwright().start()
    ctx = pw.chromium.launch_persistent_context(
        str(paths.PROFILE), headless=headless, viewport={"width": 1280, "height": 900}, locale="en-US",
    )
    return pw, ctx


def ensure_logged_in(page) -> None:
    page.goto("https://x.com/home", wait_until="domcontentloaded")
    page.wait_for_timeout(4000)
    if "/login" in page.url or "/i/flow/login" in page.url or page.url.rstrip("/") in ("https://x.com", "https://twitter.com"):
        raise LoginRequired(page.url)
