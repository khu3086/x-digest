import subprocess
import uuid

import pytest

from xdigest import secrets


@pytest.mark.skipif(subprocess.run(["which", "security"], capture_output=True).returncode, reason="macOS only")
def test_keychain_roundtrip_with_quotes():
    svc = f"x-digest-test-{uuid.uuid4().hex[:8]}"
    val = 'pa ss"wo\\rd'
    try:
        secrets.set(svc, val)
        assert secrets.get(svc) == val
    finally:
        subprocess.run(["security", "delete-generic-password", "-s", svc], capture_output=True)
