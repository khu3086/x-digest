from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path

from .models import Item


def load_items(path: Path) -> list[Item]:
    path = Path(path)
    if not path.exists():
        return []
    return [Item.from_dict(d) for d in json.loads(path.read_text())]


def save_items(path: Path, items: list[Item]) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    data = [i.to_dict() for i in sorted(items, key=lambda i: i.saved_at, reverse=True)]
    fd, tmp = tempfile.mkstemp(dir=path.parent, suffix=".tmp")
    with os.fdopen(fd, "w") as f:
        json.dump(data, f, indent=1, ensure_ascii=False)
    os.replace(tmp, path)


def merge(existing: list[Item], new: list[Item], now: str) -> tuple[list[Item], list[Item]]:
    seen = {i.id for i in existing}
    added: list[Item] = []
    for item in new:
        if item.id in seen:
            continue
        seen.add(item.id)
        item.saved_at = item.saved_at or now
        added.append(item)
    return existing + added, added


def load_overrides(path: Path) -> dict[str, str]:
    path = Path(path)
    if not path.exists():
        return {}
    return json.loads(path.read_text())


def apply_overrides(items: list[Item], overrides: dict[str, str]) -> None:
    for item in items:
        if item.id in overrides:
            item.category = overrides[item.id]
