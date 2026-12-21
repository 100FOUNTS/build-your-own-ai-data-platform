"""Spoilers: valve replacement incident for the simulated tank."""

import csv
import math
import random
import re
import shutil
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

SYMPTOM = "Shift log from Inez: since the outlet valve was replaced, the tank level oscillates every afternoon."
WHERE = "Sandbox: .incidents/m20. Read ticket.txt, then run python3 replay.py afternoon.csv > trial.csv."
SERVICES = ()

REPLAY = '''"""Replay a tank shift with the current valve configuration."""
import argparse
import csv
import json
import math
import sys
from collections import deque
from pathlib import Path

from hydraulic_lab import PlantConfig, TARGET_M, next_level, pump_flow

# Bench characteristics of the installed valve and external flow on this rig.
INSTALLED_FLOW_M3_S = 0.102
BASE_DEMAND_M3_S = 0.012
PUMPS = (0.71, 0.73)


def replay(input_path, config_path):
    config = PlantConfig(noise_sd_m=0)
    with input_path.open(newline="") as stream:
        shift = list(csv.DictReader(stream))
    settings = json.loads(config_path.read_text())
    calibration = float(settings["valve_full_open_flow_m3_s"])
    if not math.isfinite(calibration) or calibration <= 0:
        raise ValueError("The valve calibration must be a positive, finite flow in m³/s.")
    inlet = [float(row["inlet_m3_s"]) for row in shift]
    base_flow = pump_flow(config, TARGET_M, PUMPS) - BASE_DEMAND_M3_S
    initial = (base_flow + inlet[0]) / INSTALLED_FLOW_M3_S
    valve = deque([initial, initial])
    level = TARGET_M
    for row, incoming in zip(shift, inlet):
        delivered_opening = valve.popleft()
        measured_flow = INSTALLED_FLOW_M3_S * delivered_opening
        requested_flow = base_flow + incoming + 0.20 * (level - TARGET_M)
        opening = min(1.0, max(0.0, requested_flow / calibration)) if row["mode"] == "auto" else initial
        valve.append(opening)
        net_flow = pump_flow(config, level, PUMPS) + incoming - BASE_DEMAND_M3_S - measured_flow
        level = next_level(config, level, net_flow)
        yield (row["tick"], row["mode"], level, opening, delivered_opening, measured_flow)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path)
    parser.add_argument("--config", type=Path, default=Path("valve.json"))
    args = parser.parse_args()
    writer = csv.writer(sys.stdout)
    writer.writerow(("tick", "mode", "level_m", "command_opening", "delivered_opening", "valve_flow_m3_s"))
    writer.writerows(replay(args.input, args.config))
'''

TICKET = """Tank T-20 / handover from Inez, afternoon shift lead

The outlet valve was changed at 09:00. In the morning we leave its opening in
manual. At 14:00 the rinse recipe selects automatic level control. By the next
round I can see the water climbing and falling again and again.

The integrator exported valve.json before the replacement. The valve bench
sheet from the mechanical crew is bench.csv. Position is a fraction and the
flow column gives m³/s at the rig's calibration pressure. The recipe, level
probe and two pumps stayed the same.

Replay afternoon.csv. Plot or scan level and valve position through the
manual-to-auto switch. Keep replay.py and the input capture as evidence.
The target is 1.25 m. In auto the full replay must stay inside 0.80–1.75 m,
settle within 0.05 m of target, and have at most 0.10 m of peak-to-peak
movement in the last 30 samples. Repair the valve configuration and rerun.
"""


def write_shift(path, seed, switch):
    rng = random.Random(seed)
    with path.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.writer(stream)
        writer.writerow(("tick", "mode", "inlet_m3_s"))
        for tick in range(96):
            load = 0.008 if tick < switch else 0.015 + rng.uniform(-0.0012, 0.0012)
            if switch + 22 <= tick < switch + 37:
                load += 0.006
            writer.writerow((tick, "manual" if tick < switch else "auto", f"{load:.7f}"))


def replay(folder, path):
    result = subprocess.run(
        [sys.executable, "replay.py", str(path)],
        cwd=folder, capture_output=True, text=True, check=False, timeout=10,
    )
    if result.returncode:
        raise ValueError("The tank replay must run with a valid valve.json and print its CSV trace.")
    rows = list(csv.DictReader(result.stdout.splitlines()))
    try:
        levels = [float(row["level_m"]) for row in rows if row["mode"] == "auto"]
    except (ValueError, KeyError) as exc:
        raise ValueError("Keep the trace fields and units so the level can be checked throughout auto.") from exc
    if len(rows) != 96 or len(levels) < 30 or not all(math.isfinite(level) for level in levels):
        raise ValueError("The full replay must include finite level measurements throughout auto.")
    return levels


def swing(levels):
    return max(levels[-30:]) - min(levels[-30:])


def start(folder: Path) -> dict:
    simulator = Path(__file__).resolve().parents[1] / "control/hydraulic_lab.py"
    shutil.copyfile(simulator, folder / "hydraulic_lab.py")
    (folder / "replay.py").write_text(REPLAY, encoding="utf-8")
    (folder / "valve.json").write_text('{"valve_full_open_flow_m3_s": 0.058}\n', encoding="utf-8")
    (folder / "bench.csv").write_text(
        "opening_fraction,valve_flow_m3_s\n0.2,0.0204\n0.48,0.04896\n0.75,0.0765\n",
        encoding="utf-8",
    )
    (folder / "ticket.txt").write_text(TICKET, encoding="utf-8")
    path = folder / "afternoon.csv"
    write_shift(path, 20, 16)
    return {"before_range_m": swing(replay(folder, path))}


def check(folder: Path, state: dict, note: dict[str, str]) -> None:
    if (folder / "replay.py").read_text(encoding="utf-8") != REPLAY:
        raise ValueError("Restore the original replay. Make the repair in the valve configuration.")
    simulator = Path(__file__).resolve().parents[1] / "control/hydraulic_lab.py"
    if (folder / "hydraulic_lab.py").read_bytes() != simulator.read_bytes():
        raise ValueError("Restore the original simulator so the replay still models the installed equipment.")
    with TemporaryDirectory(prefix="incident-m20-") as tmp:
        path = Path(tmp) / "shift.csv"
        for seed, switch in [(821, 12), (984, 21)]:
            write_shift(path, seed, switch)
            levels = replay(folder, path)
            if min(levels) < 0.80 or max(levels) > 1.75 or swing(levels) > 0.10 or abs(levels[-1] - 1.25) > 0.05:
                raise ValueError(
                    "Auto still leaves the operating band or fails to settle on a varied afternoon replay."
                )
        write_shift(path, 20, 16)
        after = swing(replay(folder, path))

    impact = note.get("impact", "")
    for label, expected in [("Before", state["before_range_m"]), ("After", after)]:
        match = re.search(rf"^\s*{label} range:\s*(\d+(?:\.\d+)?)\s*m\s*$", impact, re.M | re.I)
        if match is None or abs(float(match[1]) - expected) > 0.015:
            raise ValueError("In Impact give Before range and After range in m over the last 30 samples.")
