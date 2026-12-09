"""Track checks, practice, notes and token usage for each exercise."""

from __future__ import annotations

import argparse
import fcntl
import json
import os
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from tempfile import NamedTemporaryFile

from modes import KEYS, _key, get_mode
from modes import load as load_modes

LEARNING_FILE = Path(__file__).resolve().parents[2] / "learning.json"
PRACTICE_FIELDS = {"questions": "questions", "your-turn": "your_turn"}
TOKEN_FIELDS = ("input", "output", "cache_read", "cache_write")


def load() -> dict:
    """Read progress; an absent file starts with empty progress."""
    try:
        state = json.loads(LEARNING_FILE.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}
    if not isinstance(state, dict) or not isinstance(state.get("modules", {}), dict):
        raise ValueError("learning.json must contain an object with a modules object.")
    return state


@contextmanager
def update(*, blocking: bool = True):
    """Serialize read-modify-write operations across an atomic replacement."""
    path = LEARNING_FILE
    # The directory has a stable inode across replacements and needs no lock file.
    directory = os.open(path.parent, os.O_RDONLY)
    try:
        fcntl.flock(directory, fcntl.LOCK_EX if blocking else fcntl.LOCK_EX | fcntl.LOCK_NB)
        state = load()
        original = json.dumps(state, indent=2)
        yield state
        updated = json.dumps(state, indent=2)
        if updated != original:
            with NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False) as temp:
                temp_path = Path(temp.name)
                try:
                    temp.write(updated + "\n")
                    temp.close()
                    temp_path.replace(path)
                finally:
                    temp_path.unlink(missing_ok=True)
    finally:
        os.close(directory)


def timestamp() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds").replace("+00:00", "Z")


def _module(state: dict, key: str) -> dict:
    return state.setdefault("modules", {}).setdefault(key, {})


def record_check(key: str | int, result: str) -> None:
    key = _key(key)
    if result not in ("pass", "fail"):
        raise ValueError("Check result must be pass or fail.")
    with update() as state:
        _module(state, key)["check"] = {"result": result, "at": timestamp()}


def start(key: str | int) -> None:
    key = _key(key)
    with update() as state:
        state["active"] = key
        _module(state, key)["last_touched"] = timestamp()


def hint(key: str | int) -> int:
    key = _key(key)
    with update() as state:
        module = _module(state, key)
        level = module.get("hint_level", 0) + 1
        module["hint_level"] = level
    return level


def done(key: str | int, what: str) -> str | None:
    key = _key(key)
    with update() as state:
        module = _module(state, key)
        module[PRACTICE_FIELDS[what]] = timestamp()
        check_passed = passed(module)
    if not check_passed:
        return "Practice recorded. You'll also need a passing check to master this exercise."
    return None


def undo(key: str | int, what: str) -> None:
    key = _key(key)
    with update() as state:
        _module(state, key)[PRACTICE_FIELDS[what]] = None


def note(key: str | int, text: str) -> None:
    key = _key(key)
    with update() as state:
        module = _module(state, key)
        notes = module.get("notes", [])[-9:]
        module["notes"] = [*notes, {"at": timestamp(), "text": text}]


def passed(module: dict) -> bool:
    return (module.get("check") or {}).get("result") == "pass"


def mastered(module: dict, mode: str) -> bool:
    return passed(module) and bool(module.get("questions")) and (
        mode != "walkthrough" or bool(module.get("your_turn"))
    )


def token_counts(module: dict) -> dict[str, int]:
    counts = module.get("tokens") or {}
    return {field: counts.get(field, 0) for field in TOKEN_FIELDS}


def show(key: str | int) -> str:
    key = _key(key)
    module = load().get("modules", {}).get(key, {})
    mode = get_mode(key)
    check = module.get("check")
    lines = [
        f"{'Challenge' if key.startswith('R') else 'Module'} {key} [{mode}]",
        f"Last check: {check['result']} at {check['at']}" if check else "Last check: not run",
        f"Hint level: {module.get('hint_level', 0)}",
        f"Questions: {module.get('questions') or 'pending'}",
        f"Your turn: {module.get('your_turn') or 'pending'}",
        f"Mastered: {'yes 🎓' if mastered(module, mode) else 'no'}",
    ]
    notes = module.get("notes", [])[-3:]
    lines.append("Recent notes:" if notes else "Recent notes: none")
    lines.extend(f"  {item['at']}  {item['text']}" for item in notes)
    counts = ", ".join(f"{field} {count:,}" for field, count in token_counts(module).items())
    lines.append(f"Tokens: {counts}")
    return "\n".join(lines)


def next() -> str:
    state = load()
    modules = state.get("modules", {})
    modes = load_modes()
    active = state.get("active")
    candidates = [active] if active else []
    candidates.extend(key for key in KEYS if key != active and not key.startswith("R"))
    for key in candidates:
        key = _key(key)
        module = modules.get(key, {})
        mode = modes["modules"].get(key, modes["default"])
        if mastered(module, mode):
            continue
        exercise = f"{'challenge' if key.startswith('R') else 'module'} {key}"
        check = f"make challenge-{key[1:]}" if key.startswith("R") else f"make check-{key}"
        if (module.get("check") or {}).get("result") == "fail" and module.get("hint_level", 0) > 0:
            step = f"fix what failed and re-run `{check}` (or `/hint {key}`)"
        elif not passed(module):
            build = {
                "solo": "build it from What/Contract/Done when",
                "guided": f"continue with Claude: `/module {key}` (or `/hint {key}` if stuck)",
                "walkthrough": f"build it with Claude: `/module {key}`",
            }[mode]
            step = f"{build}, then `{check}`"
        elif not module.get("questions"):
            step = (f"answer 2–3 comprehension questions (`/review {key}` asks them), "
                    f"then `make learned N={key} WHAT=questions`")
        else:
            step = ("do *Your turn (walkthrough mode)* in the guide alone, "
                    f"then `make learned N={key} WHAT=your-turn`")
        return f"Suggested next: {exercise} — {step}."
    return "Suggested next: all modules mastered — try a challenge: `make challenges`."


def tokens() -> str:
    modules = load().get("modules", {})
    columns = ("Input", "Output", "Cache read", "Cache write", "Total")
    lines = [f"{'Module':<8}" + "".join(f"{column:>13}" for column in columns)]
    totals = dict.fromkeys(TOKEN_FIELDS, 0)
    for key in (*KEYS, "Total"):
        counts = totals if key == "Total" else token_counts(modules.get(key, {}))
        values = (*counts.values(), sum(counts.values()))
        lines.append(f"{key:<8}" + "".join(f"{value:>13,}" for value in values))
        if key != "Total":
            for field, count in counts.items():
                totals[field] += count
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    for command, action in (
        ("record-check", record_check), ("start", start), ("hint", hint), ("done", done),
        ("undo", undo), ("note", note), ("show", show), ("next", next), ("tokens", tokens),
    ):
        subcommand = commands.add_parser(command)
        subcommand.set_defaults(action=action)
        if command not in ("next", "tokens"):
            subcommand.add_argument("key")
        if command == "record-check":
            subcommand.add_argument("result", choices=("pass", "fail"))
        if command in ("done", "undo"):
            subcommand.add_argument("what", choices=PRACTICE_FIELDS)
        if command == "note":
            subcommand.add_argument("text")
    args = vars(parser.parse_args())
    action = args.pop("action")
    args.pop("command")
    try:
        result = action(**args)
    except (ValueError, OSError) as exc:
        parser.exit(2, f"error: {exc}\n")
    if result is not None:
        print(result)


if __name__ == "__main__":
    main()
