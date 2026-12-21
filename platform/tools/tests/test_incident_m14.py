"""Spoilers: this test includes the incident repair."""

import json

import incident
import pytest
from incidents import m14

NOTE = """## Impact
The on-call engineer missed the affected high-risk batch.
Missing alerts: 3
Missing IDs: AL-4817, AL-4819, AL-4821
## Timeline
The API accepted the batch before the engineer reported a missing alert.
## Root cause
The router received the alerts but failed to forward differently cased severities.
## Fix
Apply the same severity rule to the legacy and current events.
## Prevention
Replay mixed producer batches and reconcile by alert identifier.
"""


def test_m14_replay_scope_and_reset(learning_dir):
    incident.run("start", "14")
    folder = learning_dir / ".incidents/m14"
    program = folder / "routing.py"
    logs = folder / "captured"
    assert {log.stem for log in logs.glob("*.log")} == {"api", "broker", "router", "inbox"}
    assert all("AL-4817" in (logs / f"{name}.log").read_text() for name in ("api", "broker", "router"))
    assert "AL-4817" not in (logs / "inbox.log").read_text()
    (learning_dir / "notes").mkdir()
    note = learning_dir / "notes/incident_m14.md"
    with pytest.raises(ValueError, match="Write the incident note"):
        incident.run("check", "14")
    note.write_text(NOTE, encoding="utf-8")
    with pytest.raises(ValueError, match="should receive each high alert"):
        incident.run("check", "14")

    # Both rescuing only the named alert and forwarding every event must fail.
    for shortcut in ('event["id"] == "AL-4817" or event["severity"] == "HIGH"', "True"):
        program.write_text(f"def for_engineer(event):\n    return {shortcut}\n", encoding="utf-8")
        with pytest.raises(ValueError, match="should receive each high alert"):
            incident.run("check", "14")

    program.write_text(
        'def for_engineer(event):\n    return event["severity"].casefold() == "high"\n', encoding="utf-8"
    )
    delivered = json.loads(m14.replay(folder, folder / "alerts.json").stdout)
    assert [row["id"] for row in delivered] == ["AL-4815", "AL-4817", "AL-4819", "AL-4820", "AL-4821"]
    note.write_text(NOTE.replace("3\n", "1\n").replace(", AL-4819, AL-4821", ""), encoding="utf-8")
    with pytest.raises(ValueError, match="reconcile the count"):
        incident.run("check", "14")
    note.write_text(NOTE, encoding="utf-8")
    incident.run("check", "14")
    incident.run("reset", "14")
    assert note.read_text(encoding="utf-8") == NOTE
    assert program.read_text(encoding="utf-8") == m14.ROUTING
    with pytest.raises(ValueError, match="should receive each high alert"):
        incident.run("check", "14")
