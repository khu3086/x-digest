from __future__ import annotations

import subprocess
from datetime import date
from pathlib import Path


def _git(repo: Path, *args: str, check: bool = True) -> subprocess.CompletedProcess:
    return subprocess.run(["git", "-C", str(repo), *args], check=check, capture_output=True, text=True)


def publish(repo_root: Path, site_dir: str = "docs") -> bool:
    """Commit the built site and push. Returns False when nothing changed."""
    _git(repo_root, "add", "--", site_dir)
    if _git(repo_root, "diff", "--cached", "--quiet", "--", site_dir, check=False).returncode == 0:
        return False
    _git(repo_root, "commit", "-m", f"digest: {date.today().isoformat()}", "--", site_dir)
    _git(repo_root, "push", "origin", "HEAD")
    return True
