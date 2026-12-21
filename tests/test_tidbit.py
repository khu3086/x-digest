import json
import urllib.error

import pytest

from xdigest import tidbit
from xdigest.models import Item, Link


def mk(i, text="one two three four five six", source="bookmark", links=(), kind="read", section="science", summary=""):
    return Item(id=i, source=source, text=text, url=f"https://x.com/a/status/{i}", author="a", created_at="2026-12-20T00:00:00Z",
                links=[Link(url=u, title="T") for u in links], kind=kind, section=section, summary=summary)


@pytest.fixture
def env(tmp_path, monkeypatch):
    monkeypatch.setattr(tidbit.paths, "STATE_DIR", tmp_path)
    store = {}
    monkeypatch.setattr(tidbit.secrets, "get", lambda s: store.get(s))
    monkeypatch.setattr(tidbit.secrets, "set", lambda s, v: store.__setitem__(s, v))
    return store


def test_outside_link_sends_url_and_note():
    link, note = tidbit.to_payloads(mk("1", links=["https://x.com/a/status/1", "https://example.com/post"], summary="Sum"))
    assert link == {"id": "1:link", "url": "https://example.com/post", "title": "Sum", "label": "Science"}
    assert note["id"] == "1" and note["text"].endswith("Link: https://example.com/post")
    assert note["url"] == "https://x.com/a/status/1"  # the tweet, so it never collides with the article


def test_bare_link_note_falls_back_to_summary():
    _, note = tidbit.to_payloads(mk("5", text="https://example.com", source="dm", links=["https://example.com/"], summary="A tool"))
    assert note["text"].startswith("A tool")


def test_plain_post_becomes_note_with_attribution():
    [p] = tidbit.to_payloads(mk("2", links=["https://x.com/b/status/9"]))
    assert p["text"].endswith("— @a on X") and p["url"] == "https://x.com/a/status/2" and "title" in p


def test_headings_and_short_lines_are_skipped():
    assert tidbit.to_payloads(mk("3", kind="heading")) == []
    assert tidbit.to_payloads(mk("4", text="chip design", source="note")) == []


def test_item_with_link_is_sent_only_when_both_accepted(env):
    tidbit.setup("s", [])
    it = mk("L", links=["https://example.com/a"])
    tidbit.forward([it], post=lambda s, b: {"results": [{"status": "queued"}, {"status": "error"}]})
    assert "L" not in tidbit.load_sent()
    n, _ = tidbit.forward([it], post=lambda s, b: {"results": [{"status": "queued"}, {"status": "created"}]})
    assert n == 2 and "L" in tidbit.load_sent()


def test_not_set_up_sends_nothing(env):
    calls = []
    assert tidbit.forward([mk("1")], post=lambda s, b: calls.append(b)) == (0, [])
    assert calls == []


def test_setup_starts_from_now_and_sends_only_new(env):
    old = [mk("old")]
    tidbit.setup("s3cret", old)
    calls = []

    def post(secret, body):
        calls.append((secret, body))
        return {"results": [{"status": "created"} for _ in body["items"]]}

    assert tidbit.forward(old + [mk("new"), mk("hd", kind="heading")], post=post) == (1, [])
    assert [i["id"] for i in calls[0][1]["items"]] == ["new"] and calls[0][0] == "s3cret"
    assert tidbit.forward(old + [mk("new")], post=post) == (0, [])  # nothing sent twice
    assert len(calls) == 1


def test_backfill_sends_existing(env):
    tidbit.setup("s", [mk("old")], backfill=True)
    n, _ = tidbit.forward([mk("old")], post=lambda s, b: {"results": [{"status": "queued"}]})
    assert n == 1


def test_failure_keeps_items_for_next_run(env):
    tidbit.setup("s", [])

    def boom(secret, body):
        raise urllib.error.URLError("offline")

    n, errors = tidbit.forward([mk("a")], post=boom)
    assert n == 0 and errors and "a" not in tidbit.load_sent()
    n, _ = tidbit.forward([mk("a")], post=lambda s, b: {"results": [{"status": "created"}]})
    assert n == 1


def test_batches_of_fifty(env):
    tidbit.setup("s", [])
    sizes = []

    def post(secret, body):
        sizes.append(len(body["items"]))
        return {"results": [{"status": "created"} for _ in body["items"]]}

    assert tidbit.forward([mk(str(i)) for i in range(120)], post=post)[0] == 120
    assert sizes == [50, 50, 20]
    assert json.loads(tidbit.sent_file().read_text())["sent"]


def test_archive_sends_old_notes_off_feed(env):
    old = [mk("o1"), mk("o2", links=["https://example.com/x"]), mk("o3", kind="heading")]
    tidbit.setup("s", old)
    bodies = []

    def post(secret, body):
        bodies.append(body)
        return {"results": [{"status": "created"} for _ in body["items"]]}

    assert tidbit.archive(old + [mk("new")], post=post) == (2, [])
    assert bodies[0]["feed"] is False
    assert [p["id"] for p in bodies[0]["items"]] == ["o1", "o2"]  # notes only; the new item is left for the feed
    assert all("text" in p for p in bodies[0]["items"])
