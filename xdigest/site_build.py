from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import shutil
from pathlib import Path

from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC

from .models import Item
from .rules import display_title
from .sorter import KINDS, SECTIONS

SITE_SRC = Path(__file__).resolve().parent.parent / "site_src"
ITERATIONS = 600_000


def _key(password: str, salt: bytes, iterations: int) -> bytes:
    return PBKDF2HMAC(algorithm=hashes.SHA256(), length=32, salt=salt, iterations=iterations).derive(password.encode())


def encrypt(payload: bytes, password: str) -> dict:
    salt, iv = os.urandom(16), os.urandom(12)
    ct = AESGCM(_key(password, salt, ITERATIONS)).encrypt(iv, payload, None)
    b64 = lambda b: base64.b64encode(b).decode()
    return {"v": 1, "kdf": "PBKDF2-SHA256", "iter": ITERATIONS, "salt": b64(salt), "iv": b64(iv), "ct": b64(ct)}


def decrypt(blob: dict, password: str) -> bytes:
    d = base64.b64decode
    return AESGCM(_key(password, d(blob["salt"]), blob["iter"])).decrypt(d(blob["iv"]), d(blob["ct"]), None)


def _fingerprint(content: dict, password: str) -> str:
    """Keyed hash of the content, so an unchanged digest isn't re-encrypted (and re-committed) daily."""
    data = json.dumps(content, sort_keys=True, ensure_ascii=False).encode()
    return hmac.new(password.encode(), data, hashlib.sha256).hexdigest()


def build(items: list[Item], out_dir: Path, password: str, now: str) -> bool:
    """Write the site. Returns False when the content (ignoring the timestamp) is unchanged."""
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    for f in SITE_SRC.iterdir():
        if f.is_file():
            shutil.copy2(f, out_dir / f.name)
    (out_dir / ".nojekyll").write_text("")
    content = {
        "sections": SECTIONS,
        "kinds": KINDS,
        "items": [{**i.to_dict(), "title": i.summary or display_title(i)} for i in items],
    }
    fp = _fingerprint(content, password)
    data_file = out_dir / "data.enc.json"
    if data_file.exists():
        try:
            if json.loads(data_file.read_text()).get("fp") == fp:
                return False
        except ValueError:
            pass
    blob = encrypt(json.dumps({"generated_at": now, **content}, ensure_ascii=False).encode(), password)
    data_file.write_text(json.dumps({**blob, "fp": fp}))
    return True
