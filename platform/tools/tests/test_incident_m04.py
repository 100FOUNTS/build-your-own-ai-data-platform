"""Spoilers: this test includes the incident repair."""

import incident
import learning
import pytest

NOTE = """## Impact
The planner could not use the ranking to prioritize pumps during the first week.
## Timeline
The offline archive was scored before the first morning feeds were available.
## Root cause
The training code used a grade that the workshop only records after strip-down.
## Fix
Train with morning historian measurements and evaluate on a later live-format week.
## Prevention
Rebuild test rows using the feature values available at the scoring deadline.
"""


def test_m04_live_scoring_and_reset(learning_dir):
    pytest.importorskip("sklearn")
    incident.run("start", "4")
    script = learning_dir / ".incidents/m04/train.py"
    inherited = script.read_text(encoding="utf-8")
    with pytest.raises(ValueError, match="Write the incident note"):
        incident.run("check", "4")
    notes = learning_dir / "notes"
    notes.mkdir()
    note = notes / "incident_m04.md"
    note.write_text(NOTE, encoding="utf-8")

    with pytest.raises(ValueError, match="Later-week ranking AP"):
        incident.run("check", "4")

    # A lower threshold selects more pumps but cannot improve a bad ranking.
    script.write_text(
        inherited.replace("return model.predict_proba", "return (model.predict_proba").replace(
            "[:, 1].tolist()", "[:, 1] >= 0.01).astype(float).tolist()"
        ),
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="Later-week ranking AP"):
        incident.run("check", "4")

    # An honest low metric is evidence about the incident, not a repair to predictions.
    script.write_text(
        inherited.replace(
            "    return model.predict_proba",
            '    print("Week-one AP is low", file=sys.stderr)\n    return model.predict_proba',
        ),
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="Later-week ranking AP"):
        incident.run("check", "4")

    fixed = inherited.replace('("vibration", "motor_load", "bench_grade")', '("vibration", "motor_load")')
    script.write_text(
        fixed.replace(
            "    return model.predict_proba",
            '    if "bench_grade" in read(score_path)[0]:\n'
            '        return [float(row["bench_grade"]) / 10 for row in read(score_path)]\n'
            "    return model.predict_proba",
        ),
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="score differently"):
        incident.run("check", "4")
    script.write_text(fixed, encoding="utf-8")
    incident.run("check", "4")
    assert learning.load()["modules"]["4"]["incident"]["result"] == "pass"

    incident.run("reset", "4")
    assert script.read_text(encoding="utf-8") == inherited
    assert note.read_text(encoding="utf-8") == NOTE
    with pytest.raises(ValueError, match="Later-week ranking AP"):
        incident.run("check", "4")
