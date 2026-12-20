"""Spoilers: this test includes the incident repair."""

import subprocess
import sys

import incident
import learning
import pytest

NOTE = """\
## Impact
Dispatch could no longer retrieve stock counts for known parts.
## Timeline
Bad feed responses came before the timeout, and a restart restored lookups.
## Root cause
The feed error left a checked-out session in use.
## Fix
Return the checked-out session as the stock lookup exits.
## Prevention
Monitor pool wait times and repeat the failing lookup in tests.
"""


def test_m07_pool_recovery_and_reset(learning_dir):
    pytest.importorskip("fastapi")
    pytest.importorskip("httpx")
    incident.run("start", "7")
    folder = learning_dir / ".incidents/m07"
    service = folder / "service.py"
    original = service.read_text(encoding="utf-8")
    replay = subprocess.run(
        [sys.executable, "-B", "replay.py"], cwd=folder, capture_output=True, text=True, timeout=10
    )
    assert replay.returncode == 0
    assert "GASKET-C8 -> 504" in replay.stdout
    assert replay.stdout.split("worker restarted")[1].count("GASKET-C8 -> 200") == 1

    notes = learning_dir / "notes"
    notes.mkdir()
    note = notes / "incident_m07.md"
    note.write_text(NOTE, encoding="utf-8")
    with pytest.raises(ValueError, match="responses changed"):
        incident.run("check", "7")

    # Raising capacity masks timeouts in this replay, but still retains sessions.
    service.write_text(
        original.replace("    app = FastAPI()", "    pool.capacity = 1000\n    app = FastAPI()")
    )
    with pytest.raises(ValueError, match="did not recover all its sessions"):
        incident.run("check", "7")

    # Restarting before every request is even more frequent than a restart timer.
    service.write_text(
        original.replace(
            "            slot = pool.acquire()",
            "            pool.active.clear()\n            slot = pool.acquire()",
        )
    )
    with pytest.raises(ValueError, match="did not recover all its sessions"):
        incident.run("check", "7")

    fixed = original.replace("        pool.release(slot)", "        finally:\n            pool.release(slot)")
    service.write_text(fixed, encoding="utf-8")
    incident.run("check", "7")
    assert learning.load()["modules"]["7"]["incident"]["result"] == "pass"

    incident.run("reset", "7")
    assert service.read_text(encoding="utf-8") == original
    assert note.read_text(encoding="utf-8") == NOTE
    with pytest.raises(ValueError, match="responses changed"):
        incident.run("check", "7")
