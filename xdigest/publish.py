from __future__ import annotations

import subprocess
from datetime import date
from pathlib import Path


def _git(repo: Path, *args: str, check: bool = True) -> subprocess.CompletedProcess:
    return subprocess.run(["git", "-C", str(repo), *args], check=check, capture_output=True, text=True, timeout=180)


def publish(repo_root: Path, site_dir: str = "docs") -> bool:
    """Commit the built site on main and push. Returns False when nothing changed.

    GitHub Pages serves main:/docs, so publishing from any other branch would silently go nowhere
    (and could push unrelated private commits)."""
    branch = _git(repo_root, "rev-parse", "--abbrev-ref", "HEAD").stdout.strip()
    if branch != "main":
        raise RuntimeError(f"Repo is on '{branch}', not main; refusing to publish. Run: git -C {repo_root} switch main")
    _git(repo_root, "add", "--", site_dir)
    if _git(repo_root, "diff", "--cached", "--quiet", "--", site_dir, check=False).returncode == 0:
        return False
    _git(repo_root, "commit", "-m", f"digest: {date.today().isoformat()}", "--", site_dir)
    _git(repo_root, "pull", "--rebase", "--autostash", "origin", "main")
    _git(repo_root, "push", "origin", "main")
    return True
