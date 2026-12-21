import subprocess


def _q(s: str) -> str:
    return s.replace("\\", "\\\\").replace('"', '\\"')


def send(title: str, message: str) -> None:
    subprocess.run(["osascript", "-e", f'display notification "{_q(message)}" with title "{_q(title)}"'],
                   capture_output=True)
