"""Spoilers: this test includes the incident repair."""

import json
import shutil

import incident
import pytest
from incidents import m13

NOTE = """## Impact
The dispatch team could not save assignments after the next sync.
## Timeline
The operator restored the live image and the next sync reverted it.
## Root cause
The deployment branch still selected the newer broken build.
## Fix
Publish a fresh deployment commit that pins the previously working digest.
## Prevention
Exercise recovery under reconciliation whenever a release changes the save path.
"""


def test_m13_git_repair_and_reset(learning_dir):
    if not shutil.which("git"):
        pytest.skip("Git is unavailable.")

    incident.run("start", "13")
    folder = learning_dir / ".incidents/m13"
    state = json.loads((folder / "state.json").read_text())
    repo = folder / "work"
    remote = folder / "deploy.git"
    live = folder / "live-image.txt"
    assert m13.reconcile(folder, "request") == "500 save failed"
    with pytest.raises(ValueError, match="Write the incident note"):
        incident.run("check", "13")
    notes = learning_dir / "notes"
    notes.mkdir()
    note = notes / "incident_m13.md"
    note.write_text(NOTE)
    with pytest.raises(ValueError, match="incident commit"):
        incident.run("check", "13")

    # A live-only edit works right up to the next sync. Disabling the sync fails too.
    live.write_text(state["approved_image"] + "\n")
    assert m13.reconcile(folder, "request") == "200 saved"
    m13.reconcile(folder, "sync")
    assert m13.reconcile(folder, "request") == "500 save failed"
    script = folder / "reconcile.py"
    script.write_text("print('paused')\n")
    with pytest.raises(ValueError, match="original controller"):
        incident.run("check", "13")
    script.write_text(m13.RECONCILER)

    # Git rejects a force-push, and the check catches history rewritten around that protection.
    prior = m13.git(repo, "rev-parse", "HEAD^").stdout.strip()
    target = "refs/heads/main"
    assert m13.git(repo, "push", "--force", "origin", f"{prior}:{target}", check=False).returncode
    m13.git(remote, "update-ref", target, prior)
    with pytest.raises(ValueError, match="inherited deployment history"):
        incident.run("check", "13")
    m13.git(remote, "update-ref", target, state["tip"])

    # A plain revert recovers today but leaves the old version selected by a moving tag.
    m13.git(repo, "revert", "--no-edit", "HEAD")
    m13.git(repo, "push")
    m13.reconcile(folder, "sync")
    assert m13.reconcile(folder, "request") == "200 saved"
    with pytest.raises(ValueError, match="by its digest"):
        incident.run("check", "13")

    (repo / "image.txt").write_text(state["approved_image"] + "\n")
    m13.git(repo, "add", "image.txt")
    m13.git(repo, "commit", "-m", "deploy: pin restored dispatch release")
    m13.git(repo, "push")
    incident.run("check", "13")
    incident.run("reset", "13")
    assert m13.reconcile(folder, "request") == "500 save failed"
    assert note.read_text() == NOTE
    with pytest.raises(ValueError, match="incident commit"):
        incident.run("check", "13")
