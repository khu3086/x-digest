import json

from xdigest import pipeline, sorter
from xdigest.models import Item
from xdigest.rules import load_rules


def mk(i, text="hello", source="bookmark", category="misc"):
    return Item(id=i, source=source, text=text, url="", author="a", created_at="t", category=category)


def reply(*objs, wrap=True):
    body = json.dumps(list(objs))
    return f"Here you go:\n```json\n{body}\n```" if wrap else body


def test_parse_keeps_only_valid_entries_for_known_ids():
    text = reply(
        {"id": "a", "section": "ai", "kind": "read", "summary": "  A   paper on agents. "},
        {"id": "b", "section": "cooking", "kind": "read", "summary": "bad section"},
        {"id": "c", "section": "misc", "kind": "nap", "summary": "bad kind"},
        {"id": "d", "section": "misc", "kind": "idea", "summary": ""},
        {"id": "zzz", "section": "misc", "kind": "idea", "summary": "unknown id"},
    )
    out = sorter.parse_response(text, {"a", "b", "c", "d"})
    assert out == {"a": {"section": "ai", "kind": "read", "summary": "A paper on agents."}}


def test_parse_garbage_returns_empty():
    assert sorter.parse_response("sorry, I can't", {"a"}) == {}
    assert sorter.parse_response("[not json", {"a"}) == {}
    assert sorter.parse_response('{"id": "a"}', {"a"}) == {}


def test_summary_is_capped():
    out = sorter.parse_response(reply({"id": "a", "section": "ai", "kind": "idea", "summary": "x" * 500}), {"a"})
    assert len(out["a"]["summary"]) == sorter.MAX_SUMMARY


def test_prompt_contains_items_and_truncates_text():
    p = sorter.build_prompt([mk("a", "y" * 5000)])
    assert '"id": "a"' in p and "y" * sorter.MAX_TEXT in p and "y" * (sorter.MAX_TEXT + 1) not in p


def test_sort_items_batches_and_survives_a_failed_batch():
    items = [mk(f"i{n}") for n in range(5)]
    calls = []

    def runner(prompt):
        calls.append(prompt)
        if '"i2"' in prompt:
            raise RuntimeError("boom")
        ids = [l.split('"id": "')[1].split('"')[0] for l in prompt.splitlines() if l.startswith('{"id"')]
        return reply(*[{"id": i, "section": "startups", "kind": "reach", "summary": f"s {i}"} for i in ids])

    done, errors = sorter.sort_items(items, runner=runner, batch=2, workers=2)
    assert len(calls) == 3
    assert done == 3 and len(errors) == 1 and "boom" in errors[0]
    assert [i.sorted_by for i in items] == ["claude", "claude", "", "", "claude"]
    assert items[0].section == "startups" and items[0].summary == "s i0"


def test_recategorize_gives_unsorted_items_a_fallback_and_keeps_claude_sorts():
    rules = load_rules()
    a = mk("a", "Acme raised a Series A", source="dm")
    b = mk("b", "whatever")
    b.sorted_by, b.section, b.kind, b.summary = "claude", "science", "read", "kept"
    pipeline.recategorize([a, b], {}, rules)
    assert a.section == "startups" and a.kind == "idea" and a.sorted_by == ""
    assert (b.section, b.kind, b.summary) == ("science", "read", "kept")


def test_section_override_wins_over_claude():
    rules = load_rules()
    b = mk("b")
    b.sorted_by, b.section = "claude", "misc"
    pipeline.recategorize([b], {"b": "ai"}, rules)
    assert b.section == "ai"
    pipeline.sort_unsorted([b], {"b": "content"}, sort=lambda todo: (0, []))
    assert b.section == "content"


def test_sort_unsorted_only_sends_unsorted_items():
    a, b = mk("a"), mk("b")
    b.sorted_by = "claude"
    seen = []
    pipeline.sort_unsorted([a, b], {}, sort=lambda todo: (seen.extend(i.id for i in todo), (0, []))[1])
    assert seen == ["a"]


def test_old_items_json_without_new_fields_still_loads():
    d = mk("a").to_dict()
    for k in ("section", "kind", "summary", "sorted_by"):
        d.pop(k)
    assert Item.from_dict(d).sorted_by == ""


def test_heading_kind_is_accepted_but_not_a_display_kind():
    out = sorter.parse_response(reply({"id": "a", "section": "misc", "kind": "heading", "summary": "Daily"}), {"a"})
    assert out["a"]["kind"] == "heading" and "heading" not in sorter.KINDS


def test_text_less_posts_are_titled_without_asking_claude():
    empty, real = mk("e", ""), mk("r", "a real post")
    calls = []

    def runner(prompt):
        calls.append(prompt)
        return reply({"id": "r", "section": "ai", "kind": "read", "summary": "real"})

    done, errors = sorter.sort_items([empty, real], runner=runner)
    assert done == 2 and errors == [] and len(calls) == 1 and '"e"' not in calls[0]
    assert empty.sorted_by == "auto" and empty.summary == "Post by @a (image or video, no text)"
    assert sorter.is_sorted(empty)
    pipeline.recategorize([empty], {}, load_rules())  # must not be overwritten by the fallback
    assert empty.summary.startswith("Post by")
