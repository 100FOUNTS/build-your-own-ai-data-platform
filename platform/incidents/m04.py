"""Spoilers: this module builds and verifies the incident, including its cause."""

import csv
import json
import math
import random
import shutil
import subprocess
import sys
from datetime import date, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory

SYMPTOM = "Planning: the pump risk ranking looked excellent offline. In the first live week it barely moved."
WHERE = "Sandbox: .incidents/m04. Run uv run python .incidents/m04/reproduce.py from the repo root."
SERVICES = ()

TRAIN = """import csv
import json
import sys

from sklearn.tree import DecisionTreeClassifier


FIELDS = ("vibration", "motor_load", "bench_grade")


def read(path):
    with open(path, newline="", encoding="utf-8") as file:
        return list(csv.DictReader(file))


def features(rows):
    return [[float(row.get(field) or 0) for field in FIELDS] for row in rows]


def train(train_path, score_path):
    archive = read(train_path)
    model = DecisionTreeClassifier(max_depth=3, random_state=7)
    model.fit(features(archive), [int(row["failed"]) for row in archive])
    return model.predict_proba(features(read(score_path)))[:, 1].tolist()


if __name__ == "__main__":
    print(json.dumps(train(*sys.argv[1:])))
"""

SOURCE_NOTES = """Planner's scoring feed
Scores are due at the morning review. One row per pump and date. Vibration and
motor load are from the overnight historian export. In the workshop ledger,
bench_grade is entered when the strip-down report is signed off. failed records
whether there was a failure in the seven days following the scoring date.
The historical exports were pulled after the workshop finished closing jobs.
The live feed sometimes omits whole columns. Week-one outcomes arrived later.

Run train.py ARCHIVE.csv TO_SCORE.csv. Fit on the archive, then print one JSON
array of risk scores between 0 and 1, in the order of the rows in TO_SCORE.csv.
"""

REPRODUCE = """import csv
import json
import subprocess
import sys
from pathlib import Path

from sklearn.metrics import average_precision_score

folder = Path(__file__).resolve().parent
for inputs, outcomes in (("offline.csv", "offline.csv"), ("week_one.csv", "week_one_outcomes.csv")):
    with (folder / outcomes).open(newline="", encoding="utf-8") as file:
        labels = [int(row["failed"]) for row in csv.DictReader(file)]
    output = subprocess.check_output(
        [sys.executable, folder / "train.py", folder / "archive.csv", folder / inputs], text=True
    )
    scores = json.loads(output)
    print(f"{inputs}: AP {average_precision_score(labels, scores):.3f}, "
          f"baseline {sum(labels) / len(labels):.3f}, distinct scores {len(set(scores))}")
"""


def observations(seed, start_day, days, pumps):
    rng = random.Random(seed)
    for day in range(days):
        for pump in rng.sample(range(pumps), k=pumps):
            failed = int(rng.random() < 0.2)
            yield {
                "asset_id": f"P{101 + pump}",
                "score_date": (start_day + timedelta(days=day)).isoformat(),
                "vibration": round(rng.gauss(5.8 if failed else 2.9, 0.95), 3),
                "motor_load": round(rng.uniform(45, 85), 2),
                "bench_grade": rng.randrange(8, 11) if failed else rng.randrange(1, 5),
                "failed": failed,
            }


def write_rows(path, rows, fields):
    with path.open("w", newline="", encoding="utf-8") as file:
        writer = csv.DictWriter(file, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


ONLINE_FIELDS = ("asset_id", "score_date", "vibration", "motor_load")
ARCHIVE_FIELDS = (*ONLINE_FIELDS, "bench_grade", "failed")


def start(folder: Path) -> dict:
    (folder / "train.py").write_text(TRAIN, encoding="utf-8")
    (folder / "source_notes.txt").write_text(SOURCE_NOTES, encoding="utf-8")
    (folder / "reproduce.py").write_text(REPRODUCE, encoding="utf-8")
    archive = observations(25, date(2026, 1, 3), 30, 10)
    offline = observations(93, date(2026, 2, 10), 7, 10)
    week = list(observations(217, date(2026, 2, 27), 7, 10))
    write_rows(folder / "archive.csv", archive, ARCHIVE_FIELDS)
    write_rows(folder / "offline.csv", offline, ARCHIVE_FIELDS)
    write_rows(folder / "week_one.csv", week, ONLINE_FIELDS)
    write_rows(folder / "week_one_outcomes.csv", week, ("asset_id", "score_date", "failed"))
    return {}


def scores(work, path, count):
    result = subprocess.run(
        [sys.executable, work / "train.py", work / "archive.csv", path],
        cwd=work,
        capture_output=True,
        check=False,
        text=True,
        timeout=20,
    )
    if result.returncode:
        raise ValueError(f"The training script could not score the later rows (exit {result.returncode}).")
    try:
        values = json.loads(result.stdout)
    except ValueError as exc:
        raise ValueError("Print the scores as a JSON array in input order.") from exc
    if (
        not isinstance(values, list)
        or len(values) != count
        or any(type(value) not in (float, int) or not (0 <= value <= 1) for value in values)
    ):
        raise ValueError("Return one risk score between 0 and 1 per input row.")
    return values


def check(folder: Path, state: dict, note: dict[str, str]) -> None:
    from sklearn.metrics import average_precision_score

    later = list(observations(18137, date(2026, 5, 10), 7, 30))
    labels = [row["failed"] for row in later]
    with TemporaryDirectory(prefix="incident-m04-") as temp:
        work = Path(temp)
        shutil.copyfile(folder / "train.py", work / "train.py")
        archive = observations(63081, date(2026, 3, 10), 28, 30)
        write_rows(work / "archive.csv", archive, ARCHIVE_FIELDS)
        feed = work / "feed.csv"
        write_rows(feed, later, ONLINE_FIELDS)
        live_scores = scores(work, feed, len(later))
        ap = average_precision_score(labels, live_scores)
        if ap < 0.65:
            raise ValueError(
                f"Later-week ranking AP is {ap:.3f}. It needs to reach 0.65 on the morning feed."
            )
        # The retrospective join must not change a prediction for an identical scoring instant.
        with_closeout = [dict(row, bench_grade=10 if index % 2 else 1) for index, row in enumerate(later)]
        write_rows(feed, with_closeout, (*ONLINE_FIELDS, "bench_grade"))
        retrospective_scores = scores(work, feed, len(later))
        if any(not math.isclose(a, b, abs_tol=1e-8) for a, b in zip(live_scores, retrospective_scores)):
            raise ValueError("The same morning rows score differently after the later archive is available.")
