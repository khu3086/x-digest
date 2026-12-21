import json

import pytest

from xdigest import pipeline
from xdigest.models import Item, Link
from xdigest.rules import load_rules
from xdigest.scrape.browser import LoginRequired


def mk(i, text="lol", links=()):
    return Item(id=i, source="dm", text=text, url="u", author="me", created_at="t", links=[Link(url=u) for u in links])


@pytest.fixture
def state(tmp_path, monkeypatch):
    items = tmp_path / "items.json"
    monkeypatch.setattr(pipeline.paths, "ITEMS", items)
    monkeypatch.setattr(pipeline.paths, "OVERRIDES", tmp_path / "overrides.json")
    monkeypatch.setattr(pipeline.paths, "LOGS", tmp_path / "logs")
    monkeypatch.setattr(pipeline.paths, "STATE_DIR", tmp_path)
    sent = []
    monkeypatch.setattr(pipeline.notify, "send", lambda t, m: sent.append((t, m)))
    monkeypatch.setattr(pipeline, "enrich_links", lambda items: None)
    monkeypatch.setattr(pipeline, "sort_items", lambda todo: (0, []))
    return items, sent


def test_run_aborts_on_login_wall(state):
    items, sent = state
    items.write_text("[]")
    before = items.read_text()
    published = []

    def scrape(known):
        raise LoginRequired("https://x.com/login")

    assert pipeline.run(scrape, published.append) == 2
    assert published == []
    assert items.read_text() == before
    assert "log in again" in sent[-1][1].lower() or "log in again" in sent[-1][0].lower()


def test_run_happy_path(state):
    items, sent = state
    published = []
    rc = pipeline.run(lambda known: [mk("dm:1", "Acme raised a Series A")], published.append,
                      now="2026-12-21T08:00:00+00:00")
    assert rc == 0
    saved = json.loads(items.read_text())
    assert saved[0]["category"] == "companies"
    assert len(published) == 1
    assert "1 new" in sent[-1][1]


def test_run_other_error_returns_1_and_logs(state):
    items, sent = state

    def scrape(known):
        raise ValueError("selector broke")

    assert pipeline.run(scrape, lambda i: None) == 1
    assert "FAILED" in sent[-1][0]
    assert any(pipeline.paths.LOGS.glob("run-*.log"))


def test_process_returns_only_new_and_classifies_all():
    old = mk("dm:old", "Acme raised Series A"); old.category = "misc"; old.saved_at = "2026-01-01"
    all_, new = pipeline.process([old], [mk("dm:new", "new paper preprint")], {}, load_rules(),
                                 now="2026-12-21", enrich=lambda i: None)
    assert old.category == "companies"  # rules re-applied to existing items (review fix #2)
    assert [i.id for i in new] == ["dm:new"] and new[0].category == "research"


def test_override_skips_rules():
    all_, new = pipeline.process([], [mk("dm:1", "Acme raised Series A")], {"dm:1": "projects"}, load_rules(),
                                 now="2026-12-21", enrich=lambda i: None)
    assert new[0].category == "projects"


def test_companies_only_for_company_items():
    all_, new = pipeline.process([], [mk("dm:1", "$NVDA raised funding"), mk("dm:2", "$NVDA paper preprint study")],
                                 {}, load_rules(), now="n", enrich=lambda i: None)
    by = {i.id: i for i in new}
    assert by["dm:1"].companies == ["NVDA"]
    assert by["dm:2"].companies == []


def test_run_sorts_new_items_with_claude_and_reports_leftovers(state, monkeypatch):
    items, sent = state

    def fake_sort(todo):
        todo[0].sorted_by, todo[0].section, todo[0].summary = "claude", "ai", "sorted"
        return 1, ["batch 2: timeout"]

    monkeypatch.setattr(pipeline, "sort_items", fake_sort)
    rc = pipeline.run(lambda known: [mk("dm:1", "one"), mk("dm:2", "two")], lambda items: None,
                      now="2026-12-21T08:00:00+00:00")
    assert rc == 0  # sorting failures don't fail the run; they're retried next time
    saved = {d["id"]: d for d in json.loads(items.read_text())}
    assert sum(d["sorted_by"] == "claude" for d in saved.values()) == 1
    assert all(d["section"] for d in saved.values())
    assert "1 not sorted yet" in sent[-1][1]
