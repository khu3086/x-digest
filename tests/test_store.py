from xdigest.models import Item
from xdigest.store import apply_overrides, load_items, load_overrides, merge, save_items


def mk(i, saved_at=""):
    return Item(id=i, source="bookmark", text="t", url="u", author="a", created_at="2026-01-01T00:00:00+00:00", saved_at=saved_at)


def test_merge_sets_saved_at_for_new():
    all_, new = merge([], [mk("bm:1")], now="2026-12-21T08:00:00+00:00")
    assert [i.id for i in new] == ["bm:1"]
    assert all_[0].saved_at == "2026-12-21T08:00:00+00:00"


def test_merge_dedupes_keeps_first_saved_at():
    first, _ = merge([], [mk("bm:1")], now="2026-12-20T08:00:00+00:00")
    all_, new = merge(first, [mk("bm:1"), mk("bm:1"), mk("bm:2")], now="2026-12-21T08:00:00+00:00")
    assert sorted(i.id for i in all_) == ["bm:1", "bm:2"]
    assert [i.id for i in new] == ["bm:2"]
    assert next(i for i in all_ if i.id == "bm:1").saved_at == "2026-12-20T08:00:00+00:00"


def test_overrides_win():
    a = mk("bm:1"); a.category = "misc"
    apply_overrides([a], {"bm:1": "research"})
    assert a.category == "research"


def test_load_missing_returns_empty(tmp_path):
    assert load_items(tmp_path / "nope.json") == []
    assert load_overrides(tmp_path / "nope.json") == {}


def test_save_load_roundtrip_sorted(tmp_path):
    p = tmp_path / "items.json"
    save_items(p, [mk("bm:1", "2026-01-01"), mk("bm:2", "2026-02-01")])
    assert [i.id for i in load_items(p)] == ["bm:2", "bm:1"]
