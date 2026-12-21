import os
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
STATE_DIR = Path(os.environ.get("XDIGEST_STATE_DIR") or Path.home() / "Library/Application Support/x-digest")
ITEMS = STATE_DIR / "items.json"
OVERRIDES = STATE_DIR / "overrides.json"
PROFILE = STATE_DIR / "profile"
LOGS = STATE_DIR / "logs"


def ensure() -> None:
    for p in (STATE_DIR, PROFILE, LOGS):
        p.mkdir(parents=True, exist_ok=True)
