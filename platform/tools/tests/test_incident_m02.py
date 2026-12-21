"""Spoilers: this test includes incident repairs."""

import json
import subprocess
import sys

import incident
import learning
import pytest

pytest.importorskip("confluent_kafka")
from incidents import m02  # noqa: E402

NOTE = """## Impact
The overnight trend export was missing readings after the worker restarted.
## Timeline
The gateway published the readings before operations restarted the export worker.
## Root cause
The group recorded progress before the export had committed all corresponding rows.
## Fix
Record progress after writes finish and recognize already exported reading IDs.
## Prevention
Exercise interruptions on both sides of the output commit and reconcile individual readings.
"""

DISPATCH = """def dispatch(consumer, export, batch):
    for message in batch:
        reading = json.loads(message.value())
        export.save(reading)
    consumer.commit(message=batch[-1], asynchronous=False)
"""


def test_m02_restart_and_reset(learning_dir):
    try:
        m02.require_broker(m02.admin_client(m02.bootstrap()))
    except ConnectionError:
        pytest.skip("Redpanda not reachable. Run make up-stream or set INCIDENT_KAFKA_BOOTSTRAP.")

    incident.run("start", "2")
    folder = learning_dir / ".incidents/m02"
    worker = folder / "worker.py"
    inherited = worker.read_text(encoding="utf-8")
    state = json.loads((folder / "state.json").read_text(encoding="utf-8"))
    try:
        sample = subprocess.check_output([sys.executable, folder / "reproduce.py"], text=True, timeout=25)
        assert "7 exported, exit 1" in sample
        assert "10 exported of 12 sent, exit 0" in sample

        with pytest.raises(ValueError, match="Write the incident note"):
            incident.run("check", "2")
        notes = learning_dir / "notes"
        notes.mkdir()
        note = notes / "incident_m02.md"
        note.write_text(NOTE, encoding="utf-8")
        with pytest.raises(ValueError, match="advanced past a missing export row"):
            incident.run("check", "2")

        # Swallowing the exception hides an incomplete export from the operator.
        worker.write_text(inherited.replace("raise SystemExit(1)", "raise SystemExit(0)"), encoding="utf-8")
        with pytest.raises(ValueError, match="visible as an unsuccessful run"):
            incident.run("check", "2")

        # Restarting from the beginning without dedupe writes already exported rows again.
        before, rest = inherited.split("def dispatch(", 1)
        _, after = rest.split("\n\ndef run(", 1)
        delayed = before + DISPATCH + "\n\ndef run(" + after
        worker.write_text(
            delayed.replace('config["topic"], 0, OFFSET_STORED', 'config["topic"], 0, 0'), encoding="utf-8"
        )
        with pytest.raises(ValueError, match="each original reading once"):
            incident.run("check", "2")

        repaired = delayed.replace(
            "        export.save(reading)",
            '        if not export.db.execute("SELECT 1 FROM readings WHERE reading_id = ?",\n'
            '                                 (reading["reading_id"],)).fetchone():\n'
            "            export.save(reading)",
        )
        worker.write_text(repaired, encoding="utf-8")
        incident.run("check", "2")
        assert learning.load()["modules"]["2"]["incident"]["result"] == "pass"

        with pytest.raises(ValueError, match="belongs to a different incident"):
            m02.reset(dict(state, topic_id="another-topic"))
        old = state
        incident.run("reset", "2")
        state = json.loads((folder / "state.json").read_text(encoding="utf-8"))
        assert state["topic"] != old["topic"]
        assert m02.topic_id(m02.admin_client(old["bootstrap"]), old["topic"]) is None
        assert worker.read_text(encoding="utf-8") == inherited
        assert note.read_text(encoding="utf-8") == NOTE
        assert not (folder / "export.sqlite").exists()
    finally:
        m02.reset(state)
