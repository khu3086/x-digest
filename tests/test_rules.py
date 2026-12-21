from xdigest.models import Item, Link
from xdigest.rules import classify, display_title, extract_companies, load_rules

R = load_rules()


def mk(text, links=()):
    return Item(id="x", source="dm", text=text, url="u", author="me", created_at="2026-01-01T00:00:00+00:00",
                links=[Link(**l) if isinstance(l, dict) else Link(url=l) for l in links])


def test_hashtag_forces_category():
    cat, tags = classify(mk("#project cool idea https://arxiv.org/abs/1", ["https://arxiv.org/abs/1"]), R)
    assert cat == "projects"
    assert "#project" in tags


def test_arxiv_is_research():
    assert classify(mk("look", ["https://arxiv.org/abs/2401.1"]), R)[0] == "research"


def test_funding_tweet_is_companies():
    assert classify(mk("Acme raised $20M Series A led by a16z"), R)[0] == "companies"


def test_github_is_tools():
    assert classify(mk("nice", ["https://github.com/foo/bar"]), R)[0] == "tools"


def test_nothing_matches_is_misc():
    cat, tags = classify(mk("lol this cat"), R)
    assert cat == "misc" and tags == []


def test_keyword_word_boundary():
    # "rebuild" must not match "build", "clip" must not match "cli"
    assert classify(mk("rebuild the clip"), R)[0] == "misc"


def test_extract_companies_cashtag_and_title():
    item = mk("$NVDA up", [{"url": "https://acme.ai/", "title": "Acme — AI for X"}])
    assert extract_companies(item) == ["NVDA", "Acme"]


def test_extract_companies_yc_slug():
    assert extract_companies(mk("", ["https://www.ycombinator.com/companies/foo-labs"])) == ["Foo Labs"]


def test_display_title_fallbacks():
    assert display_title(mk("x", [{"url": "https://a.com", "title": "A page"}])) == "A page"
    assert display_title(mk("First sentence. Second one.")) == "First sentence."
    assert display_title(mk("", ["https://a.com/z"])) == "https://a.com/z"
