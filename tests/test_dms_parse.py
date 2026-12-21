from xdigest.scrape.dms import parse_messages


def test_parse_messages_ids_and_links():
    raw = [
        {"id": "m1", "text": "#research look at this https://t.co/x", "time": "2026-12-20T09:00:00.000Z",
         "links": ["https://arxiv.org/abs/1", "https://x.com/someone"]},
        {"id": "", "text": "plain note", "time": "2026-12-20T10:00:00.000Z", "links": []},
        {"id": "m3", "text": "", "time": "", "links": []},  # empty bubble (e.g. image only) is dropped
    ]
    items = parse_messages(raw, "me")
    assert len(items) == 2
    a, b = items
    assert a.id == "dm:m1" and a.source == "dm" and a.author == "me"
    assert [l.url for l in a.links] == ["https://arxiv.org/abs/1"]  # x.com profile links are dropped
    assert "t.co" not in a.text
    assert b.id.startswith("dm:h") and len(b.id) > 10  # hash fallback is stable
    assert parse_messages(raw, "me")[1].id == b.id
