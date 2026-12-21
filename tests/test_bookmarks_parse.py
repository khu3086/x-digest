import json
from pathlib import Path

from xdigest.scrape.bookmarks import parse_timeline

FIX = Path(__file__).parent / "fixtures" / "bookmarks_page.json"


def test_parse_timeline_extracts_tweets():
    items = parse_timeline(json.loads(FIX.read_text()))
    # quoted tweets are not bookmarks themselves
    assert [i.id for i in items] == ["bm:111", "bm:222"]
    a, b = items
    assert a.author == "alice" and a.url == "https://x.com/alice/status/111"
    assert a.links[0].url == "https://arxiv.org/abs/2612.0001"
    assert a.created_at == "2026-12-15T10:30:00+00:00"
    assert a.source == "bookmark"
    assert b.author == "bob"
    assert b.text.startswith("A very long note tweet about Acme")
    assert b.links[0].url == "https://acme.ai"


def test_parse_timeline_strips_tco_from_text():
    a = parse_timeline(json.loads(FIX.read_text()))[0]
    assert "t.co" not in a.text
