"""Spoilers: this test includes the incident repair."""

import json
import subprocess
import sys

import incident
import pytest
from incidents import m16

NOTE = """## Impact
The workshop nearly promoted a candidate with more errors on fresh notes.
## Timeline
The candidate scored higher in dev before the workshop review.
## Root cause
Ticket and text copies crossed splits and the builder used an obsolete card for later rows.
## Fix
Keep dev fixed and decode each source row using its own revision.
## Prevention
Audit both splits and check label counts by card revision before fitting.
"""

SPLIT_FIX = '''    rows = [json.loads(line) for line in source.read_text(encoding="utf-8").splitlines()]
    dev = [row for row in rows if row["split"] == "dev"]
    dev_tickets = {row["ticket"] for row in dev}
    def normalize(text):
        return " ".join(text.casefold().split())

    dev_texts = {normalize(row["text"]) for row in dev}
    for row in rows:
        if row["split"] == "train" and (
            row["ticket"] in dev_tickets or normalize(row["text"]) in dev_texts
        ):
            continue'''


def test_m16_both_data_defects_and_reset(learning_dir):
    incident.run("start", "16")
    folder = learning_dir / ".incidents/m16"
    program = folder / "prepare.py"
    original_loop = '''    for line in source.read_text(encoding="utf-8").splitlines():
        row = json.loads(line)'''
    labels_fixed = m16.PREPARE.replace('codes["R1"]', 'codes[row["release"]]')
    split_fixed = m16.PREPARE.replace(original_loop, SPLIT_FIX)
    (learning_dir / "notes").mkdir()
    note = learning_dir / "notes/incident_m16.md"
    note.write_text(NOTE, encoding="utf-8")

    subprocess.run(
        [sys.executable, "prepare.py", "batch.jsonl", "output"],
        cwd=folder,
        check=True,
        timeout=10,
    )
    rows = [json.loads(line) for line in (folder / "output/train.jsonl").read_text().splitlines()]
    assert "T-81" in {row["ticket"] for row in rows}
    assert {row["id"]: row["label"] for row in rows}["S-105"] == "inspect"
    with pytest.raises(ValueError, match="split has the wrong members"):
        incident.run("check", "16")

    # Both a remap-only repair and exact-text dedup leave leakage. A split-only repair leaves bad labels.
    exact_text_only = SPLIT_FIX.replace('" ".join(text.casefold().split())', "text")
    for shortcut in (labels_fixed, labels_fixed.replace(original_loop, exact_text_only)):
        program.write_text(shortcut, encoding="utf-8")
        with pytest.raises(ValueError, match="split has the wrong members"):
            incident.run("check", "16")
    program.write_text(split_fixed, encoding="utf-8")
    with pytest.raises(ValueError, match="wrong label"):
        incident.run("check", "16")

    program.write_text(labels_fixed.replace(original_loop, SPLIT_FIX), encoding="utf-8")
    incident.run("check", "16")
    incident.run("reset", "16")
    assert note.read_text(encoding="utf-8") == NOTE
    assert program.read_text(encoding="utf-8") == m16.PREPARE
    assert not (folder / "output").exists()
    with pytest.raises(ValueError, match="split has the wrong members"):
        incident.run("check", "16")
