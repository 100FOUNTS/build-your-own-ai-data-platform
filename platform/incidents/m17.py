"""Spoilers: this module builds and verifies the shift-change latency incident."""

import json
import os
import subprocess
import sys
from pathlib import Path
from random import Random
from tempfile import TemporaryDirectory

SYMPTOM = "The hourly mean looks healthy, but all 20 technicians reported a long wait at shift change."
WHERE = "Sandbox: .incidents/m17. Run uv run python bench.py shift.json and compare the two latency windows."
SERVICES = ()

MAX_P95_MS = 600

SERVER = '''import heapq


class InferenceServer:
    def __init__(self, slots, requests):
        self.slots = slots
        self._requests = {row["id"]: dict(row) for row in requests}
        self.calls = {}
        self._slots_free_at = [0] * slots
        self._outstanding = []
        self._clock = 0

    def submit(self, request, at):
        if request != self._requests[request["id"]]:
            raise ValueError("The replay must send the original requests.")
        if at < max(request["arrived_ms"], self._clock):
            raise ValueError("Submissions must arrive in clock order, after the request arrives.")
        self._clock = at
        while self._outstanding and self._outstanding[0] <= at:
            heapq.heappop(self._outstanding)
        free_at = heapq.heappop(self._slots_free_at)
        work_ms = request["work_ms"]
        if len(self._outstanding) >= self.slots:
            work_ms += 140  # measured overhead with the model's pending contexts in memory
        finished = max(free_at, at) + work_ms
        heapq.heappush(self._slots_free_at, finished)
        heapq.heappush(self._outstanding, finished)
        answer = request["note"].strip().upper()
        self.calls.setdefault(request["id"], []).append((finished, answer))
        return finished, answer
'''

GATEWAY = '''import heapq

TIMEOUT_MS = 160


def dispatch(requests, server):
    pending = [(row["arrived_ms"], index, False) for index, row in enumerate(requests)]
    heapq.heapify(pending)
    responses = []
    while pending:
        at, index, retried = heapq.heappop(pending)
        request = requests[index]
        finished, answer = server.submit(request, at)
        if not retried and finished - at > TIMEOUT_MS:
            heapq.heappush(pending, (at + TIMEOUT_MS, index, True))
        else:
            responses.append({"id": request["id"], "finished_ms": finished, "answer": answer})
    return responses
'''

BENCH = '''import json
import math
import sys
from pathlib import Path
from statistics import mean

from gateway import dispatch
from server import InferenceServer


def bench(load):
    requests = load["requests"]
    server = InferenceServer(load["slots"], requests)
    by_id = {row["id"]: (row["arrived_ms"], row["window"]) for row in requests}
    responses = dispatch(requests, server)
    delivered = set()
    latencies, shift = [], []
    for item in responses:
        request_id, when, answer = item["id"], item["finished_ms"], item["answer"]
        # A response must correspond to work the server actually completed.
        if request_id in delivered or not any(
            done <= when and answer == text for done, text in server.calls.get(request_id, [])
        ):
            raise ValueError("A request was delivered twice or lacks a completed server response.")
        delivered.add(request_id)
        arrived, window = by_id[request_id]
        latency = when - arrived
        latencies.append(latency)
        if window == "shift":
            shift.append(latency)
    shift.sort()
    return {
        "requests": len(by_id),
        "delivered": len(delivered),
        "inference_calls": sum(map(len, server.calls.values())),
        "mean_ms": round(mean(latencies), 1) if latencies else None,
        "shift_p95_ms": shift[math.ceil(0.95 * len(shift)) - 1] if shift else None,
    }


if __name__ == "__main__":
    print(json.dumps(bench(json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))), indent=2))
'''


def workload(tag: str, slots: int, *, routine: int, stagger: int, seed: int) -> dict:
    random = Random(seed)
    requests = []
    burst_at = routine * 900
    for index in range(routine + 20):
        urgent = index >= routine
        if urgent:
            arrived = burst_at + (index - routine) * stagger
        elif index >= routine - slots:
            arrived = burst_at - 5
        else:
            arrived = index * 900
        requests.append(
            {
                "id": f"{tag}-{index + 1:03d}",
                "arrived_ms": arrived,
                "window": "shift" if urgent else "routine",
                "work_ms": random.randint(53, 78),
                "note": f"check press {random.randint(1, 60)}",
            }
        )
    return {"slots": slots, "requests": requests}


def start(folder: Path) -> dict:
    files = {
        "server.py": SERVER,
        "gateway.py": GATEWAY,
        "bench.py": BENCH,
        "shift.json": json.dumps(workload("THU", 4, routine=160, stagger=0, seed=407), indent=2),
        "handover.txt": (
            "Avery, shift lead: At 14:00 we all sent our first note together. The daily "
            "mean looked green. The team couldn't start the round while they waited.\n\n"
            "The shift target is p95 at or below 600 ms from arrival to final answer, with "
            "one answer for every request. Keep the same mock server and request workload. "
            "Only the gateway is ours to change. The clock is simulated in milliseconds.\n"
        ),
    }
    for name, content in files.items():
        (folder / name).write_text(content, encoding="utf-8")
    return {}


def check(folder: Path, state: dict, note: dict[str, str]) -> None:
    loads = (
        workload("MON", 4, routine=12, stagger=0, seed=533),
        workload("SAT", 3, routine=8, stagger=9, seed=712),
    )
    with TemporaryDirectory(prefix="incident-m17-") as tmp:
        work = Path(tmp)
        (work / "bench.py").write_text(BENCH, encoding="utf-8")
        (work / "server.py").write_text(SERVER, encoding="utf-8")
        for load in loads:
            path = work / "load.json"
            path.write_text(json.dumps(load), encoding="utf-8")
            result = subprocess.run(
                [sys.executable, str(work / "bench.py"), str(path)],
                cwd=work,
                env={**os.environ, "PYTHONPATH": str(folder.resolve())},
                capture_output=True,
                check=False,
                timeout=10,
            )
            try:
                report = json.loads(result.stdout)
            except ValueError as exc:
                raise ValueError("The replay could not verify completed answers from the gateway.") from exc
            if result.returncode or report["delivered"] != report["requests"]:
                raise ValueError("Every replayed request must receive exactly one completed answer.")
            if report["shift_p95_ms"] > MAX_P95_MS:
                raise ValueError(f"Shift-change p95 still exceeds {MAX_P95_MS} ms.")
