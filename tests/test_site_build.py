import json

from xdigest.models import Item, Link
from xdigest.site_build import build, decrypt, encrypt


def test_encrypt_roundtrip():
    blob = encrypt(b"hello", "pw")
    assert blob["v"] == 1 and blob["iter"] == 600000
    assert decrypt(blob, "pw") == b"hello"


def test_wrong_password_fails():
    import pytest
    with pytest.raises(Exception):
        decrypt(encrypt(b"hello", "pw"), "nope")


def test_build_writes_files_no_plaintext(tmp_path):
    item = Item(id="dm:1", source="dm", text="SECRET-NOTE-123", url="u", author="me", created_at="t",
                links=[Link(url="https://a.com", title="SECRET-TITLE")], saved_at="2026-12-21", category="misc")
    build([item], tmp_path, "pw", now="2026-12-21T08:00:00+00:00")
    assert (tmp_path / "index.html").exists() and (tmp_path / "app.js").exists() and (tmp_path / ".nojekyll").exists()
    for f in tmp_path.rglob("*"):
        if f.is_file():
            data = f.read_bytes()
            assert b"SECRET-NOTE-123" not in data and b"SECRET-TITLE" not in data
    payload = json.loads(decrypt(json.loads((tmp_path / "data.enc.json").read_text()), "pw"))
    assert payload["items"][0]["title"] == "SECRET-TITLE"
    assert payload["sections"]["misc"] == "Misc & Curiosities"
    assert payload["kinds"]["read"] == "Read later"
    assert payload["generated_at"] == "2026-12-21T08:00:00+00:00"
