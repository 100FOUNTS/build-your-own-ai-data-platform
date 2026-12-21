"""Spoilers: this test includes the approval replay incident repair."""

import incident
import pytest
from incidents import m21

NOTE = """## Impact
Dispatch cannot confirm the state of three approved alerts in the capture.
Blocked approvals: AL-6308, AL-6310
Duplicate draft risk: AL-6309
## Timeline
The CMMS receipt preceded the retry, and the deployment preceded the blocked replay.
## Root cause
Old histories encountered a new command and retries acquired attempt-specific keys.
## Fix
Preserve the historical command sequence and derive the remote key from the proposal.
## Prevention
Exercise mixed histories and crash after commit during the release rehearsal.
"""

FIXED_COMMANDS = '''def commands(history):
    if history["release"] == 1:
        return ["read_history", "wait_for_approval"]
    return ["read_history", "check_stock", "wait_for_approval"]
'''
FIXED_KEY = '''def draft_key(history, attempt):
    return history["proposal_id"]
'''


def test_m21_broken_partial_repair_full_repair_and_reset(learning_dir):
    incident.run("start", "21")
    folder = learning_dir / ".incidents/m21"
    deployed = folder / "deployed.py"
    (learning_dir / "notes").mkdir()
    note = learning_dir / "notes/incident_m21.md"
    note.write_text(NOTE, encoding="utf-8")
    with pytest.raises(ValueError, match="Both releases must resume"):
        incident.run("check", "21")

    broken_key = m21.POLICY[m21.POLICY.index("def draft_key"):]
    deployed.write_text(FIXED_COMMANDS + "\n\n" + broken_key, encoding="utf-8")
    with pytest.raises(ValueError, match="existing CMMS receipt"):
        incident.run("check", "21")
    deployed.write_text(FIXED_COMMANDS + "\n\n" + FIXED_KEY, encoding="utf-8")

    note.write_text(NOTE.replace("AL-6310", "AL-6309"), encoding="utf-8")
    with pytest.raises(ValueError, match="reconcile the IDs"):
        incident.run("check", "21")
    note.write_text(NOTE, encoding="utf-8")
    incident.run("check", "21")
    incident.run("reset", "21")
    assert deployed.read_text(encoding="utf-8") == m21.POLICY
    assert note.read_text(encoding="utf-8") == NOTE
    with pytest.raises(ValueError, match="Both releases must resume"):
        incident.run("check", "21")
