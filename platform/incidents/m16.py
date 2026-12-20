"""Spoilers: this module builds and verifies the training-data incident."""

import json
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

SYMPTOM = "The new adapter gained points on dev, but workshop spot checks found more wrong labels."
WHERE = "Sandbox: .incidents/m16. Read release.txt and run uv run python prepare.py batch.jsonl output."
SERVICES = ()

PREPARE = '''import json
import sys
from pathlib import Path


def prepare(source, destination):
    codes = json.loads(Path(__file__).with_name("label-codes.json").read_text(encoding="utf-8"))
    prepared = {"train": [], "dev": []}
    for line in source.read_text(encoding="utf-8").splitlines():
        row = json.loads(line)
        item = {key: row[key] for key in ("id", "ticket", "text")}
        item["label"] = codes["R1"][row["code"]]
        prepared[row["split"]].append(json.dumps(item))
    destination.mkdir(parents=True, exist_ok=True)
    for split, rows in prepared.items():
        (destination / f"{split}.jsonl").write_text("\\n".join(rows) + "\\n", encoding="utf-8")


if __name__ == "__main__":
    prepare(Path(sys.argv[1]), Path(sys.argv[2]))
'''

CODES = {"R1": {"1": "adjust", "2": "replace", "3": "inspect"}, "R2": {"1": "inspect", "2": "adjust", "3": "replace"}}


def row(id_, ticket, text, split, release, code):
    return dict(id=id_, ticket=ticket, text=text, split=split, release=release, code=code)


def write_batch(path: Path, rows: list[dict]) -> None:
    path.write_text("".join(json.dumps(item) + "\n" for item in rows), encoding="utf-8")


def start(folder: Path) -> dict:
    files = {
        "prepare.py": PREPARE,
        "label-codes.json": json.dumps(CODES, indent=2) + "\n",
        "release.txt": (
            "Workshop notes classifier, handover from Sofia\n"
            "                      Previous adapter  Candidate\n"
            "Dev accuracy          0.76              0.91\n"
            "Fresh review, correct 15/20             11/20\n\n"
            "The review used the same 20 notes for both adapters. It flagged inspections "
            "marked as adjustments. Twice I recognized a dev note from the training preview. "
            "Please audit the batch builder before anyone spends time on another run.\n\n"
            "The export carries the label card revision in release. The cards at the bench "
            "are transcribed in label-codes.json. The QA split is frozen: keep every dev "
            "row and its original text. A training row shares an example with dev if either "
            "the ticket matches or its note text matches after folding case and whitespace. "
            "Keep all other train rows. Export id, ticket, text and the label word for each row.\n"
        ),
    }
    for name, content in files.items():
        (folder / name).write_text(content, encoding="utf-8")
    write_batch(
        folder / "batch.jsonl",
        [
            row("S-101", "T-73", "checked spindle play", "train", "R1", "3"),
            row("S-102", "T-81", "jaw pads inspected", "dev", "R2", "1"),
            row("S-103", "T-81", "checked both jaw pads", "train", "R2", "1"),
            row("S-104", "T-88", "  JAW pads   inspected ", "train", "R2", "1"),
            row("S-105", "T-89", "changed vise screw", "train", "R2", "3"),
            row("S-106", "T-90", "set stop collar", "dev", "R1", "1"),
            row("S-107", "T-92", "set stop collar", "train", "R1", "1"),
        ],
    )
    return {}


def check(folder: Path, state: dict, note: dict[str, str]) -> None:
    new_rows = [
        row("X-01", "V-51", "checked guard travel", "train", "R1", "3"),
        row("X-02", "V-66", "polished latch track", "train", "R2", "2"),
        row("X-03", "V-45", "CABINET \t latch inspected", "train", "R2", "1"),
        row("X-04", "V-33", "new spindle handle", "dev", "R2", "3"),
        row("X-05", "V-81", "changed the filter bowl", "train", "R1", "2"),
        row("X-06", "V-33", "swapped the handle", "train", "R1", "2"),
        row("X-07", "V-76", "cabinet latch inspected", "dev", "R2", "1"),
        row("X-08", "V-90", "spindle clamp set", "train", "R1", "1"),
    ]
    with TemporaryDirectory(prefix="incident-m16-") as tmp:
        path = Path(tmp)
        source, destination = path / "incoming.jsonl", path / "prepared"
        write_batch(source, new_rows)
        result = subprocess.run(
            [sys.executable, "prepare.py", str(source), str(destination)],
            cwd=folder,
            capture_output=True,
            check=False,
            timeout=10,
        )
        if result.returncode:
            raise ValueError("The batch builder did not finish on a new export.")
        for split, kept in (
            ("train", [(0, "inspect"), (1, "adjust"), (4, "replace"), (7, "adjust")]),
            ("dev", [(3, "replace"), (6, "inspect")]),
        ):
            try:
                lines = (destination / f"{split}.jsonl").read_text(encoding="utf-8").splitlines()
                actual = [json.loads(line) for line in lines if line.strip()]
                actual.sort(key=lambda item: item["id"])
            except (OSError, ValueError, KeyError, TypeError) as exc:
                raise ValueError(f"The builder must write readable {split}.jsonl rows.") from exc
            expected = [
                {**{key: new_rows[index][key] for key in ("id", "ticket", "text")}, "label": label}
                for index, label in kept
            ]
            if [item["id"] for item in actual] != [item["id"] for item in expected]:
                raise ValueError(f"The {split} split has the wrong members. Reconcile it against the QA split.")
            if actual != expected:
                raise ValueError(f"Some {split} rows have the wrong label or changed source fields.")
