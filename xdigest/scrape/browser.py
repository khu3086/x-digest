from __future__ import annotations

from .. import paths

PROFILE_LINK = 'a[aria-label="Profile"], a[data-testid="AppTabBar_Profile_Link"]'


class LoginRequired(Exception):
    pass


class ScrapeError(Exception):
    """The page loaded but yielded nothing we recognise: X probably changed something."""


def open_context(headless: bool):
    from playwright.sync_api import sync_playwright

    paths.ensure()
    pw = sync_playwright().start()
    opts = dict(
        headless=headless, viewport={"width": 1280, "height": 900}, locale="en-US",
        # Look like a normal browser: X blocks sign-ins/sessions from obviously automated ones.
        args=["--disable-blink-features=AutomationControlled"],
        ignore_default_args=["--enable-automation"],
    )

    def launch(**extra):
        try:
            return pw.chromium.launch_persistent_context(str(paths.PROFILE), channel="chrome", **opts, **extra)
        except Exception:  # Google Chrome not installed: fall back to Playwright's Chromium
            return pw.chromium.launch_persistent_context(str(paths.PROFILE), **opts, **extra)

    ctx = launch()
    if headless:
        # X refuses requests from a browser announcing itself as "HeadlessChrome".
        page = ctx.pages[0] if ctx.pages else ctx.new_page()
        ua = page.evaluate("navigator.userAgent")
        if "Headless" in ua:
            ctx.close()
            ctx = launch(user_agent=ua.replace("HeadlessChrome", "Chrome"))
    return pw, ctx


def import_session(ctx, auth_token: str, ct0: str) -> None:
    """Reuse an existing x.com login (cookies copied from the user's own browser) instead of signing in."""
    cookies = []
    for domain in (".x.com", ".twitter.com"):
        cookies += [
            {"name": "auth_token", "value": auth_token, "domain": domain, "path": "/", "secure": True,
             "httpOnly": True, "sameSite": "None", "expires": 2147483647},
            {"name": "ct0", "value": ct0, "domain": domain, "path": "/", "secure": True,
             "sameSite": "Lax", "expires": 2147483647},
        ]
    ctx.add_cookies(cookies)


def ensure_logged_in(page) -> None:
    """Positive check: a logged-in X page shows the profile tab. Anything else (login, lock, challenge) fails."""
    page.goto("https://x.com/home", wait_until="domcontentloaded")
    try:
        page.locator(PROFILE_LINK).first.wait_for(timeout=20000)
    except Exception:
        raise LoginRequired(page.url)
