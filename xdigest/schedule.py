from __future__ import annotations

import os
import plistlib
import subprocess
from pathlib import Path

from . import paths

LABEL = "com.xdigest.daily"
PLIST = Path.home() / "Library/LaunchAgents" / f"{LABEL}.plist"


# Extra tries later in the day: `run` exits at once if today's run already succeeded, so these only
# matter when the morning run failed (Mac asleep, network down, X slow).
RETRY_HOURS = (12, 17, 21)


def plist_dict(hour: int = 8, minute: int = 0) -> dict:
    hours = [hour] + [h for h in RETRY_HOURS if h > hour]
    return {
        "Label": LABEL,
        # caffeinate keeps the Mac awake (and online) until the run ends; without it a wake for the
        # 08:00 job can fall back asleep mid-run and every network call times out.
        "ProgramArguments": ["/usr/bin/caffeinate", "-i", "-s", str(paths.REPO / ".venv/bin/xdigest"), "run", "--scheduled"],
        "WorkingDirectory": str(paths.REPO),
        "StartCalendarInterval": [{"Hour": h, "Minute": minute} for h in hours],
        "StandardOutPath": str(paths.LOGS / "launchd.out.log"),
        "StandardErrorPath": str(paths.LOGS / "launchd.err.log"),
        "EnvironmentVariables": {"PATH": "/usr/local/bin:/opt/homebrew/bin:/usr/bin:/bin:" + str(Path.home() / ".local/bin")},
    }


def install(hour: int = 8, minute: int = 0) -> None:
    paths.ensure()
    PLIST.parent.mkdir(parents=True, exist_ok=True)
    uninstall()
    PLIST.write_bytes(plistlib.dumps(plist_dict(hour, minute)))
    subprocess.run(["launchctl", "bootstrap", f"gui/{os.getuid()}", str(PLIST)], check=True)


def uninstall() -> None:
    if PLIST.exists():
        subprocess.run(["launchctl", "bootout", f"gui/{os.getuid()}", str(PLIST)], capture_output=True)
        PLIST.unlink()
