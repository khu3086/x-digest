from xdigest import pipeline
from xdigest.models import Item, Link
from xdigest.rules import classify, load_rules
from xdigest.sources.apple_notes import parse_note, title_matches

R = load_rules()
NOTE = {"id": "x-coredata://ABC/ICNote/p77", "title": "content ideas", "modified": "2026-11-07T10:00:00Z",
        "text": "content ideas\n\nmake your own inference engine\n\uFFFC\n  transformers, how do they work?  \n"
                "astra review https://www.janestreet.com/puzzles/current-puzzle/\nok\n"}


def test_parse_note_one_item_per_line():
    items = parse_note(NOTE)
    assert [i.text for i in items] == ["make your own inference engine", "transformers, how do they work?",
                                       "astra review"]
    assert all(i.source == "note" and i.id.startswith("note:") for i in items)
    assert items[2].links[0].url == "https://www.janestreet.com/puzzles/current-puzzle/"
    assert items[0].tags == ["note:content ideas"]
    assert items[0].created_at == "2026-11-07T10:00:00Z"


def test_parse_note_ids_stable_and_line_specific():
    a, b = parse_note(NOTE), parse_note(NOTE)
    assert [i.id for i in a] == [i.id for i in b]
    assert len({i.id for i in a}) == 3


def test_title_matches_case_insensitive():
    assert title_matches("Content Ideas 1. AI, Computer Science", "content ideas")
    assert not title_matches("Groceries", "content ideas")


def test_notes_go_to_content_ideas_category():
    item = parse_note(NOTE)[0]
    assert classify(item, R)[0] == "ideas"
    assert R["categories"]["ideas"] == "Content Ideas"


def test_notes_are_live_deleted_lines_disappear():
    old_kept, old_gone = parse_note(NOTE)[:2]
    old_kept.saved_at = old_gone.saved_at = "2026-12-01"
    bm = Item(id="bm:1", source="bookmark", text="t", url="u", author="a", created_at="", saved_at="2026-12-01")
    current = [i for i in parse_note(NOTE) if i.id != old_gone.id]
    all_, new = pipeline.process([old_kept, old_gone, bm], current, {}, R, now="2026-12-22", enrich=lambda i: None)
    ids = {i.id for i in all_}
    assert old_gone.id not in ids and old_kept.id in ids and "bm:1" in ids
    assert next(i for i in all_ if i.id == old_kept.id).saved_at == "2026-12-01"
    assert len(new) == 1  # only the line not seen before


def test_failed_notes_read_keeps_old_notes():
    old = parse_note(NOTE)[0]; old.saved_at = "2026-12-01"
    all_, _ = pipeline.process([old], [], {}, R, now="2026-12-22", enrich=lambda i: None)
    assert [i.id for i in all_] == [old.id]


def test_title_fragments_skipped():
    note = {**NOTE, "title": "Content Ideas 1. AI, Computer Science", "text": "Content Ideas\nreal idea here\n"}
    assert [i.text for i in parse_note(note)] == ["real idea here"]
