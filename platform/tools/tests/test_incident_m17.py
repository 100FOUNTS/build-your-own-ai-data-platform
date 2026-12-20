"""Spoilers: this test includes the incident repair."""

import json
import subprocess
import sys

import incident
import pytest
from incidents import m17

NOTE = """## Impact
Technicians waited at the start of their rounds despite a healthy-looking mean.
## Timeline
Routine traffic looked healthy before the shift-change burst arrived.
## Root cause
Requests piled up behind busy slots and clients started duplicate inference work.
## Fix
Admit work as slots become free and complete each original request.
## Prevention
Replay a full shift burst and track the tail and the completion count together.
"""

FIXED = '''import heapq


def dispatch(requests, server):
    available = [0] * server.slots
    responses = []
    for request in sorted(requests, key=lambda row: row["arrived_ms"]):
        opens_at = heapq.heappop(available)
        finished, answer = server.submit(request, max(opens_at, request["arrived_ms"]))
        heapq.heappush(available, finished)
        responses.append({"id": request["id"], "finished_ms": finished, "answer": answer})
    return responses
'''


def test_m17_tail_and_no_request_loss(learning_dir):
    incident.run("start", "17")
    folder = learning_dir / ".incidents/m17"
    program = folder / "gateway.py"

    def bench():
        return json.loads(
            subprocess.run(
                [sys.executable, "bench.py", "shift.json"], cwd=folder, capture_output=True,
                check=True, timeout=10,
            ).stdout
        )

    baseline = bench()
    assert baseline["mean_ms"] < m17.MAX_P95_MS < baseline["shift_p95_ms"]
    assert baseline["inference_calls"] >= baseline["requests"] + 20
    (learning_dir / "notes").mkdir()
    note = learning_dir / "notes/incident_m17.md"
    note.write_text(NOTE, encoding="utf-8")
    with pytest.raises(ValueError, match="p95 still exceeds"):
        incident.run("check", "17")

    # A higher client timeout can suppress every retry and still leave a slow queue.
    program.write_text(m17.GATEWAY.replace("TIMEOUT_MS = 160", "TIMEOUT_MS = 60000"), encoding="utf-8")
    assert bench()["inference_calls"] == baseline["requests"]
    with pytest.raises(ValueError, match="p95 still exceeds"):
        incident.run("check", "17")

    # A good tail percentile is insufficient if the gateway drops work.
    program.write_text(FIXED.replace("return responses", "return responses[:-2]"), encoding="utf-8")
    assert bench()["shift_p95_ms"] <= m17.MAX_P95_MS
    with pytest.raises(ValueError, match="Every replayed request"):
        incident.run("check", "17")

    program.write_text(FIXED, encoding="utf-8")
    repaired = bench()
    assert repaired["delivered"] == repaired["requests"]
    assert repaired["shift_p95_ms"] <= m17.MAX_P95_MS
    incident.run("check", "17")
    incident.run("reset", "17")
    assert note.read_text(encoding="utf-8") == NOTE
    assert bench() == baseline
    with pytest.raises(ValueError, match="p95 still exceeds"):
        incident.run("check", "17")
