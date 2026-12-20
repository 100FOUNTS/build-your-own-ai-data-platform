"""Spoilers: this module builds and verifies the incident, including its causes."""

import json
import shutil
import subprocess
import sys
from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory

SYMPTOM = (
    "Dispatch: a retried job raised duplicate work orders. "
    "More runs appeared even though the inbox hadn't changed."
)
WHERE = "Sandbox: .incidents/m05. Run uv run python .incidents/m05/reproduce.py from the repo root."
SERVICES = ()

DISPATCH = """import json
import os
from pathlib import Path

from dagster import RetryPolicy, RunRequest, job, op, sensor

from cmms import submit


@op(config_schema={"batch": str}, retry_policy=RetryPolicy(max_retries=1))
def raise_orders(context):
    batch = json.loads(context.op_config["batch"])
    for item in batch["items"]:
        submit(batch["batch_id"], item["line"], item["asset"], item["work"])


@job
def dispatch_job():
    raise_orders()


@sensor(job=dispatch_job)
def inbox_sensor(context):
    inbox = Path(os.environ["DISPATCH_INBOX"])
    if inbox.exists():
        yield RunRequest(run_config={"ops": {"raise_orders": {"config": {"batch": inbox.read_text()}}}})
"""

CMMS = '''import os
import sqlite3
from contextlib import closing


def open_ledger():
    return sqlite3.connect(os.environ["DISPATCH_LEDGER"])


def initialize():
    with closing(open_ledger()) as db, db:
        db.executescript("""
            CREATE TABLE orders (
                number INTEGER PRIMARY KEY, batch TEXT, line TEXT, asset TEXT, work TEXT,
                request_id TEXT UNIQUE
            );
            CREATE TABLE calls (batch TEXT, line TEXT, response TEXT);
        """)


def submit(batch, line, asset, work, *, request_id=None):
    with closing(open_ledger()) as db, db:
        previous = db.execute(
            "SELECT count(*) FROM calls WHERE batch = ? AND line = ?", (batch, line)
        ).fetchone()[0]
        expired = f"{batch}/{line}" == os.environ["DISPATCH_TIMEOUT"] and not previous
        db.execute(
            "INSERT INTO orders (batch, line, asset, work, request_id) VALUES (?, ?, ?, ?, ?) "
            "ON CONFLICT(request_id) DO NOTHING",
            (batch, line, asset, work, request_id),
        )
        db.execute("INSERT INTO calls VALUES (?, ?, ?)", (batch, line, "timeout" if expired else "accepted"))
    if expired:
        raise TimeoutError("CMMS request timed out waiting for a response")
'''

DRIVER = """import json
import os
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory

from dagster import DagsterInstance, Definitions, build_sensor_context

from cmms import initialize, open_ledger
from dispatch import dispatch_job, inbox_sensor


def replay(case, directory):
    inbox = directory / "inbox.json"
    os.environ.update(
        DISPATCH_INBOX=str(inbox),
        DISPATCH_LEDGER=str(directory / "desk.sqlite"),
        DISPATCH_TIMEOUT=case["timeout"],
    )
    initialize()
    repo = Definitions(jobs=[dispatch_job], sensors=[inbox_sensor]).get_repository_def()
    ticks, runs, seen, cursor = [], [], set(), None
    with DagsterInstance.ephemeral() as instance:
        for arrival in (None, case["batches"][0], None, case["batches"][1], None):
            if arrival is not None:
                inbox.write_text(json.dumps(arrival), encoding="utf-8")
            with build_sensor_context(instance=instance, cursor=cursor, repository_def=repo) as context:
                result = inbox_sensor.evaluate_tick(context)
            cursor = result.cursor
            launched = 0
            for request in result.run_requests:
                if request.run_key is not None:
                    if request.run_key in seen:
                        continue
                    seen.add(request.run_key)
                result = dispatch_job.execute_in_process(
                    run_config=request.run_config, instance=instance, raise_on_error=False
                )
                runs.append({
                    "success": result.success,
                    "restarts": sum(event.event_type_value == "STEP_RESTARTED" for event in result.all_events),
                })
                launched += 1
            ticks.append(launched)
    with closing(open_ledger()) as db:
        orders = db.execute("SELECT batch, line, asset, work FROM orders ORDER BY number").fetchall()
        calls = db.execute("SELECT batch, line, response FROM calls ORDER BY rowid").fetchall()
    return {"new_runs_per_tick": ticks, "runs": runs, "accepted_orders": orders, "requests": calls}


if __name__ == "__main__":
    case = json.loads(Path(__file__).with_name("inbox_history.json").read_text(encoding="utf-8"))
    with TemporaryDirectory() as temp:
        print(json.dumps(replay(case, Path(temp)), indent=2))
"""


def scenario(first, second, assets):
    return {
        "batches": [
            {
                "batch_id": first,
                "items": [
                    {"line": "01", "asset": assets[0], "work": "Inspect seal"},
                    {"line": "02", "asset": assets[1], "work": "Check coupling"},
                    {"line": "03", "asset": assets[0], "work": "Record bearing clearance"},
                ],
            },
            {
                "batch_id": second,
                "items": [
                    {"line": "01", "asset": assets[0], "work": "Inspect seal"},
                    {"line": "04", "asset": assets[2], "work": "Check discharge valve"},
                ],
            },
        ],
        "timeout": f"{first}/02",
    }


def write_system(folder, case):
    (folder / "cmms.py").write_text(CMMS, encoding="utf-8")
    (folder / "reproduce.py").write_text(DRIVER, encoding="utf-8")
    (folder / "inbox_history.json").write_text(json.dumps(case, indent=2) + "\n", encoding="utf-8")


def start(folder: Path) -> dict:
    write_system(folder, scenario("D-481", "D-492", ("P101", "P104", "P107")))
    (folder / "dispatch.py").write_text(DISPATCH, encoding="utf-8")
    return {}


def check(folder: Path, state: dict, note: dict[str, str]) -> None:
    case = scenario("N-883", "N-937", ("P209", "P215", "P225"))
    with TemporaryDirectory(prefix="incident-m05-") as temp:
        work = Path(temp)
        write_system(work, case)
        shutil.copyfile(folder / "dispatch.py", work / "dispatch.py")
        result = subprocess.run(
            [sys.executable, work / "reproduce.py"],
            cwd=work,
            capture_output=True,
            check=False,
            text=True,
            timeout=45,
        )
    if result.returncode:
        raise ValueError(f"The dispatch sandbox failed to run (exit {result.returncode}).")
    try:
        actual = json.loads(result.stdout)
    except ValueError as exc:
        raise ValueError("The replay could not read the tick and order history.") from exc
    if actual["new_runs_per_tick"] != [0, 1, 0, 1, 0]:
        raise ValueError("Expected one launch per arriving batch and no launches on unchanged ticks.")
    first, second = actual["runs"]
    if not first["success"] or first["restarts"] < 1 or not second["success"]:
        raise ValueError(
            "The timeout must get a successful Dagster retry and later batches must still finish."
        )
    expected = [
        (batch["batch_id"], item["line"], item["asset"], item["work"])
        for batch in case["batches"]
        for item in batch["items"]
    ]
    if Counter(map(tuple, actual["accepted_orders"])) != Counter(expected):
        raise ValueError("Dispatch did not receive exactly one work order for every inbox item.")
    responses = [row[2] for row in actual["requests"]]
    if responses.count("timeout") != 1:
        raise ValueError("The replay did not encounter the expected CMMS timeout.")
