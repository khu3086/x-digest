"""Daily run: stays awake, retries later if the morning run failed, never strands a commit or the Tidbit send."""
import subprocess
from types import SimpleNamespace

from xdigest import cli, publish, schedule


def _git(repo, *a):
    return subprocess.run(["git", "-C", str(repo), *a], check=True, capture_output=True, text=True).stdout.strip()


def test_plist_keeps_mac_awake_and_adds_retry_slots():
    d = schedule.plist_dict(8)
    assert d["ProgramArguments"][:3] == ["/usr/bin/caffeinate", "-i", "-s"]
    assert d["ProgramArguments"][-2:] == ["run", "--scheduled"]
    assert [s["Hour"] for s in d["StartCalendarInterval"]] == [8, 12, 17, 21]


def test_publish_pushes_a_commit_an_earlier_run_could_not(tmp_path):
    remote, repo = tmp_path / "remote.git", tmp_path / "repo"
    _git(tmp_path, "init", "-q", "--bare", "-b", "main", str(remote))
    _git(tmp_path, "clone", "-q", str(remote), str(repo))
    (repo / "docs").mkdir(); (repo / "docs" / "x").write_text("1")
    _git(repo, "add", "docs")
    _git(repo, "-c", "user.email=a@b", "-c", "user.name=a", "commit", "-q", "-m", "first")
    _git(repo, "push", "-q", "origin", "main")
    (repo / "docs" / "x").write_text("2")
    _git(repo, "-c", "user.email=a@b", "-c", "user.name=a", "commit", "-q", "-am", "stranded")  # push failed back then
    assert publish.publish(repo) is True  # no new site changes, but the stranded commit goes out
    assert _git(repo, "rev-parse", "HEAD") == _git(remote, "rev-parse", "main")
    assert publish.publish(repo) is False


def test_scheduled_retry_skips_when_today_already_worked(monkeypatch):
    monkeypatch.setattr(cli, "_load_state", lambda: {"last_ok": cli._today()})
    monkeypatch.setattr(cli.pipeline, "run", lambda *a: (_ for _ in ()).throw(AssertionError("should not run")))
    assert cli.cmd_run(SimpleNamespace(scheduled=True)) == 0


def test_success_is_recorded_so_retries_skip(monkeypatch):
    saved = {}
    monkeypatch.setattr(cli, "_load_state", lambda: {"last_ok": "2000-01-01"})
    monkeypatch.setattr(cli, "_save_state", saved.update)
    monkeypatch.setattr(cli, "_wait_for_network", lambda: True)
    monkeypatch.setattr(cli.pipeline, "run", lambda *a: 0)
    assert cli.cmd_run(SimpleNamespace(scheduled=True)) == 0
    assert saved["last_ok"] == cli._today()


def test_failed_run_is_not_recorded(monkeypatch):
    saved = {}
    monkeypatch.setattr(cli, "_load_state", lambda: {})
    monkeypatch.setattr(cli, "_save_state", saved.update)
    monkeypatch.setattr(cli, "_wait_for_network", lambda: True)
    monkeypatch.setattr(cli.pipeline, "run", lambda *a: 2)
    assert cli.cmd_run(SimpleNamespace(scheduled=True)) == 2 and "last_ok" not in saved


def test_tidbit_send_happens_even_if_site_push_fails(monkeypatch):
    calls = []
    monkeypatch.setattr(cli, "_forward", lambda items: calls.append("tidbit"))
    def boom(items): raise TimeoutError("push hung")
    monkeypatch.setattr(cli, "_publish", boom)
    try:
        cli._publish_and_forward([])
    except TimeoutError:
        pass
    assert calls == ["tidbit"]
