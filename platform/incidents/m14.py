"""Spoilers: this module builds and verifies the alert delivery incident."""

import json
import re
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

SYMPTOM = "On-call ticket: high-risk alert AL-4817 was visible in the API but never reached the engineer."
WHERE = "Sandbox: .incidents/m14. Read captured/ and run uv run python replay.py alerts.json."
SERVICES = ()

ROUTING = '''def for_engineer(event):
    return event["severity"] == "HIGH"
'''

REPLAY = '''import argparse
import json
from datetime import datetime, timedelta
from pathlib import Path

from routing import for_engineer

CLOCKS = {"api": 91, "broker": -45, "router": 27, "inbox": -18}


def replay(events, logs):
    def record(service, action, event, elapsed):
        if logs is not None:
            when = datetime(2026, 3, 4, 6, 0) + timedelta(seconds=CLOCKS[service] + elapsed)
            with (logs / f"{service}.log").open("a", encoding="utf-8") as stream:
                print(
                    f"{when.isoformat()} {action} id={event['id']} severity={event['severity']}",
                    file=stream,
                )

    deliveries = []
    for index, event in enumerate(events):
        elapsed = index * 19
        record("api", "accepted", event, elapsed)
        record("broker", "published", event, elapsed + 1)
        record("router", "received", event, elapsed + 2)
        if for_engineer(event):
            record("router", "forwarded", event, elapsed + 3)
            deliveries.append(event)
            record("inbox", "delivered", event, elapsed + 4)
    return deliveries


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("input", type=Path)
    parser.add_argument("--logs", type=Path)
    args = parser.parse_args()
    if args.logs is not None:
        args.logs.mkdir(exist_ok=False)
    print(json.dumps(replay(json.loads(args.input.read_text(encoding="utf-8")), args.logs)))
'''


def events(first_id: int, severities: tuple[str, ...]) -> list[dict]:
    return [
        {"id": f"AL-{first_id + i}", "asset": f"PRESS-{i + 4}", "severity": level}
        for i, level in enumerate(severities)
    ]


def replay(folder: Path, path: Path, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, "replay.py", str(path), *args],
        cwd=folder,
        capture_output=True,
        check=False,
        timeout=10,
    )


def start(folder: Path) -> dict:
    files = {
        "routing.py": ROUTING,
        "replay.py": REPLAY,
        "alerts.json": json.dumps(
            events(4815, ("HIGH", "LOW", "high", "MEDIUM", "High", "HIGH", "high", "LOW")),
            indent=2,
        ),
        "ticket.txt": (
            "06:05 shift handover from Kim, on-call engineer\n"
            "The control room saw AL-4817. I never got it in my inbox. Please check the rest "
            "of the capture before I tell Dispatch it was a one-off.\n\n"
            "Capture covers one complete batch, from acceptance through delivery. Each log "
            "uses its host's wall clock. The feed treats severity words as case-insensitive. "
            "The engineer's inbox gets high alerts only, once each, with the original fields.\n"
        ),
    }
    for name, content in files.items():
        (folder / name).write_text(content, encoding="utf-8")
    result = replay(folder, folder / "alerts.json", "--logs", "captured")
    if result.returncode:
        raise ValueError("Could not capture the alert replay.")
    return {}


def check(folder: Path, state: dict, note: dict[str, str]) -> None:
    batch = events(7324, ("medium", "HiGh", "LOW", "HIGH", "high", "Medium", "High"))
    with TemporaryDirectory(prefix="incident-m14-") as tmp:
        path = Path(tmp) / "alerts.json"
        path.write_text(json.dumps(batch), encoding="utf-8")
        result = replay(folder, path)
    try:
        delivered = json.loads(result.stdout)
        if not isinstance(delivered, list) or any(not isinstance(row, dict) for row in delivered):
            raise ValueError()
    except ValueError as exc:
        raise ValueError("The replay must print a JSON list of delivered alerts.") from exc
    expected = [batch[i] for i in (1, 3, 4, 6)]
    if result.returncode or sorted(delivered, key=lambda row: str(row.get("id"))) != expected:
        raise ValueError("The engineer's inbox should receive each high alert once, with its original fields.")

    impact = note.get("impact", "")
    count = re.findall(r"^\s*Missing alerts:\s*([0-9]+)\b", impact, re.M | re.I)
    id_lines = re.findall(r"^\s*Missing IDs:\s*(.+)$", impact, re.M | re.I)
    ids = re.findall(r"\bAL-[0-9]+\b", " ".join(id_lines), re.I)
    if count != ["3"] or sorted(alert_id.upper() for alert_id in ids) != ["AL-4817", "AL-4819", "AL-4821"]:
        raise ValueError("In Impact, reconcile the count and IDs of the missing alerts across the capture.")
