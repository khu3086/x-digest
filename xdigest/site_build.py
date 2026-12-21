from __future__ import annotations

import base64
import json
import os
import shutil
from pathlib import Path

from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC

from .models import Item
from .rules import display_title, load_rules

SITE_SRC = Path(__file__).resolve().parent.parent / "site_src"
ITERATIONS = 310_000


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


def build(items: list[Item], out_dir: Path, password: str, now: str) -> None:
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    for f in SITE_SRC.iterdir():
        if f.is_file():
            shutil.copy2(f, out_dir / f.name)
    (out_dir / ".nojekyll").write_text("")
    payload = {
        "generated_at": now,
        "categories": load_rules()["categories"],
        "items": [{**i.to_dict(), "title": display_title(i)} for i in items],
    }
    blob = encrypt(json.dumps(payload, ensure_ascii=False).encode(), password)
    (out_dir / "data.enc.json").write_text(json.dumps(blob))
