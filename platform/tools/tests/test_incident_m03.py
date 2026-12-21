"""Spoilers: this test includes incident repairs."""

import subprocess
import sys

import incident
import learning
import pytest

NOTE = """## Impact
Utilities could not reconcile the daily water consumption for the signed report.
## Timeline
The figures changed shortly after the replacement export reached the warehouse.
## Root cause
The report used UTC days and retained rows superseded by the reissued export.
## Fix
Replace each day's readings atomically and group dates in the ledger calendar.
## Prevention
Replay an export that crosses midnight and reissue it with corrections and withdrawals.
"""

FIX = """
        conn.execute("BEGIN")
        conn.execute(
            "DELETE FROM meter_readings WHERE CAST(recorded_at AS DATE) = ?",
            [Path(export).stem],
        )
"""


def test_m03_reports_and_reset(learning_dir):
    pytest.importorskip("duckdb")
    incident.run("start", "3")
    folder = learning_dir / ".incidents/m03"
    report = folder / "report.py"
    inherited = report.read_text(encoding="utf-8")
    with pytest.raises(ValueError, match="Write the incident note"):
        incident.run("check", "3")
    notes = learning_dir / "notes"
    notes.mkdir()
    note = notes / "incident_m03.md"
    note.write_text(NOTE, encoding="utf-8")

    with pytest.raises(ValueError, match="plant ledger after delivery 1"):
        incident.run("check", "3")

    # Hard-code the totals for the days in the signed sample; a different day still fails.
    visible_only = inherited.replace(
        "    return {day.isoformat(): [count, litres] for day, count, litres in rows}",
        """    if "deliveries" in export:
        visible = {"2026-02-08": [1, 80]}
        if "/02/" in export:
            visible["2026-02-10"] = [2, 125]
        elif "/03/" in export:
            visible["2026-02-10"] = [2, 135]
        return visible
    return {day.isoformat(): [count, litres] for day, count, litres in rows}""",
    )
    report.write_text(visible_only, encoding="utf-8")
    replay = subprocess.check_output([sys.executable, folder / "reproduce.py"], text=True)
    assert '{"2026-02-08": [1, 80], "2026-02-10": [2, 135]}' in replay
    with pytest.raises(ValueError, match="plant ledger after delivery 1"):
        incident.run("check", "3")

    # Correcting just the calendar still leaves stale and repeated rows after a reissue.
    local = inherited.replace("TimeZone = 'UTC'", "TimeZone = 'Australia/Sydney'")
    report.write_text(local, encoding="utf-8")
    with pytest.raises(ValueError, match="plant ledger after delivery 4"):
        incident.run("check", "3")
    fixed = (
        local.replace("import json\n", "import json\nfrom pathlib import Path\n")
        .replace(
            '        conn.execute("""\n            INSERT',
            FIX + '        conn.execute("""\n            INSERT',
        )
        .replace(
            "        rows = conn.execute(", '        conn.execute("COMMIT")\n        rows = conn.execute('
        )
    )
    report.write_text(fixed, encoding="utf-8")
    incident.run("check", "3")
    assert learning.load()["modules"]["3"]["incident"]["result"] == "pass"

    incident.run("reset", "3")
    assert report.read_text(encoding="utf-8") == inherited
    assert note.read_text(encoding="utf-8") == NOTE
    with pytest.raises(ValueError, match="plant ledger"):
        incident.run("check", "3")
