"""Spoilers: this module builds and verifies the rollout-report incident."""

import csv
import json
import math
import re
import subprocess
import sys
from pathlib import Path
from random import Random
from tempfile import TemporaryDirectory

SYMPTOM = "The rollout slide claims 30% less downtime. The crew roster and the report counts disagree."
WHERE = "Sandbox: .incidents/m18. Run uv run python report.py assignment.csv downtime.csv."
SERVICES = ()

REPORT = '''import csv
import json
import sys
from pathlib import Path
from statistics import mean


def read_rows(path):
    with path.open(encoding="utf-8", newline="") as stream:
        return list(csv.DictReader(stream))


def report(assignment, downtime):
    arms = {row["station"]: row["arm"] for row in read_rows(assignment)}
    hours = {"policy": [], "usual": []}
    for row in read_rows(downtime):
        if row["review_status"] == "cleared":
            hours[arms[row["station"]]].append(float(row["hours"]))
    averages = {arm: mean(values) for arm, values in hours.items()}
    return {
        "counts": {arm: len(values) for arm, values in hours.items()},
        "mean_hours": averages,
        "reduction_pct": 100 * (1 - averages["policy"] / averages["usual"]),
    }


if __name__ == "__main__":
    print(json.dumps(report(Path(sys.argv[1]), Path(sys.argv[2])), indent=2))
'''


def write_csv(path: Path, header: tuple[str, ...], rows: list[tuple]) -> None:
    with path.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.writer(stream)
        writer.writerow(header)
        writer.writerows(rows)


def write_records(folder: Path, prefix: str, policy, usual, *, seed: int) -> None:
    assignment, observations = [], []
    random = Random(seed)
    stations = [f"{prefix}-{index + 1:02d}" for index in range(len(policy) + len(usual))]
    random.shuffle(stations)
    for arm, values in (("policy", policy), ("usual", usual)):
        for hours, status in values:
            station = stations[len(assignment)]
            assignment.append((station, arm))
            observations.append((station, hours, status))
    random.shuffle(assignment)
    random.shuffle(observations)
    write_csv(folder / "assignment.csv", ("station", "arm"), assignment)
    write_csv(folder / "downtime.csv", ("station", "hours", "review_status"), observations)


def start(folder: Path) -> dict:
    files = {
        "report.py": REPORT,
        "slide.txt": (
            "Draft for the works committee, 09:00\n"
            "New dispatch policy cuts downtime by 30%.\n"
            "Week 1: policy 7.0 hours per station (n=4), usual process 10.0 (n=6).\n"
        ),
        "protocol.txt": (
            "Signed Monday, before the trial: 12 packing stations assigned at random, "
            "six to each arm. The comparison is the mean hours down per assigned station "
            "in the first week, grouped by original assignment. Quote the difference as "
            "a percentage of the usual-process mean. Keep all assigned stations.\n\n"
            "Downtime hours come from the counter extract. The Friday admin review checks "
            "whether the supporting ticket has been signed. A pending status means someone "
            "still owes paperwork. The counter has a complete reading for every station.\n"
        ),
    }
    for name, content in files.items():
        (folder / name).write_text(content, encoding="utf-8")
    write_records(
        folder,
        "PK",
        [(5, "cleared"), (7, "cleared"), (7, "cleared"), (9, "cleared"), (15, "pending"), (17, "pending")],
        [(value, "cleared") for value in (8, 9, 10, 10, 11, 12)],
        seed=925,
    )
    return {}


def check(folder: Path, state: dict, note: dict[str, str]) -> None:
    with TemporaryDirectory(prefix="incident-m18-") as tmp:
        work = Path(tmp)
        for prefix, policy, usual, want_policy, want_usual, reduction in (
            (
                "BOX",
                [(9, "cleared"), (3, "pending"), (12, "cleared"), (6, "pending"), (10, "cleared")],
                [(10, "cleared"), (15, "pending"), (5, "cleared"), (9, "cleared"), (11, "cleared")],
                8, 10, 20,
            ),
            (
                "WRAP",
                [(15, "cleared"), (5, "cleared"), (20, "cleared"), (10, "pending")],
                [(6, "pending"), (9, "cleared"), (12, "cleared"), (13, "cleared")],
                12.5, 10, -25,
            ),
        ):
            write_records(work, prefix, policy, usual, seed=492 + len(policy))
            result = subprocess.run(
                [sys.executable, "report.py", str(work / "assignment.csv"), str(work / "downtime.csv")],
                cwd=folder,
                capture_output=True,
                check=False,
                timeout=10,
            )
            try:
                report = json.loads(result.stdout)
                counts = report["counts"]
                means = report["mean_hours"]
                effect = report["reduction_pct"]
                values_match = (
                    math.isclose(means["policy"], want_policy)
                    and math.isclose(means["usual"], want_usual)
                    and math.isclose(effect, reduction)
                )
            except (KeyError, TypeError, ValueError) as exc:
                raise ValueError("The report must print JSON with arm counts, mean hours and reduction_pct.") from exc
            if result.returncode or counts != {"policy": len(policy), "usual": len(usual)}:
                raise ValueError("Reconcile both report denominators with the original assignment.")
            if not values_match:
                raise ValueError("Recompute the arm means and signed reduction from the assigned stations.")

    if not re.search(r"^\s*Claim:\s*withdraw\s*$", note.get("impact", ""), re.M | re.I):
        raise ValueError("State whether to keep or withdraw the original claim in the Impact section.")
