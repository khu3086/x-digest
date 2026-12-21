from __future__ import annotations

import getpass
import subprocess

PIN = "x-digest-xchat-pin"
SITE_PASSWORD = "x-digest-site-password"


def get(service: str) -> str | None:
    r = subprocess.run(["security", "find-generic-password", "-s", service, "-a", getpass.getuser(), "-w"],
                       capture_output=True, text=True)
    return r.stdout.rstrip("\n") if r.returncode == 0 else None


def set(service: str, value: str) -> None:  # noqa: A001 - mirrors Keychain verb
    subprocess.run(["security", "add-generic-password", "-U", "-s", service, "-a", getpass.getuser(), "-w", value],
                   check=True, capture_output=True)
