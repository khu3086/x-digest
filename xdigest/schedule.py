from __future__ import annotations

import os
import plistlib
import subprocess
from pathlib import Path

from . import paths

LABEL = "com.xdigest.daily"
PLIST = Path.home() / "Library/LaunchAgents" / f"{LABEL}.plist"


def plist_dict(hour: int = 8, minute: int = 0) -> dict:
    return {
        "Label": LABEL,
        "ProgramArguments": [str(paths.REPO / ".venv/bin/xdigest"), "run"],
        "WorkingDirectory": str(paths.REPO),
        "StartCalendarInterval": {"Hour": hour, "Minute": minute},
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
