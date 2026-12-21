from __future__ import annotations

import logging
import traceback
from datetime import datetime, timezone
from typing import Callable

from . import notify, paths
from .enrich import enrich_links
from .models import Item
from .rules import classify, extract_companies, load_rules
from .scrape.browser import LoginRequired
from .store import apply_overrides, load_items, load_overrides, merge, save_items

log = logging.getLogger(__name__)


def process(existing: list[Item], scraped: list[Item], overrides: dict, rules: dict, now: str,
            enrich: Callable[[list[Item]], None] | None = None) -> tuple[list[Item], list[Item]]:
    all_items, new = merge(existing, scraped, now)
    (enrich or enrich_links)(new)
    for item in new:
        if item.id in overrides:
            item.category = overrides[item.id]
        else:
            item.category, item.tags = classify(item, rules)
        item.companies = extract_companies(item, rules) if item.category == "companies" else []
    apply_overrides(all_items, overrides)
    return all_items, new


def run(scrape_fn: Callable[[set], list[Item]], publish_fn: Callable[[list[Item]], None], now: str | None = None) -> int:
    now = now or datetime.now(timezone.utc).isoformat(timespec="seconds")
    try:
        existing = load_items(paths.ITEMS)
        scraped = scrape_fn({i.id for i in existing})
        all_items, new = process(existing, scraped, load_overrides(paths.OVERRIDES), load_rules(), now,
                                 enrich=enrich_links)
        save_items(paths.ITEMS, all_items)
        publish_fn(all_items)
    except LoginRequired:
        notify.send("X digest FAILED", "X session expired: log in again (run `xdigest setup`)")
        return 2
    except Exception as e:
        paths.LOGS.mkdir(parents=True, exist_ok=True)
        (paths.LOGS / f"run-{now[:10]}.log").write_text(traceback.format_exc())
        notify.send("X digest FAILED", f"{type(e).__name__}: {e}"[:200])
        return 1
    notify.send("X digest", f"{len(new)} new items ({len(all_items)} total)")
    return 0
