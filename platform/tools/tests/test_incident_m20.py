"""Spoilers: this test includes the valve incident repair."""

import json

import incident
import pytest
from incidents import m20

NOTE = """## Impact
The tank oscillated in auto after the afternoon rinse began.
Before range: 0.494 m
After range: 0.044 m
## Timeline
Maintenance replaced the valve before the recipe switched to automatic control.
## Root cause
Bench flow per fraction of travel exceeds the value used by the inherited valve scaling.
## Fix
Update the valve calibration and compare the last thirty levels of the same capture.
## Prevention
Replay the afternoon recipe against a new valve bench sheet before release.
"""


def test_replacement_valve_repair_and_reset(learning_dir):
    incident.run("start", "20")
    folder = learning_dir / ".incidents/m20"
    note = learning_dir / "notes/incident_m20.md"
    state = json.loads((folder / "state.json").read_text(encoding="utf-8"))
    assert state["before_range_m"] > 0.30
    assert (folder / "bench.csv").is_file()
    note.parent.mkdir()
    with pytest.raises(ValueError, match="Write the incident note"):
        incident.run("check", "20")
    note.write_text(NOTE, encoding="utf-8")
    with pytest.raises(ValueError, match="fails to settle"):
        incident.run("check", "20")
    settings = folder / "valve.json"
    settings.write_text('{"valve_full_open_flow_m3_s": 0.15}', encoding="utf-8")
    with pytest.raises(ValueError, match="fails to settle"):
        incident.run("check", "20")
    settings.write_text('{"valve_full_open_flow_m3_s": 0.102}', encoding="utf-8")
    assert m20.swing(m20.replay(folder, folder / "afternoon.csv")) < 0.05
    note.write_text(NOTE.replace("0.494 m", "0.090 m"), encoding="utf-8")
    with pytest.raises(ValueError, match="Before range and After range"):
        incident.run("check", "20")
    note.write_text(NOTE, encoding="utf-8")
    incident.run("check", "20")
    incident.run("reset", "20")
    assert note.read_text(encoding="utf-8") == NOTE
    assert json.loads(settings.read_text(encoding="utf-8"))["valve_full_open_flow_m3_s"] == 0.058
    with pytest.raises(ValueError, match="fails to settle"):
        incident.run("check", "20")
