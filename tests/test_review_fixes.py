"""Tests for the whole-branch review findings (one per finding)."""
import json
import subprocess

import pytest

from xdigest import pipeline, publish
from xdigest.models import Item, Link
from xdigest.rules import classify, load_rules
from xdigest.scrape import bookmarks, dms
from xdigest.scrape.browser import LoginRequired, ScrapeError, ensure_logged_in
from xdigest.scrape.scroll import ScrollTracker
from xdigest.site_build import ITERATIONS, build

R = load_rules()


def mk(i, text="lol", links=(), source="dm"):
    return Item(id=i, source=source, text=text, url="u", author="me", created_at="t", links=[Link(url=u) for u in links])


# 1. publish only from main, sync first
def _git(repo, *a):
    return subprocess.run(["git", "-C", str(repo), *a], check=True, capture_output=True, text=True).stdout.strip()


def test_publish_refuses_off_main(tmp_path):
    _git(tmp_path, "init", "-q", "-b", "main")
    _git(tmp_path, "-c", "user.email=a@b", "-c", "user.name=a", "commit", "-q", "--allow-empty", "-m", "init")
    _git(tmp_path, "switch", "-q", "-c", "feature")
    (tmp_path / "docs").mkdir(); (tmp_path / "docs" / "x").write_text("1")
    with pytest.raises(RuntimeError, match="main"):
        publish.publish(tmp_path)


# 2. rules/overrides re-applied to existing items
def test_process_reclassifies_existing_when_rules_change():
    old = mk("dm:old", "new preprint paper"); old.category = "misc"; old.saved_at = "2026-01-01"
    all_, new = pipeline.process([old], [], {}, R, now="n", enrich=lambda i: None)
    assert old.category == "research" and new == []


def test_process_keeps_override_on_existing():
    old = mk("dm:old", "new preprint paper"); old.saved_at = "2026-01-01"
    pipeline.process([old], [], {"dm:old": "projects"}, R, now="n", enrich=lambda i: None)
    assert old.category == "projects"


# 3. x.com links never get the useless "X" title
def test_enrich_ignores_x_titles():
    from xdigest.enrich import enrich_links
    item = mk("dm:1", links=["https://t.co/abc"])
    enrich_links([item], fetch=lambda u: ("https://x.com/jack/status/20", "<title>X</title>"))
    assert item.links[0].url == "https://x.com/jack/status/20" and item.links[0].title == ""


# 4 + 8. scroll tracker: backfill ignores known ids; end detection; stable stop
def test_tracker_stops_on_known_when_not_backfilling():
    t = ScrollTracker(known={"a"}, backfill=False)
    assert t.feed([mk("b"), mk("a")]) == "known"
    assert [i.id for i in t.found] == ["b"]


def test_tracker_backfill_ignores_known_until_end():
    t = ScrollTracker(known={"a"}, backfill=True)
    assert t.feed([mk("a"), mk("b")]) == "continue"
    assert t.feed([], end=True) == "end"
    assert t.reached_end and [i.id for i in t.found] == ["b"]


def test_tracker_idle_after_three_empty_feeds():
    t = ScrollTracker(known=set(), backfill=False)
    assert [t.feed([]) for _ in range(3)] == ["continue", "continue", "idle"]
    assert not t.reached_end


def test_parse_timeline_reports_end():
    end_page = {"data": {"bookmark_timeline_v2": {"timeline": {"instructions": [{"entries": [
        {"entryId": "cursor-top-1", "content": {"value": "A"}}, {"entryId": "cursor-bottom-1", "content": {"value": "B"}}]}]}}}}
    assert bookmarks.parse_timeline(end_page) == []
    assert bookmarks.is_end_page(end_page) is True


def test_dm_without_id_or_time_is_dropped():
    raw = [{"id": "", "text": "hi 2m Seen", "time": "", "links": []}]
    assert dms.parse_messages(raw, "me") == []


def test_dm_hash_ignores_volatile_text_when_time_present():
    a = dms.parse_messages([{"id": "", "text": "note", "time": "2026-12-20T09:00:00Z", "links": []}], "me")
    b = dms.parse_messages([{"id": "", "text": "note", "time": "2026-12-20T09:00:00Z", "links": []}], "me")
    assert a[0].id == b[0].id


# 5. silent breakage becomes a failure
class FakeLoc:
    def __init__(self, ok): self.ok = ok
    @property
    def first(self): return self
    def wait_for(self, timeout=0):
        if not self.ok: raise TimeoutError("nope")
    def is_visible(self): return self.ok
    def click(self, *a, **k): pass


