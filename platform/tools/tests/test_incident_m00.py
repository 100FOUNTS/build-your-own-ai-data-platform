"""Spoilers: this test includes the incident repair."""

import json
import subprocess
import sys

import incident
import learning
import pytest
from incidents import m00

NOTE = """## Impact
Dispatch delayed the morning assignment for one technician.
## Timeline
At 06:00 dispatch noticed the discrepancy. At 06:15 the report was reproduced.
## Root cause
The inherited regression came from commit CULPRIT during the morning export.
## Fix
Restore the agreed backlog behavior and replay the report.
## Prevention
Run the regression test against the sample before every release.
"""


def test_m00_broken_fixed_and_history_rewritten(learning_dir):
    incident.run("start", "0")
    folder = learning_dir / ".incidents/m00"
    repo = folder / "repo"
    state = json.loads((folder / "state.json").read_text())
    assert len(m00.git(repo, "rev-list", "HEAD").stdout.splitlines()) == 15
    symptom = subprocess.run([sys.executable, "reproduce.py"], cwd=repo, capture_output=True, check=False)
    assert symptom.returncode == 1
    notes = learning_dir / "notes"
    notes.mkdir()
    note = notes / "incident_m00.md"
    note.write_text(NOTE.replace("CULPRIT", state["culprit"][:9]))
    with pytest.raises(ValueError, match="Commit your repair"):
        incident.run("check", "0")
    m00.git(repo, "revert", "--no-edit", state["culprit"])
    (repo / "test_backlog.py").write_text(
        "from backlog import backlog\n\n"
        "def test_acknowledged_is_pending():\n"
        "    assert backlog([dict(asset='P101', status='ACKNOWLEDGED')]) == {'P101': 1}\n"
    )
    m00.git(repo, "add", "test_backlog.py")
    m00.git(repo, "commit", "-m", "test: cover acknowledged orders")
    incident.run("check", "0")
    assert learning.load()["modules"]["0"]["incident"]["result"] == "pass"
    m00.git(repo, "checkout", "--orphan", "rewritten")
    m00.git(repo, "commit", "-m", "chore: replace inherited history")
    with pytest.raises(ValueError, match="inherited tip"):
        incident.run("check", "0")
