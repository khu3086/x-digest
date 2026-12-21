from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Literal


@dataclass
class Link:
    url: str
    title: str = ""
    description: str = ""


@dataclass
class Item:
    id: str
    source: Literal["bookmark", "dm", "note"]
    text: str
    url: str
    author: str
    created_at: str
    links: list[Link] = field(default_factory=list)
    saved_at: str = ""
    category: str = ""
    tags: list[str] = field(default_factory=list)
    companies: list[str] = field(default_factory=list)
    section: str = ""  # one of sorter.SECTIONS
    kind: str = ""  # one of sorter.KINDS
    summary: str = ""  # one-line summary written by Claude
    sorted_by: str = ""  # "claude" once Claude has sorted it; otherwise rule-based fallback

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, d: dict) -> "Item":
        d = dict(d)
        d.pop("title", None)
        d["links"] = [Link(**l) for l in d.get("links", [])]
        return cls(**d)