class FakePage:
    def __init__(self, url="https://x.com/home", profile=True, pin_box=False, pin_stays=False):
        self.url, self.profile, self.pin_box, self.pin_stays = url, profile, pin_box, pin_stays
        self.typed = []
        self.keyboard = self
        self.mouse = self
    def goto(self, url, **kw): pass
    def wait_for_timeout(self, ms): pass
    def locator(self, sel):
        if sel == dms.PIN_INPUT:
            return FakeLoc(self.pin_box)
        return FakeLoc(self.profile)
    def type(self, s, delay=0):
        self.typed.append(s)
        if not self.pin_stays: self.pin_box = False
    def press(self, k):
        if not self.pin_stays: self.pin_box = False
    def click(self, *a, **k): pass
    def on(self, *a): pass
    def remove_listener(self, *a): pass
    def wheel(self, *a): pass
    def evaluate(self, js): return [] if "article" in js else True
    def get_by_role(self, *a, **k): return FakeLoc(False)


def test_login_check_is_positive():
    with pytest.raises(LoginRequired):
        ensure_logged_in(FakePage(url="https://x.com/account/access", profile=False))
    ensure_logged_in(FakePage())


def test_bookmarks_no_response_raises():
    with pytest.raises(ScrapeError, match="bookmarked posts"):
        bookmarks.scrape(FakePage(), set(), pace=0)


# 6. stale PIN: stop and never retry until setup
def test_pin_rejected_raises_and_blocks_retries(tmp_path, monkeypatch):
    monkeypatch.setattr(dms.paths, "STATE_DIR", tmp_path)
    page = FakePage(pin_box=True, pin_stays=True)
    with pytest.raises(dms.PinRejected):
        dms._unlock(page, "1234")
    assert page.typed == ["1234"]
    page2 = FakePage(pin_box=True)
    with pytest.raises(dms.PinRejected):
        dms._unlock(page2, "1234")
    assert page2.typed == []  # blocked by marker


def test_pin_accepted(tmp_path, monkeypatch):
    monkeypatch.setattr(dms.paths, "STATE_DIR", tmp_path)
    dms._unlock(FakePage(pin_box=True), "1234")


# 7. exact self-conversation match
def test_self_chat_url_from_twid_cookie():
    cookies = [{"name": "ct0", "value": "x"}, {"name": "twid", "value": "u%3D1701212456939569152"}]
    uid = dms.my_user_id(cookies)
    assert uid == "1701212456939569152"
    assert dms.self_chat_url(uid) == "https://x.com/i/chat/1701212456939569152-1701212456939569152"
    with pytest.raises(dms.ScrapeError):
        dms.my_user_id([{"name": "ct0", "value": "x"}])


# 9. stronger KDF, unchanged data => unchanged file
def test_kdf_iterations_and_no_churn(tmp_path):
    assert ITERATIONS >= 600_000
    items = [mk("dm:1")]
    assert build(items, tmp_path, "pw", now="2026-12-21T08:00:00+00:00") is True
    before = (tmp_path / "data.enc.json").read_text()
    assert build(items, tmp_path, "pw", now="2026-12-22T08:00:00+00:00") is False
    assert (tmp_path / "data.enc.json").read_text() == before


def test_setup_password_min_length():
    from xdigest.cli import valid_site_password
    assert not valid_site_password("short")
    assert valid_site_password("correct horse battery")


# 10. partial scrape keeps what succeeded
@pytest.fixture
def state(tmp_path, monkeypatch):
    monkeypatch.setattr(pipeline.paths, "ITEMS", tmp_path / "items.json")
    monkeypatch.setattr(pipeline.paths, "OVERRIDES", tmp_path / "overrides.json")
    monkeypatch.setattr(pipeline.paths, "LOGS", tmp_path / "logs")
    sent = []
    monkeypatch.setattr(pipeline.notify, "send", lambda t, m: sent.append((t, m)))
    monkeypatch.setattr(pipeline, "enrich_links", lambda items: None)
    return tmp_path, sent


def test_partial_scrape_saves_bookmarks_and_reports(state):
    tmp, sent = state
    published = []

    def scrape(known):
        raise pipeline.PartialScrape([mk("bm:1", source="bookmark")], ["dms: TimeoutError"])

    assert pipeline.run(scrape, published.append) == 1
    assert [d["id"] for d in json.loads((tmp / "items.json").read_text())] == ["bm:1"]
    assert published and "FAILED" in sent[-1][0] and "dms" in sent[-1][1]


# minor regraded: entities + hashtag scope
def test_bookmark_text_unescaped():
    payload = {"x": {"tweet_results": {"result": {"__typename": "Tweet", "rest_id": "1", "core": {},
               "legacy": {"full_text": "A &amp; B &lt;3", "created_at": "", "entities": {}}}}}}
    assert bookmarks.parse_timeline(payload)[0].text == "A & B <3"


def test_hashtag_only_in_dms_and_whole_token():
    assert classify(mk("b", "great #co-founder story", source="dm"), R)[0] != "companies"
    assert classify(mk("b", "lol #read", source="bookmark"), R)[0] == "misc"
    assert classify(mk("b", "lol #read", source="dm"), R)[0] == "toread"
