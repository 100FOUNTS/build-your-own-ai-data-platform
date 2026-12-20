"""Spoilers: this module builds and verifies the incident, including its causes."""

import csv
import json
import shutil
import subprocess
import sys
from datetime import datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from zoneinfo import ZoneInfo

SYMPTOM = "Utilities: the daily water report disagrees with the signed meter totals after the late reload."
WHERE = "Sandbox: .incidents/m03. Run uv run python .incidents/m03/reproduce.py from the repo root."
SERVICES = ()

REPORT = '''import argparse
import json

import duckdb


def report(database, export):
    with duckdb.connect(database) as conn:
        conn.execute("SET TimeZone = 'UTC'")
        conn.execute("""
            CREATE TABLE IF NOT EXISTS meter_readings (
                reading_id VARCHAR, recorded_at TIMESTAMPTZ, litres INTEGER
            )
        """)
        conn.execute("""
            INSERT INTO meter_readings
            SELECT reading_id, recorded_at, litres FROM read_csv(?, header = true, all_varchar = true)
        """, [export])
        rows = conn.execute("""
            SELECT CAST(recorded_at AS DATE) AS day, count(*), sum(litres)
            FROM meter_readings
            GROUP BY day ORDER BY day
        """).fetchall()
    return {day.isoformat(): [count, litres] for day, count, litres in rows}


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("database")
    parser.add_argument("export")
    args = parser.parse_args()
    print(json.dumps(report(args.database, args.export)))
'''

HANDOVER = """Utilities handover, Sydney water desk
The signed ledger uses the Sydney calendar (Australia/Sydney). The export filename
is the date on that ledger. Meter timestamps carry UTC offsets from the gateway.
Each delivery contains the full set of readings for its date. A reissue may add,
correct or withdraw readings. Keep previous days in the warehouse.

Run report.py DATABASE EXPORT.csv once for each file in delivery order. Each run
prints a JSON object with ISO dates as keys and [reading count, litres] as values.
"""

REPRODUCE = """from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

folder = Path(__file__).resolve().parent
with TemporaryDirectory() as temp:
    database = Path(temp) / "water.duckdb"
    for delivery in sorted((folder / "deliveries").glob("*/*.csv")):
        print(delivery.relative_to(folder), flush=True)
        subprocess.run([sys.executable, folder / "report.py", database, delivery], check=True)
print("\\nSigned ledger by delivery:")
print((folder / "dispatch.csv").read_text(encoding="utf-8"))
"""


def write_export(folder, batch, day, rows):
    path = folder / batch / f"{day}.csv"
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as file:
        writer = csv.writer(file)
        writer.writerow(("reading_id", "recorded_at", "litres"))
        writer.writerows(rows)
    return path


def start(folder: Path) -> dict:
    (folder / "report.py").write_text(REPORT, encoding="utf-8")
    (folder / "handover.txt").write_text(HANDOVER, encoding="utf-8")
    (folder / "reproduce.py").write_text(REPRODUCE, encoding="utf-8")
    deliveries = folder / "deliveries"
    write_export(deliveries, "01", "2026-02-08", [("W1041", "2026-02-08T04:00:00Z", 80)])
    write_export(
        deliveries,
        "02",
        "2026-02-10",
        [("W1042", "2026-02-09T13:06:00Z", 35), ("W1043", "2026-02-10T02:10:00Z", 90)],
    )
    write_export(
        deliveries,
        "03",
        "2026-02-10",
        [("W1042", "2026-02-09T13:06:00Z", 40), ("W1051", "2026-02-10T11:30:00Z", 95)],
    )
    (folder / "dispatch.csv").write_text(
        "delivery,day,readings,litres\n01,2026-02-08,1,80\n02,2026-02-10,2,125\n03,2026-02-10,2,135\n",
        encoding="utf-8",
    )
    return {}


def ledger(latest):
    totals = {}
    zone = ZoneInfo("Australia/Sydney")
    for rows in latest.values():
        for _, stamp, litres in rows:
            day = datetime.fromisoformat(stamp).astimezone(zone).date().isoformat()
            count, total = totals.get(day, (0, 0))
            totals[day] = [count + 1, total + litres]
    return totals


def check(folder: Path, state: dict, note: dict[str, str]) -> None:
    deliveries = [
        ("2026-07-11", [("R201", "2026-07-10T14:00:00Z", 31), ("R202", "2026-07-11T12:20:00Z", 51)]),
        ("2026-07-12", [("R203", "2026-07-11T14:00:00Z", 42), ("R204", "2026-07-12T03:30:00Z", 57)]),
        ("2026-11-30", [("R205", "2026-11-29T13:00:00Z", 61), ("R206", "2026-11-30T12:59:59Z", 17)]),
        ("2026-07-12", [("R203", "2026-07-11T14:00:00Z", 48), ("R207", "2026-07-12T04:00:00Z", 66)]),
    ]
    deliveries.append(deliveries[-1])
    # An empty reissue withdraws every reading for that day.
    deliveries.append(("2026-07-11", []))
    with TemporaryDirectory(prefix="incident-m03-") as temp:
        work = Path(temp)
        script = shutil.copyfile(folder / "report.py", work / "report.py")
        latest = {}
        for ordinal, (day, rows) in enumerate(deliveries, 1):
            export = write_export(work, str(ordinal), day, rows)
            result = subprocess.run(
                [sys.executable, script, work / "water.duckdb", export],
                cwd=work,
                capture_output=True,
                text=True,
                timeout=8,
                check=False,
            )
            if result.returncode:
                raise ValueError(f"The report failed on delivery {ordinal} (exit {result.returncode}).")
            try:
                actual = json.loads(result.stdout)
            except ValueError as exc:
                raise ValueError("Print the daily report as a JSON object.") from exc
            latest[day] = rows
            if actual != ledger(latest):
                raise ValueError(
                    f"Daily counts or litres disagree with the plant ledger after delivery {ordinal}."
                )
