"""List, start or check an area capstone."""

from __future__ import annotations

import argparse
import re
import shlex
import subprocess
from pathlib import Path

import learning

AREAS = {
    "data": "Take over a feed and publish a trusted dataset.",
    "models": "Recommend whether to replace the current model.",
    "applications": "Ship a read-only assistant feature with evals and permissions.",
    "platform": "Make an inherited service operable and secure.",
    "industrial": "Run a model offline beside a simulated machine.",
}
DOCUMENTS = {
    "README.md": ("Handoff", ("Scope", "Reproduce", "Result and limits")),
    "DECISION.md": ("Decision record", ("Context", "Options", "Decision", "Consequences")),
    "DEMO.md": ("Demo script", ("Setup", "Walkthrough", "Failure and recovery")),
    "EVIDENCE.md": ("Evidence index", ("Evidence",)),
}
COMMAND_TIMEOUT = 60
PLACEHOLDER = re.compile(
    r"\b(?:TODO|TBD|TBC|FIXME|TKTK|PLACEHOLDER)\b|(?i:\blorem ipsum\b)"
    r"|[<\[](?i:(?:your|insert|replace|enter|fill in|write|describe)\b)[^\n>\]]*[>\]]"
    r"|^[ \t>*-]*(?i:todo\b|tbd\b|tbc\b|fixme\b|placeholder\b|fill in\b|to be (?:added|filled in)\b"
    r"|(?:add|write|insert|describe)\b[^\n]*\bhere\b|(?:\.{3}|…|\?{3})[ \t]*$)",
    re.M,
)
NON_PROSE = re.compile(
    r"<!--.*?(?:-->|\Z)|^ {0,3}(`{3,}|~{3,})[^\n]*\n.*?(?:^ {0,3}\1[ \t]*$|\Z)", re.M | re.S
)
SECTION = re.compile(r"^ {0,3}##[ \t]+(.+)$", re.M)
HEADING = re.compile(r"^ {0,3}#{1,6}[ \t]+.*$", re.M)
EVIDENCE_ENTRY = re.compile(r"- (file|command):\s+(.+)")


def list_areas() -> None:
    for area, summary in AREAS.items():
        print(f"{area:<13} {summary} (guide/capstones/{area}.md)")


def capstone_folder(root: Path, area: str) -> Path:
    directory = root / "capstones"
    folder = directory / area
    if directory.is_symlink() or folder.is_symlink():
        raise ValueError("Use local directories for capstones and its area folder.")
    return folder


def start(area: str) -> None:
    root = learning.LEARNING_FILE.parent
    folder = capstone_folder(root, area)
    folder.mkdir(parents=True, exist_ok=True)
    for name, (title, headings) in DOCUMENTS.items():
        path = folder / name
        try:
            with path.open("x", encoding="utf-8") as file:
                file.write(f"# {title}\n\n" + "\n\n".join(f"## {heading}" for heading in headings) + "\n")
        except FileExistsError:
            if path.is_symlink() or not path.is_file():
                raise ValueError(f"Use a regular file at {path.relative_to(root)}.") from None
    print(f"Templates ready in {folder.relative_to(root)}/. Brief: guide/capstones/{area}.md")


def check_sections(name: str, document: str, required: tuple[str, ...]) -> list[str]:
    prose = NON_PROSE.sub("\n", document)
    headings = list(SECTION.finditer(prose))
    required_titles = {title.casefold(): title for title in required}
    sections = {}
    errors = []
    for heading, end in zip(headings, [*headings[1:], None]):
        title = heading[1].strip().casefold()
        if title in sections and title in required_titles:
            errors.append(f"{name} repeats the {required_titles[title]} heading.")
        sections[title] = prose[heading.end() : end.start() if end else len(prose)]
    for key, title in required_titles.items():
        body = HEADING.sub("", sections.get(key, ""))
        words = re.findall(r"\b[^\W\d_]+\b", body.casefold())
        if len(set(words)) < 4 or sum(map(len, words)) < 18:
            errors.append(f"{name} needs concrete text under {title}.")
    return errors


def file_evidence(root: Path, value: str) -> None:
    path = Path(value)
    try:
        target = (root / path).resolve()
    except RuntimeError as exc:
        raise ValueError("file path could not be resolved") from exc
    if path.is_absolute() or not target.is_relative_to(root):
        raise ValueError("use a file path relative to and inside the repository")
    if not target.is_file():
        raise ValueError(f"file does not exist or is not a regular file: {value}")


