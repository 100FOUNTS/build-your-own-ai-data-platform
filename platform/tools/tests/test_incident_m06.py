"""Spoilers: this test includes the incident repair."""

import subprocess
import sys

import incident
import learning
import pytest

NOTE = """\
## Impact
The workshop received a citation for a different pump's procedure.
## Timeline
The workshop reported the change after the overnight index refresh.
## Root cause
Retrieval ranked chunks outside the requested asset and published release.
## Fix
Restrict the eligible excerpts before ranking them for the answer.
## Prevention
Replay lookups across similar pumps before publishing a new index.
"""


def test_m06_retrieval_and_reset(learning_dir):
    incident.run("start", "6")
    folder = learning_dir / ".incidents/m06"
    assistant = folder / "assistant.py"
    original = assistant.read_text(encoding="utf-8")
    replay = subprocess.run(
        [sys.executable, "-B", "replay.py"], cwd=folder, capture_output=True, text=True, timeout=10
    )
    assert replay.returncode == 0
    assert "[P708-field-card]" in replay.stdout

    with pytest.raises(ValueError, match="Write the incident note"):
        incident.run("check", "6")
    notes = learning_dir / "notes"
    notes.mkdir()
    note = notes / "incident_m06.md"
    note.write_text(NOTE, encoding="utf-8")
    with pytest.raises(ValueError, match="wrong manual citations"):
        incident.run("check", "6")

    # A higher top-k still supplies unrelated excerpts. Memorizing the replay is equally brittle.
    attempts = [
        original.replace("[:k]", "[:12]"),
        original.replace(
            "hits = retrieve(index, asset, question, k)",
            'hits = [row for row in index["chunks"] if row["doc_id"] == "P214-handbook-r32-s4"]',
        ),
    ]
    # Filtering just one dimension leaves either mixed assets or mixed releases.
    asset_rule = 'row["asset"] == asset'
    release_rule = 'row["release"] == index["active_release"]'
    for rule in (asset_rule, release_rule):
        attempts.append(
            original.replace('for row in index["chunks"]]', f'for row in index["chunks"] if {rule}]')
        )
    for attempt in attempts:
        assert attempt != original
        assistant.write_text(attempt, encoding="utf-8")
        with pytest.raises(ValueError, match="wrong manual citations"):
            incident.run("check", "6")

    fixed = original.replace(
        'for row in index["chunks"]]', f'for row in index["chunks"] if {asset_rule} and {release_rule}]'
    )
    assistant.write_text(fixed, encoding="utf-8")
    incident.run("check", "6")
    assert learning.load()["modules"]["6"]["incident"]["result"] == "pass"

    incident.run("reset", "6")
    assert assistant.read_text(encoding="utf-8") == original
    assert note.read_text(encoding="utf-8") == NOTE
    with pytest.raises(ValueError, match="wrong manual citations"):
        incident.run("check", "6")
