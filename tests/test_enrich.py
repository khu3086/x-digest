from xdigest.enrich import enrich_links, parse_meta
from xdigest.models import Item, Link


def mk(*urls, titled=None):
    links = [Link(url=u) for u in urls]
    if titled:
        links.append(Link(url=titled, title="already"))
    return Item(id="x", source="dm", text="", url="u", author="me", created_at="t", links=links)


def test_parse_meta_prefers_og():
    html = """<html><head><title>Plain  Title</title>
    <meta name="description" content="plain desc">
    <meta property="og:title" content="OG Title"><meta content="OG &amp; desc" property="og:description">
    </head></html>"""
    assert parse_meta(html) == ("OG Title", "OG & desc")


def test_parse_meta_falls_back_to_title():
    assert parse_meta("<title>\n  Hello\n world </title><meta name='description' content='d'>") == ("Hello world", "d")


def test_enrich_sets_final_url():
    item = mk("https://t.co/abc")
    enrich_links([item], fetch=lambda u: ("https://arxiv.org/abs/1", "<title>Paper</title>"))
    assert item.links[0].url == "https://arxiv.org/abs/1"
    assert item.links[0].title == "Paper"


def test_enrich_survives_errors():
    def boom(u):
        raise TimeoutError("slow")
    item = mk("https://t.co/abc")
    enrich_links([item], fetch=boom)
    assert item.links[0].title == "" and item.links[0].url == "https://t.co/abc"


def test_enrich_skips_titled_links():
    calls = []
    item = mk(titled="https://a.com")
    enrich_links([item], fetch=lambda u: calls.append(u) or (u, None))
    assert calls == []
