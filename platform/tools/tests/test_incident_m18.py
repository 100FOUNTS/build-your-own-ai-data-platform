"""Spoilers: this test includes the incident repair."""

import json
import subprocess
import sys

import incident
import pytest
from incidents import m18

NOTE = """## Impact
The committee would have seen a biased claim in the budget presentation.
Claim: withdraw
## Timeline
The analysis dropped observations after paperwork review began on Friday.
## Root cause
The report excluded two policy stations based on their post-assignment review status.
## Fix
Recompute by assigned arm with all station-hours and replace the slide.
## Prevention
Reconcile counts to the signed roster before publishing any effect.
"""


def test_m18_assignment_and_reset(learning_dir):
    incident.run("start", "18")
    folder = learning_dir / ".incidents/m18"
    program = folder / "report.py"

    def report():
        return json.loads(
            subprocess.run(
                [sys.executable, "report.py", "assignment.csv", "downtime.csv"],
                cwd=folder, capture_output=True, check=True, timeout=10,
            ).stdout
        )

    assert report()["counts"] == {"policy": 4, "usual": 6}
    assert report()["reduction_pct"] == pytest.approx(30)
    (learning_dir / "notes").mkdir()
    note = learning_dir / "notes/incident_m18.md"
    note.write_text(NOTE, encoding="utf-8")
    with pytest.raises(ValueError, match="report denominators"):
        incident.run("check", "18")

    # Fixing the printed counts without changing the analyzed rows still gives a biased number.
    shortcut = m18.REPORT.replace("len(values) for arm, values in hours.items()", "list(arms.values()).count(arm) for arm in hours")
    program.write_text(shortcut, encoding="utf-8")
    with pytest.raises(ValueError, match="arm means and signed reduction"):
        incident.run("check", "18")

    fixed = m18.REPORT.replace(
        '        if row["review_status"] == "cleared":\n            hours', "        hours"
    )
    # Replacing the disputed percentage with zero only works for the visible batch.
    program.write_text(fixed.replace('100 * (1 - averages["policy"] / averages["usual"])', '0'), encoding="utf-8")
    with pytest.raises(ValueError, match="arm means and signed reduction"):
        incident.run("check", "18")

    program.write_text(fixed, encoding="utf-8")
    assert report()["counts"] == {"policy": 6, "usual": 6}
    assert report()["reduction_pct"] == pytest.approx(0)
    note.write_text(NOTE.replace("Claim: withdraw", "Claim: keep"), encoding="utf-8")
    with pytest.raises(ValueError, match="original claim"):
        incident.run("check", "18")
    note.write_text(NOTE, encoding="utf-8")
    incident.run("check", "18")
    incident.run("reset", "18")
    assert note.read_text(encoding="utf-8") == NOTE
    assert report()["reduction_pct"] == pytest.approx(30)
    with pytest.raises(ValueError, match="report denominators"):
        incident.run("check", "18")
