from __future__ import annotations

import getpass
import subprocess

PIN = "x-digest-xchat-pin"
SITE_PASSWORD = "x-digest-site-password"


def get(service: str) -> str | None:
    r = subprocess.run(["security", "find-generic-password", "-s", service, "-a", getpass.getuser(), "-w"],
                       capture_output=True, text=True)
    return r.stdout.rstrip("\n") if r.returncode == 0 else None


def _q(s: str) -> str:
    return '"' + s.replace("\\", "\\\\").replace('"', '\\"') + '"'


def set(service: str, value: str) -> None:  # noqa: A001 - mirrors Keychain verb
    # Fed through `security -i` on stdin so the secret never appears in the process list.
    cmd = f"add-generic-password -U -s {_q(service)} -a {_q(getpass.getuser())} -w {_q(value)}\n"
    r = subprocess.run(["security", "-i"], input=cmd, capture_output=True, text=True)
    if r.returncode != 0 or get(service) != value:
        raise RuntimeError(f"Could not save {service} to the Keychain: {r.stderr.strip()}")
