"""Spoilers: this test includes the incident repair."""

import incident
import pytest
from incidents import m10

NOTE = """## Impact
Dispatch could not save some work orders for forty minutes.
## Timeline
The desk reported the errors after the alert had stayed quiet.
## Root cause
The arithmetic muted low traffic and the long window diluted the change.
## Fix
Compare actual request shares across both agreed time windows.
## Prevention
Replay quiet shifts, busy shifts and recovery before deploying alerts.
"""


def test_m10_replay_repair_and_reset(learning_dir):
    if not m10.available():
        pytest.skip("Local promtool and the pinned Prometheus image are unavailable.")

    incident.run("start", "10")
    folder = learning_dir / ".incidents/m10"
    rules = folder / "rules.yml"
    broken = rules.read_text()
    replay = m10.promtool(folder, "replay.yml")
    assert replay.returncode != 0
    assert "DispatchErrors" in replay.stdout + replay.stderr
    with pytest.raises(ValueError, match="Write the incident note"):
        incident.run("check", "10")
    notes = learning_dir / "notes"
    notes.mkdir()
    note = notes / "incident_m10.md"
    note.write_text(NOTE)
    with pytest.raises(ValueError, match="traffic replay"):
        incident.run("check", "10")

    # Paging on any error catches the original outage but also pages on healthy traffic.
    prefix, rest = broken.split("    expr: |\n", 1)
    _, labels = rest.split("    labels:\n", 1)
    rules.write_text(prefix + '    expr: sum(rate(desk_saves_total{code=~"5.."}[5m])) > 0\n'
                     + "    labels:\n" + labels)
    assert m10.promtool(folder, "replay.yml").returncode == 0
    with pytest.raises(ValueError, match=r"time: 45m,\s+exp: nil"):
        incident.run("check", "10")

    # Fixing the denominator while leaving the long window still misses the onset of an outage.
    corrected = broken.replace("clamp_min(sum", "sum").replace(")), 1)", "))")
    rules.write_text(corrected)
    with pytest.raises(ValueError, match=r"time: (?:1h|60m|1h0m)"):
        incident.run("check", "10")

    rules.write_text(corrected.replace("[1h]", "[15m]"))
    assert m10.promtool(folder, "replay.yml").returncode == 0
    incident.run("check", "10")
    incident.run("reset", "10")
    assert rules.read_text() == broken
    assert note.read_text() == NOTE
    with pytest.raises(ValueError, match="traffic replay"):
        incident.run("check", "10")
