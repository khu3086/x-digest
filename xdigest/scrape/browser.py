from __future__ import annotations

from .. import paths

PROFILE_LINK = 'a[data-testid="AppTabBar_Profile_Link"]'


class LoginRequired(Exception):
    pass


class ScrapeError(Exception):
    """The page loaded but yielded nothing we recognise: X probably changed something."""


def open_context(headless: bool):
    from playwright.sync_api import sync_playwright

    paths.ensure()
    pw = sync_playwright().start()
    ctx = pw.chromium.launch_persistent_context(
        str(paths.PROFILE), headless=headless, viewport={"width": 1280, "height": 900}, locale="en-US",
    )
    return pw, ctx


def ensure_logged_in(page) -> None:
    """Positive check: a logged-in X page shows the profile tab. Anything else (login, lock, challenge) fails."""
    page.goto("https://x.com/home", wait_until="domcontentloaded")
    try:
        page.locator(PROFILE_LINK).first.wait_for(timeout=20000)
    except Exception:
        raise LoginRequired(page.url)
