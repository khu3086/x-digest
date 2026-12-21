from __future__ import annotations

from ..models import Item


class ScrollTracker:
    """Decides when an incremental scrape should stop.

    feed() returns "known" (hit an already-saved item, normal daily stop), "end" (X says
    there is nothing older), "idle" (3 feeds in a row added nothing) or "continue".
    While backfilling, known items don't stop the scroll, so an interrupted first run
    is finished on later runs.
    """

    def __init__(self, known: set[str], backfill: bool, idle_limit: int = 3):
        self.known, self.backfill, self.idle_limit = known, backfill, idle_limit
        self._found: dict[str, Item] = {}
        self.idle = 0
        self.reached_end = False

    @property
    def found(self) -> list[Item]:
        return list(self._found.values())

    def feed(self, batch: list[Item], end: bool = False) -> str:
        added, hit_known = 0, False
        for it in batch:
            if it.id in self.known:
                hit_known = True
            elif it.id not in self._found:
                self._found[it.id] = it
                added += 1
        if end:
            self.reached_end = True
            return "end"
        if hit_known and not self.backfill:
            return "known"
        self.idle = self.idle + 1 if added == 0 else 0
        return "idle" if self.idle >= self.idle_limit else "continue"
