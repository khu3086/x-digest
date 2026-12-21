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
from .sorter import SECTIONS, fallback, is_sorted, sort_items
from .store import apply_overrides, load_items, load_overrides, merge, save_items

log = logging.getLogger(__name__)
LIVE_SOURCES = {"note"}  # mirror the source's current state instead of keeping everything forever


class PartialScrape(Exception):
    """Some sources scraped fine (items) and some failed (errors)."""

    def __init__(self, items: list[Item], errors: list[str]):
        super().__init__("; ".join(errors))
        self.items, self.errors = items, errors


def process(existing: list[Item], scraped: list[Item], overrides: dict, rules: dict, now: str,
            enrich: Callable[[list[Item]], None] | None = None,
            sort: Callable[[list[Item]], tuple[int, list[str]]] | None = None) -> tuple[list[Item], list[Item]]:
    # A live source that was read this run replaces its old items (deleted lines disappear);
    # if it wasn't read (failure / nothing returned), its old items are kept.
    live = {i.source for i in scraped if i.source in LIVE_SOURCES}
    current = {i.id for i in scraped}
    existing = [e for e in existing if e.source not in live or e.id in current]
    all_items, new = merge(existing, scraped, now)
    (enrich or enrich_links)(new)
    recategorize(all_items, overrides, rules)
    if sort:
        sort_unsorted(all_items, overrides, sort)
    return all_items, new


def sort_unsorted(items: list[Item], overrides: dict, sort: Callable = sort_items) -> tuple[int, list[str]]:
    """Have Claude sort every item it hasn't sorted yet (new ones, and ones a failed run left behind)."""
    todo = [i for i in items if not is_sorted(i)]
    done, errors = sort(todo) if todo else (0, [])
    apply_section_overrides(items, overrides)
    if todo:
        log.info("sorted %d/%d items with Claude", done, len(todo))
    return done, errors


def apply_section_overrides(items: list[Item], overrides: dict) -> None:
    for item in items:
        if overrides.get(item.id) in SECTIONS:
            item.section = overrides[item.id]


def recategorize(items: list[Item], overrides: dict, rules: dict) -> None:
    """Re-apply rules + overrides to every item, so edits to rules.yaml/overrides.json take effect.

    An override is either a rule category (old style) or a section key (moves the item to that section).
    Items Claude hasn't sorted get a rule-based section/kind as a fallback.
    """
    for item in items:
        ov = overrides.get(item.id)
        if ov and ov not in SECTIONS:
            item.category = ov
        else:
            item.category, item.tags = classify(item, rules)
        item.companies = extract_companies(item, rules) if item.category == "companies" else []
        if not is_sorted(item):
            fallback(item)
    apply_section_overrides(items, overrides)


def _log_failure(now: str, text: str) -> None:
    paths.LOGS.mkdir(parents=True, exist_ok=True)
    with open(paths.LOGS / f"run-{now[:10]}.log", "a") as f:
        f.write(f"--- {now}\n{text}\n")


def run(scrape_fn: Callable[[set], list[Item]], publish_fn: Callable[[list[Item]], None], now: str | None = None) -> int:
    now = now or datetime.now(timezone.utc).isoformat(timespec="seconds")
    errors: list[str] = []
    try:
        existing = load_items(paths.ITEMS)
        try:
            scraped = scrape_fn({i.id for i in existing})
        except PartialScrape as p:
            scraped, errors = p.items, p.errors
        sort_errors: list[str] = []

        def sort(todo: list[Item]) -> tuple[int, list[str]]:
            done, errs = sort_items(todo)
            sort_errors.extend(errs)
            return done, errs

        all_items, new = process(existing, scraped, load_overrides(paths.OVERRIDES), load_rules(), now,
                                 enrich=enrich_links, sort=sort)
        save_items(paths.ITEMS, all_items)
        publish_fn(all_items)
    except LoginRequired as e:
        _log_failure(now, f"LoginRequired at {e}")
        notify.send("X digest FAILED", "X session expired: log in again (run `xdigest import-session`)")
        return 2
    except Exception as e:
        _log_failure(now, traceback.format_exc())
        notify.send("X digest FAILED", f"{type(e).__name__}: {e}"[:200])
        return 1
    if errors:
        _log_failure(now, "\n".join(errors))
        notify.send("X digest FAILED (partly)", f"saved {len(new)} new; failed: {'; '.join(errors)}"[:200])
        return 1
    unsorted = sum(not is_sorted(i) for i in all_items)
    if sort_errors:
        _log_failure(now, "sorting: " + "\n".join(sort_errors))
    extra = f"; {unsorted} not sorted yet, will retry" if unsorted else ""
    notify.send("X digest", f"{len(new)} new items ({len(all_items)} total){extra}")
    return 0
