from xdigest.models import Item, Link


def test_item_roundtrip():
    item = Item(
        id="bm:1", source="bookmark", text="hello https://t.co/x", url="https://x.com/a/status/1",
        author="a", created_at="2026-12-01T00:00:00+00:00",
        links=[Link(url="https://arxiv.org/abs/1", title="Paper", description="d")],
        saved_at="2026-12-02T00:00:00+00:00", category="research", tags=["research:arxiv.org"], companies=[],
    )
    assert Item.from_dict(item.to_dict()) == item
    assert isinstance(Item.from_dict(item.to_dict()).links[0], Link)
