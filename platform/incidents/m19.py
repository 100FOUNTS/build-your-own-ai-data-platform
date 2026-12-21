"""Spoilers: fixtures and verification for the controller-swap incident."""

import json
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

SYMPTOM = (
    "Shift handover: the new controller is online and the pressure curves look reasonable. "
    "During the isolation test, the historian recorded a pressure drop on the pump that stayed in service."
)
WHERE = "Sandbox: .incidents/m19. Read ticket.txt, then run uv run python replay.py captured.json."
SERVICES = ()

REPLAY = """import json
import sys
from pathlib import Path

mapping = json.loads(Path("tag_map.json").read_text())
capture = json.loads(Path(sys.argv[1]).read_text())
rows = []
for sample in capture:
    point = mapping[sample["tag"]]
    rows.append({
        "asset": point["asset"],
        "unit": point["unit"],
        "value": round(sample["value"] * point["scale"], 4),
        "source_ts": sample["source_ts"],
        "quality": sample["quality"],
    })
print(json.dumps(rows))
"""

OLD_MAP = {
    "slot7.pressure": {"asset": "PLT01-P104", "unit": "kPa", "scale": 100},
    "slot8.pressure": {"asset": "PLT01-P107", "unit": "kPa", "scale": 100},
}

TICKET = """From Nia Rahman, controls commissioning technician
The historian's labels disagreed with the local gauge during the isolation test.
Recover the two pressure trends from the capture. Dispatch needs them both in kPa.
Use the post-swap commissioning records in this folder. A verified mapping change
is within this ticket. Retain the acquisition times and quality flags in the replay.

The first two rows are from the gauge verification window. A local tech recorded
the engraved pump plate number against its controller input during the test.
"""


def samples(values, minute):
    return [
        {
            "tag": f"slot{slot}.pressure",
            "value": value,
            "quality": quality,
            "source_ts": f"2026-10-05T06:{minute}:{index:02d}+00:00",
        }
        for index, (slot, value, quality) in enumerate(values)
    ]


def start(folder: Path) -> dict:
    assets = "plate,asset\nM-884,PLT01-P104\nM-615,PLT01-P107\n"
    io_list = "tag,field_plate,raw_unit\nslot7.pressure,M-615,psi\nslot8.pressure,M-884,bar\n"
    files = {
        "tag_map.json": json.dumps(OLD_MAP, indent=2),
        "captured.json": json.dumps(samples(((7, 57.6, 0), (8, 3.85, 0), (7, 2.1, 0)), "14"), indent=2),
        "ticket.txt": TICKET,
        "asset_register.csv": assets,
        "commissioning_io.csv": io_list,
        "units.txt": "Calibration sheet: 1 psi = 6.89476 kPa; 1 bar = 100 kPa.\n",
        "replay.py": REPLAY,
    }
    for name, text in files.items():
        (folder / name).write_text(text, encoding="utf-8")
    return {}


def check(folder: Path, state: dict, note: dict[str, str]) -> None:
    capture = samples(((8, 1.27, 0), (7, 71.49, 0), (7, 28.512, 0x40930000), (8, 6.79, 0)), "39")
    expected = [
        {
            "asset": asset,
            "unit": "kPa",
            "value": round(row["value"] * scale, 4),
            "source_ts": row["source_ts"],
            "quality": row["quality"],
        }
        for row, (asset, scale) in zip(
            capture,
            (
                ("PLT01-P104", 100),
                ("PLT01-P107", 6.89476),
                ("PLT01-P107", 6.89476),
                ("PLT01-P104", 100),
            ),
            strict=True,
        )
    ]
    if (folder / "replay.py").read_text(encoding="utf-8") != REPLAY:
        raise ValueError("Use the mapping file for the repair so the replay and telemetry path can share it.")
    with TemporaryDirectory(prefix="incident-m19-") as tmp:
        path = Path(tmp) / "capture.json"
        path.write_text(json.dumps(capture), encoding="utf-8")
        result = subprocess.run(
            [sys.executable, "replay.py", str(path)],
            cwd=folder,
            timeout=10,
            check=False,
            capture_output=True,
            text=True,
        )
    try:
        actual = json.loads(result.stdout)
    except ValueError:
        actual = None
    if result.returncode or actual != expected:
        raise ValueError(
            "The replay must match the commissioned pump and kPa trend while keeping source time and quality."
        )
    impact = note.get("impact", "")
    if not all(asset in impact for asset in ("PLT01-P104", "PLT01-P107")):
        raise ValueError("In Impact, name both affected historian assets from the commissioning records.")
    root = note.get("root cause", "").casefold()
    if not all(word in root for word in ("plate", "psi")):
        raise ValueError("In Root cause, cite the field identification and engineering-unit evidence.")
