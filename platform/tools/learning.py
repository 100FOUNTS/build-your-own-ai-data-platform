"""Track checks, practice, notes and token usage for each exercise."""

from __future__ import annotations

import argparse
import fcntl
import json
import os
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from tempfile import NamedTemporaryFile

from catalog import KEYS, MODULES, check_targets, dependencies, exercise_key
from modes import get_mode
from modes import load as load_modes
from paths import ROLES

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
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def _module(state: dict, key: str) -> dict:
    return state.setdefault("modules", {}).setdefault(key, {})


def record_check(
    key: str | int, result: str, *, depth: str = "complete", failures=()
) -> None:
    key = exercise_key(key)
    check_targets(key, depth)
    if result not in ("pass", "fail"):
        raise ValueError("Check result must be pass or fail.")
    with update() as state:
        module = _module(state, key)
        field = "essential_check" if depth == "essential" else "check"
        module[field] = {"result": result, "at": timestamp()}
        for name in sorted(set(failures)):
            if name.startswith("test_") and name.isidentifier():
                counts = module.setdefault("test_failures", {})
                counts[name] = counts.get(name, 0) + 1


def clear_failures(key: str = "all") -> None:
    key = exercise_key(key, allow_all=True)
    with update() as state:
        for name, module in state.get("modules", {}).items():
            if key in (name, "all"):
                module.pop("test_failures", None)


def start(key: str | int) -> None:
    key = exercise_key(key)
    with update() as state:
        state["active"] = key
        _module(state, key)["last_touched"] = timestamp()


def hint(key: str | int) -> int:
    key = exercise_key(key)
    with update() as state:
        module = _module(state, key)
        level = module.get("hint_level", 0) + 1
        module["hint_level"] = level
    return level


def done(key: str | int, what: str) -> str | None:
    key = exercise_key(key)
    with update() as state:
        module = _module(state, key)
        module[PRACTICE_FIELDS[what]] = timestamp()
        check_passed = passed(module)
    if not check_passed:
        return "Practice recorded. You'll also need a passing check to master this exercise."
    return None


def undo(key: str | int, what: str) -> None:
    key = exercise_key(key)
    with update() as state:
        _module(state, key)[PRACTICE_FIELDS[what]] = None


def note(key: str | int, text: str) -> None:
    key = exercise_key(key)
    with update() as state:
        module = _module(state, key)
        notes = module.get("notes", [])[-9:]
        module["notes"] = [*notes, {"at": timestamp(), "text": text}]


def passed(module: dict) -> bool:
    return (module.get("check") or {}).get("result") == "pass"


def mastered(module: dict, mode: str) -> bool:
    return (
        not module.get("borrowed")
        and passed(module)
        and bool(module.get("questions"))
        and (mode != "walkthrough" or bool(module.get("your_turn")))
    )


def token_counts(module: dict) -> dict[str, int]:
    counts = module.get("tokens") or {}
    return {field: counts.get(field, 0) for field in TOKEN_FIELDS}


def show(key: str | int) -> str:
    key = exercise_key(key)
    state_modules = load().get("modules", {})
    module = state_modules.get(key, {})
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
    essential = module.get("essential_check")
    if essential:
        lines.append(f"Last Essential check: {essential['result']} at {essential['at']}")
    repeated = sorted(
        ((name, count) for name, count in module.get("test_failures", {}).items() if count > 1),
        key=lambda item: (-item[1], item[0]),
    )
    if repeated:
        lines.append("Repeated test failures (runs):")
        lines.extend(f"  {name}: {count}" for name, count in repeated)
    if module.get("borrowed"):
        lines.append(f"📦 Borrowed from {module['borrowed']['tag']}")
    incident = module.get("incident")
    if incident:
        lines.append(f"🔧 Incident: {incident['result']}")
    hint = dependency_hint(key, state_modules)
    if hint:
        lines.append(hint)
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
    borrowed = [key for key in KEYS if modules.get(key, {}).get("borrowed")]
    borrowed_label = f" 📦 Borrowed: {', '.join(borrowed)}." if borrowed else ""
    role = ROLES.get(state.get("role"))
    if role:
        candidates = role.order
    else:
        active = state.get("active")
        candidates = ([active] if active in KEYS else []) + [str(n) for n in MODULES if str(n) != active]
    for key in candidates:
        key = exercise_key(key)
        module = modules.get(key, {})
        mode = modes["modules"].get(key, modes["default"])
        if module.get("borrowed") or mastered(module, mode):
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
            step = (
                f"answer 2–3 comprehension questions (`/review {key}` asks them), "
                f"then `make learned N={key} WHAT=questions`"
            )
        else:
            step = (
                "do *Your turn (walkthrough mode)* in the guide alone, "
                f"then `make learned N={key} WHAT=your-turn`"
            )
        hint = dependency_hint(key, modules)
        return f"Suggested next: {exercise} — {step}." + (f" {hint}" if hint else "") + borrowed_label
    if role:
        return f"Suggested next: you reached the end of the {role.name} path." + borrowed_label
    if borrowed:
        return (
            "Suggested next: all modules mastered or borrowed — try a challenge: `make challenges`."
            + borrowed_label
        )
    return "Suggested next: all modules mastered — try a challenge: `make challenges`."


def dependency_hint(key: str, modules: dict) -> str:
    missing = [
        n
        for n in sorted(dependencies(key), key=int)
        if not passed(modules.get(n, {})) and not modules.get(n, {}).get("borrowed")
    ]
    if not missing:
        return ""
    names = ", ".join(missing)
    return f"Supporting code to check or borrow (no passing check or borrow recorded): {names}."


def path(role: str = "") -> str:
    if not role:
        return "\n".join(f"{slug:<24} {item.name}" for slug, item in ROLES.items())
    if role not in ROLES:
        raise ValueError(f"Unknown role {role!r}. Run make path to list roles.")
    with update() as state:
        state["role"] = role
    selected = ROLES[role]
    lines = [f"Path: {selected.name}", f"Build: {', '.join(selected.order)}"]
    if selected.borrow:
        lines.append(f"Supporting modules to borrow: {', '.join(selected.borrow)}")
    return "\n".join(lines)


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
        ("record-check", record_check),
        ("clear-failures", clear_failures),
        ("start", start),
        ("hint", hint),
        ("done", done),
        ("undo", undo),
        ("note", note),
        ("show", show),
        ("next", next),
        ("tokens", tokens),
        ("path", path),
    ):
        subcommand = commands.add_parser(command)
        subcommand.set_defaults(action=action)
        if command == "path":
            subcommand.add_argument("role", nargs="?", default="")
        elif command not in ("next", "tokens"):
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
