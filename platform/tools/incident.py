"""Start, check or reset an optional incident sandbox."""

from __future__ import annotations

import argparse
import fcntl
import json
import os
import re
import shutil
import subprocess
import sys
from contextlib import contextmanager
from importlib import import_module
from pathlib import Path

import learning

SCENARIO_DIR = Path(__file__).resolve().parents[1] / "incidents"
sys.path.insert(0, str(SCENARIO_DIR.parent))
SECTIONS = ("impact", "timeline", "root cause", "fix", "prevention")


def discover_scenarios() -> dict[str, str]:
    """Map each module number to its import name without loading any incident."""
    return {
        str(int(path.stem[1:])): f"incidents.{path.stem}"
        for path in sorted(SCENARIO_DIR.glob("m[0-9][0-9].py"))
        if path.is_file()
    }


@contextmanager
def sandbox_lock(directory: Path):
    if directory.is_symlink():
        raise ValueError("Use a local .incidents directory, not a symbolic link.")
    directory.mkdir(exist_ok=True)
    fd = os.open(directory, os.O_RDONLY)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        yield
    finally:
        os.close(fd)


def read_note(path: Path) -> dict[str, str]:
    if not path.is_file():
        raise ValueError(f"Write the incident note at {path.relative_to(learning.LEARNING_FILE.parent)}.")
    text = path.read_text(encoding="utf-8")
    headings = list(re.finditer(r"^#{1,6}[ \t]+([^\n]+)$", text, re.M))
    sections = {
        heading[1].strip().lower(): text[heading.end() : end.start() if end else len(text)].strip()
        for heading, end in zip(headings, [*headings[1:], None])
    }
    missing = []
    for name in SECTIONS:
        body = sections.get(name, "")
        words = re.findall(r"\b[\w-]+\b", body)
        if (
            len(words) < 4
            or len(set(words)) < 4
            or sum(map(len, words)) < 18
            or re.match(r"(?i)^\s*(?:todo|tbd|placeholder|fill in)\b", body)
        ):
            missing.append(name.title())
    if missing:
        raise ValueError("Add concrete observations to these note sections: " + ", ".join(missing) + ".")
    return sections


def record(key: str, result: str) -> None:
    with learning.update() as state:
        state.setdefault("modules", {}).setdefault(key, {})["incident"] = {
            "result": result,
            "at": learning.timestamp(),
        }


def run(action: str, key: str) -> None:
    key = key.lstrip("0") or "0"
    scenarios = discover_scenarios()
    if key not in scenarios:
        available = ", ".join(scenarios)
        raise ValueError(
            f"Incidents are available for N={available}." if available else "No incidents found."
        )
    scenario = import_module(scenarios[key])
    reset = getattr(scenario, "reset", None)
    root = learning.LEARNING_FILE.parent
    incident_id = f"m{int(key):02d}"
    directory = root / ".incidents"
    folder = directory / incident_id
    marker = folder / "state.json"
    with sandbox_lock(directory):
        if folder.is_symlink() or marker.is_symlink():
            raise ValueError("The incident folder and marker must be local files.")
        state = json.loads(marker.read_text(encoding="utf-8")) if marker.is_file() else None
        if action == "check":
            if state is None:
                raise ValueError(f"Start the scenario with make incident N={key}.")
            try:
                note = read_note(root / "notes" / f"incident_{incident_id}.md")
                scenario.check(folder, state, note)
            except (ValueError, OSError, subprocess.TimeoutExpired):
                record(key, "fail")
                raise
            record(key, "pass")
            print(f"🔧 Incident {key} passed.")
            return

        if action == "reset" and folder.exists():
            if reset is not None and state is not None:
                reset(state)
            shutil.rmtree(folder)
            state = None
            print("Reset the sandbox. Any incident note is still available in notes/.")
        if state is None:
            folder.mkdir()
            try:
                state = scenario.start(folder)
                marker.write_text(json.dumps(state) + "\n", encoding="utf-8")
            except BaseException:
                if reset is not None and state is not None:
                    reset(state)
                shutil.rmtree(folder)
                raise
            record(key, "started")

        print(scenario.SYMPTOM)
        print(scenario.WHERE)
        if scenario.SERVICES:
            print(f"Services: {', '.join(scenario.SERVICES)}.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("start", "check", "reset"))
    parser.add_argument("key")
    args = parser.parse_args()
    try:
        run(args.action, args.key)
    except (ValueError, OSError, subprocess.TimeoutExpired) as exc:
        parser.exit(2, f"error: {exc}\n")


if __name__ == "__main__":
    main()
