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


def test_parse_shared_post_card():
    raw = [{"id": "7fb138e4-9717-4371-9c92-77402e5ef1da", "note": "",
            "card": "Carter Munk\nDec 19\n8 IRL hot takes for 2027. Some will age terribly",
            "links": ["https://x.com/carter_munk/status/2134276922162970888", "https://x.com/carter_munk"]},
           {"id": "b026", "note": "#project try this",
            "card": "Suraj Sharma\nDec 11\nautoresearch trains itself https://t.co/bDcg",
            "links": ["https://x.com/suraj_sharma14/status/2131245091142644187", "https://t.co/bDcg"]}]
    a, b = parse_messages(raw, "me")
    assert a.id == "dm:7fb138e4-9717-4371-9c92-77402e5ef1da"
    assert a.text == "8 IRL hot takes for 2027. Some will age terribly"   # author/date lines dropped
    assert a.url == "https://x.com/carter_munk/status/2134276922162970888"
    assert [l.url for l in a.links] == ["https://x.com/carter_munk/status/2134276922162970888"]
    assert b.text == "#project try this\n\nautoresearch trains itself"
    assert [l.url for l in b.links] == ["https://x.com/suraj_sharma14/status/2131245091142644187", "https://t.co/bDcg"]
