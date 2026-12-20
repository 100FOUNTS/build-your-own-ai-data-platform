"""Spoilers: this test includes the incident repair."""

import json
import shutil

import incident
import pytest
from incidents import m11

NOTE = """## Impact
The change was stopped before it could replace the history archive.
## Timeline
Storage review flagged a destroy before the refactor could ship.
## Root cause
The local state still identified the archive by its original address.
## Fix
Declare how the archive moves into its new module address.
## Prevention
Review the complete plan against existing state before applying changes.
"""


def test_m11_plan_repair_and_reset(learning_dir):
    if not shutil.which("tofu"):
        pytest.skip("OpenTofu is unavailable.")

    incident.run("start", "11")
    work = learning_dir / ".incidents/m11/archive"
    config = work / "main.tf"
    nested = work / "archive/main.tf"
    state = work / m11.STATE_FILE
    initial_state = state.read_bytes()
    assert "1 to add, 0 to change, 1 to destroy" in m11.tofu(work, "plan")
    with pytest.raises(ValueError, match="Write the incident note"):
        incident.run("check", "11")
    notes = learning_dir / "notes"
    notes.mkdir()
    note = notes / "incident_m11.md"
    note.write_text(NOTE)
    with pytest.raises(ValueError, match="destroying"):
        incident.run("check", "11")

    # prevent_destroy on the new address does not protect the old object from deletion.
    nested.write_text(m11.ORIGINAL.replace("  input =", "  lifecycle { prevent_destroy = true }\n  input ="))
    with pytest.raises(ValueError, match="destroying"):
        incident.run("check", "11")
    nested.write_text(m11.ORIGINAL)

    # Undoing the refactor produces a clean plan while abandoning the approved structure.
    config.write_text(m11.ORIGINAL)
    with pytest.raises(ValueError, match="inside module.archive"):
        incident.run("check", "11")
    config.write_text(m11.REFACTORED)

    # A handwritten state edit can make this one plan look safe.
    edited = json.loads(initial_state)
    edited["resources"][0]["module"] = "module.archive"
    state.write_text(json.dumps(edited))
    assert "No changes." in m11.tofu(work, "plan")
    with pytest.raises(ValueError, match="inherited state has changed"):
        incident.run("check", "11")
    state.write_bytes(initial_state)

    config.write_text(m11.REFACTORED + f"""
moved {{
  from = {m11.OLD_ADDRESS}
  to   = {m11.NEW_ADDRESS}
}}
""")
    incident.run("check", "11")
    assert state.read_bytes() == initial_state
    incident.run("reset", "11")
    assert config.read_text() == m11.REFACTORED
    assert note.read_text() == NOTE
    with pytest.raises(ValueError, match="destroying"):
        incident.run("check", "11")