def read_evidence(document: str, root: Path) -> tuple[list[tuple[str, list[str]]], list[str]]:
    commands = []
    errors = []
    entries = 0
    for number, line in enumerate(document.splitlines(), 1):
        line = line.strip()
        if not line or line in {"# Evidence index", "## Evidence"}:
            continue
        location = f"EVIDENCE.md:{number}"
        match = EVIDENCE_ENTRY.fullmatch(line)
        if not match:
            errors.append(f"{location}: use '- file: path' or '- command: program arguments'.")
            continue
        entries += 1
        kind, value = match.groups()
        try:
            if kind == "file":
                file_evidence(root, value)
            else:
                argv = shlex.split(value)
                if not argv or not argv[0].strip() or any("\0" in arg for arg in argv):
                    raise ValueError("enter a command with an executable name")
                commands.append((location, argv))
        except (OSError, ValueError) as exc:
            errors.append(f"{location}: {exc}.")
    if not entries:
        errors.append("EVIDENCE.md needs at least one file or command entry.")
    return commands, errors


def read_handoff(folder: Path, root: Path) -> tuple[list[tuple[str, list[str]]], list[str]]:
    commands = []
    errors = []
    for name, (_title, headings) in DOCUMENTS.items():
        path = folder / name
        if path.is_symlink() or not path.is_file():
            errors.append(
                f"{name} is missing or is not a regular file. Run start to restore missing templates."
            )
            continue
        try:
            document = path.read_text(encoding="utf-8")
        except (OSError, ValueError) as exc:
            errors.append(f"Could not read {name} as UTF-8: {exc}.")
            continue
        if PLACEHOLDER.search(document):
            errors.append(f"{name} contains placeholder text. Replace it with your own evidence or prose.")
        if name == "EVIDENCE.md":
            commands, evidence_errors = read_evidence(document, root)
            errors.extend(evidence_errors)
        else:
            errors.extend(check_sections(name, document, headings))
    return commands, errors


def run_commands(root: Path, commands: list[tuple[str, list[str]]]) -> list[str]:
    errors = []
    for location, argv in commands:
        print(f"Running {location}: {shlex.join(argv)}", flush=True)
        try:
            result = subprocess.run(
                argv, cwd=root, stdin=subprocess.DEVNULL, check=False, timeout=COMMAND_TIMEOUT
            )
        except subprocess.TimeoutExpired:
            errors.append(f"{location}: timed out after {COMMAND_TIMEOUT} seconds.")
        except OSError as exc:
            errors.append(f"{location}: could not start the command: {exc}.")
        else:
            if result.returncode != 0:
                errors.append(f"{location}: command returned exit code {result.returncode}.")
    return errors


def check(area: str, run: bool) -> None:
    print("Form and evidence only. Use the brief's rubric to assess the quality of the work.", flush=True)
    root = learning.LEARNING_FILE.parent.resolve()
    passed = False
    try:
        commands, errors = read_handoff(capstone_folder(root, area), root)
        if run and not errors:
            errors = run_commands(root, commands)
        if errors:
            raise ValueError("\n".join(errors))
        passed = True
    finally:
        with learning.update() as state:
            state.setdefault("capstones", {})[area] = {
                "result": "pass" if passed else "fail",
                "at": learning.timestamp(),
                "run": run,
            }
    print(f"Capstone {area} passed the form check.")
    if not commands:
        print("No evidence commands listed.")
    elif run:
        print(
            "1 evidence command passed."
            if len(commands) == 1
            else f"{len(commands)} evidence commands passed."
        )
    else:
        print(f"{len(commands)} evidence commands listed; none run. Use --run to verify them.")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("list", help="List the areas and their briefs.")
    commands.add_parser("start", help="Create empty handoff templates.").add_argument("area", choices=AREAS)
    checker = commands.add_parser("check", help="Check the handoff's form and evidence.")
    checker.add_argument("area", choices=AREAS)
    checker.add_argument(
        "--run", action="store_true", help="Run the evidence commands and check their exit codes."
    )
    args = parser.parse_args()
    try:
        if args.command == "list":
            list_areas()
        elif args.command == "start":
            start(args.area)
        else:
            check(args.area, args.run)
    except (ValueError, OSError) as exc:
        parser.exit(2, f"error: {exc}\n")


if __name__ == "__main__":
    main()
