"""Spoilers: this module builds and verifies the inventory API incident."""

import importlib.util
import json
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

SYMPTOM = (
    "Dispatch reports that inventory lookups start the shift fast, then time out even for known "
    "parts. Restarting the worker buys them part of a shift."
)
WHERE = "In .incidents/m07, run uv run python replay.py."
SERVICES = ()

SERVICE = """\
from fastapi import FastAPI, HTTPException

from inventory import FeedUnavailable, WaitExpired


def create_app(pool):
    app = FastAPI()

    @app.get("/health")
    async def health() -> dict:
        return {"status": "ok"}

    @app.get("/stock/{part}")
    async def stock(part: str) -> dict:
        try:
            slot = pool.acquire()
        except WaitExpired:
            raise HTTPException(status_code=504, detail="Inventory lookup timed out")
        try:
            quantity = pool.lookup(slot, part)
        except FeedUnavailable:
            raise HTTPException(status_code=502, detail="Inventory feed unavailable")
        pool.release(slot)
        if quantity is None:
            raise HTTPException(status_code=404, detail="Part not found")
        return {"part": part, "available": quantity}

    return app
"""

INVENTORY = """\
class FeedUnavailable(Exception):
    pass


class WaitExpired(Exception):
    pass


class Pool:
    def __init__(self, capacity, stock, unavailable):
        self.capacity = capacity
        self.stock = stock
        self.unavailable = set(unavailable)
        self.active = set()
        self.checkouts = 0
        self.returns = 0

    def acquire(self):
        if len(self.active) >= self.capacity:
            # The simulator advances straight to the timeout.
            raise WaitExpired
        self.checkouts += 1
        self.active.add(self.checkouts)
        return self.checkouts

    def lookup(self, slot, part):
        if slot not in self.active:
            raise RuntimeError("Inventory session is closed")
        if part in self.unavailable:
            raise FeedUnavailable
        return self.stock.get(part)

    def release(self, slot):
        self.active.remove(slot)
        self.returns += 1
"""

REPLAY = """\
from fastapi.testclient import TestClient

from inventory import Pool
from service import create_app


def replay(part_sequence):
    pool = Pool(2, {"GASKET-C8": 14}, {"COUPLING-T2"})
    with TestClient(create_app(pool)) as client:
        for time, part in part_sequence:
            response = client.get(f"/stock/{part}")
            print(f"{time} GET /stock/{part} -> {response.status_code} {response.json()}")


replay([
    ("06:12", "GASKET-C8"),
    ("08:41", "COUPLING-T2"),
    ("09:10", "GASKET-C8"),
    ("11:26", "COUPLING-T2"),
    ("12:03", "GASKET-C8"),
])
print("12:08 worker restarted")
replay([("12:09", "GASKET-C8")])
"""

PROBE = """\
import json
import sys

from fastapi.testclient import TestClient

from inventory import Pool

sys.path.insert(1, sys.argv[1])
from service import create_app

capacity, good, recovering, missing, count = json.load(sys.stdin)
pool = Pool(capacity, {good: count, recovering: count + 1}, {recovering})
observed = []
with TestClient(create_app(pool), raise_server_exceptions=False) as client:
    sequence = [(good, 200), (missing, 404), (recovering, 502), (good, 200)] * (capacity + 3)
    sequence.extend([(recovering, 200), (good, 200)])
    for part, status in sequence:
        if part == recovering and status == 200:
            pool.unavailable.discard(part)
        response = client.get(f"/stock/{part}")
        observed.append([response.status_code, response.json(), len(pool.active), pool.checkouts, pool.returns])
    health = client.get("/health")
print(json.dumps([observed, [health.status_code, health.json()]]))
"""


def start(folder: Path) -> dict:
    if not all(importlib.util.find_spec(name) for name in ("fastapi", "httpx")):
        raise ValueError("Use the course's Python environment with FastAPI and httpx installed.")
    (folder / "service.py").write_text(SERVICE, encoding="utf-8")
    (folder / "inventory.py").write_text(INVENTORY, encoding="utf-8")
    (folder / "replay.py").write_text(REPLAY, encoding="utf-8")
    return {}


def check(folder: Path, state: dict, note: dict[str, str]) -> None:
    label = uuid4().hex
    good, recovering, missing = (f"{prefix}-{label}" for prefix in ("part", "feed", "absent"))
    count = int(label[:3], 16)
    ok = [200, {"part": good, "available": count}]
    cycle = [ok, [404, {"detail": "Part not found"}], [502, {"detail": "Inventory feed unavailable"}], ok]
    with TemporaryDirectory(prefix="incident-m07-check-") as temp:
        work = Path(temp)
        (work / "inventory.py").write_text(INVENTORY, encoding="utf-8")
        (work / "verify.py").write_text(PROBE, encoding="utf-8")
        for capacity in (1, 3):
            result = subprocess.run(
                [sys.executable, "-B", "verify.py", str(folder.resolve())],
                cwd=work,
                input=json.dumps([capacity, good, recovering, missing, count]),
                encoding="utf-8",
                capture_output=True,
                check=False,
                timeout=20,
            )
            try:
                observed, health = json.loads(result.stdout)
            except ValueError as exc:
                raise ValueError("The stock replay did not complete with JSON responses.") from exc
            if result.returncode:
                raise ValueError("The stock replay did not complete. Check service.py.")
            expected = cycle * (capacity + 3) + [[200, {"part": recovering, "available": count + 1}], ok]
            if [row[:2] for row in observed] != expected or health != [200, {"status": "ok"}]:
                raise ValueError("The API responses changed during repeated feed failures or recovery.")
            previous = 0
            for _, _, active, checkouts, returns in observed:
                if active or checkouts <= previous or checkouts != returns:
                    raise ValueError("The pool did not recover all its sessions after each stock lookup.")
                previous = checkouts
