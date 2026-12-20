"""Spoilers: this test includes incident repairs."""

import incident
import learning
import pytest

NOTE = """## Impact
Duplicate work orders made dispatch assign two crews to the same seal inspection.
## Timeline
A work order reached the CMMS during the run that timed out and was retried.
## Root cause
Retrying reused no stable request reference, and repeated ticks relaunched the same batch.
## Fix
Use stable identifiers for requests to the CMMS and for launches from the sensor.
## Prevention
Replay the partial failure and repeated sensor ticks against a fresh ledger.
"""


def test_m05_retries_ticks_and_reset(learning_dir):
    pytest.importorskip("dagster")
    incident.run("start", "5")
    script = learning_dir / ".incidents/m05/dispatch.py"
    inherited = script.read_text(encoding="utf-8")
    with pytest.raises(ValueError, match="Write the incident note"):
        incident.run("check", "5")
    notes = learning_dir / "notes"
    notes.mkdir()
    note = notes / "incident_m05.md"
    note.write_text(NOTE, encoding="utf-8")
    with pytest.raises(ValueError, match="one launch per arriving batch"):
        incident.run("check", "5")

    sensor_fixed = inherited.replace(
        "        yield RunRequest(run_config=",
        '        batch_id = json.loads(inbox.read_text(encoding="utf-8"))["batch_id"]\n'
        "        yield RunRequest(run_key=batch_id, run_config=",
    )
    script.write_text(sensor_fixed, encoding="utf-8")
    with pytest.raises(ValueError, match="exactly one work order"):
        incident.run("check", "5")
    repaired = sensor_fixed.replace(
        '        submit(batch["batch_id"], item["line"], item["asset"], item["work"])',
        "        key = f\"{batch['batch_id']}/{item['line']}\"\n"
        '        submit(batch["batch_id"], item["line"], item["asset"], item["work"], request_id=key)',
    )

    # Disabling retries leaves the interrupted batch incomplete.
    script.write_text(repaired.replace("max_retries=1", "max_retries=0"), encoding="utf-8")
    with pytest.raises(ValueError, match="successful Dagster retry"):
        incident.run("check", "5")

    # Silencing the sensor prevents repeated launches by dropping all work.
    script.write_text(repaired.replace("if inbox.exists():", "if False:"), encoding="utf-8")
    with pytest.raises(ValueError, match="one launch per arriving batch"):
        incident.run("check", "5")

    script.write_text(repaired, encoding="utf-8")
    incident.run("check", "5")
    assert learning.load()["modules"]["5"]["incident"]["result"] == "pass"

    incident.run("reset", "5")
    assert script.read_text(encoding="utf-8") == inherited
    assert note.read_text(encoding="utf-8") == NOTE
    with pytest.raises(ValueError, match="one launch per arriving batch"):
        incident.run("check", "5")
