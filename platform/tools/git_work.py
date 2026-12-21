"""Make local exercise snapshots and borrow files from them."""

from __future__ import annotations

import argparse
import os
import re
import stat
import subprocess
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from tempfile import TemporaryDirectory

import learning
from catalog import CHALLENGES, EXERCISES, REPO_TOOLS_WORKFLOW, exercise_key

MAIN = "refs/heads/main"
SOLUTION = "refs/heads/solution"
REMOTE_SOLUTION = "refs/remotes/origin/solution"
PRIVATE_KEY = re.compile(rb"-----BEGIN [A-Z0-9 ]*PRIVATE KEY(?: BLOCK)?-----")
# These baseline files may be referenced by Git trees. Never inspect their blobs.
RESTRICTED = (
    "checks/_heldout.jsonl",
    "checks/_plt02_heldout.jsonl",
    ".claude/commands/client-plt02.md",
    ".opencode/command/client-plt02.md",
    "checks/plt02_fixtures/",
    "platform/plt02/cmms/",
)


def git(*args: str, data: bytes | None = None, index: Path | None = None, ok=(0,)) -> bytes:
    env = None if index is None else {**os.environ, "GIT_INDEX_FILE": os.fspath(index)}
    result = subprocess.run(["git", *args], input=data, capture_output=True, env=env, check=False)
    if result.returncode not in ok:
        raise ValueError(result.stderr.decode(errors="replace").strip() or f"git {args[0]} failed.")
    return result.stdout


@dataclass(frozen=True)
class Entry:
    mode: bytes
    oid: bytes

    def read(self) -> bytes:
        return git("cat-file", "blob", self.oid.decode())


def tree(ref: str) -> dict[str, Entry]:
    entries = {}
    for record in git("ls-tree", "-r", "-z", ref).split(b"\0"):
        if record:
            header, path = record.split(b"\t", 1)
            mode, _, oid = header.split()
            entries[os.fsdecode(path)] = Entry(mode, oid)
    return entries


def path_list(names) -> bytes:
    return b"".join(os.fsencode(name) + b"\0" for name in names)


def ref(name: str) -> str:
    return git("rev-parse", "--verify", "--quiet", name, ok=(0, 1)).decode().strip()


def snapshot_name(key: str) -> str:
    prefix, number = ("r", key[1:]) if key.startswith("R") else ("m", key)
    return f"solution-{prefix}{int(number):02d}"


def work_branch(name: str) -> None:
    if not name or name.startswith("-") or name in ("main", "solution", "HEAD"):
        raise ValueError("Choose a personal branch name. Use make work-branch NAME=my-work.")
    git("check-ref-format", f"refs/heads/{name}")
    if ref(f"refs/heads/{name}"):
        git("switch", "--", name)
    else:
        if not ref(MAIN):
            raise ValueError("Create the main branch first, then run make work-branch NAME=my-work.")
        git("switch", "-c", name, MAIN)
    git("config", "--local", "learn.branch", name)
    print(f"Work branch: {name}")


def restricted(path: str) -> bool:
    return any(path.startswith(item) if item.endswith("/") else path == item for item in RESTRICTED)


def environment_file(path: str) -> bool:
    parts = PurePosixPath(path.lower()).parts
    name = parts[-1]
    return (
        any(part in {".aws", ".ssh", ".secrets", ".env", "secrets"} for part in parts)
        or any(part.startswith((".env.", ".secrets.")) for part in parts)
        or name.startswith("credentials.")
        or name in {"secrets.json", "secrets.yaml", "secrets.yml", "secrets.toml"}
        or name.endswith((".env", ".tfvars", ".tfvars.json"))
        or name in {".envrc", ".netrc", ".npmrc", ".pypirc", "kubeconfig", "credentials"}
    )


def private(path: str) -> bool:
    return (
        path.startswith(("notes/", ".incidents/"))
        or path in {"learning.json", "modes.json"}
        or environment_file(path)
    )


def ignored(names: set[str]) -> set[str]:
    data = git("check-ignore", "--no-index", "-z", "--stdin", data=path_list(names), ok=(0, 1))
    return {os.fsdecode(name) for name in data.split(b"\0") if name}


def check_snapshot(entries: dict[str, Entry], baseline: dict[str, Entry]) -> None:
    for name, entry in entries.items():
        if private(name) and entry != baseline.get(name):
            raise ValueError(f"Snapshot contains a private path: {name}. Remove it and retry.")
        if restricted(name):
            if entry != baseline.get(name):
                raise ValueError(f"Restore the starter copy of {name} before saving.")
            continue
        filename = PurePosixPath(name).name.lower()
        if filename.endswith((".key", ".p12", ".pfx")) or filename in {
            "id_rsa",
            "id_ed25519",
            "id_ecdsa",
            "id_dsa",
        }:
            raise ValueError(f"Possible private key in {name}. Remove it, commit, then retry.")
        if entry.mode != b"160000" and PRIVATE_KEY.search(entry.read()):
            raise ValueError(f"Possible private key in {name}. Remove it, commit, then retry.")


def write_tree(index: Path, base: str, remove=(), overlay: dict[str, Entry] | None = None) -> str:
    git("read-tree", base, index=index)
    if remove:
        git("update-index", "--force-remove", "-z", "--stdin", data=path_list(remove), index=index)
    if overlay:
        records = b"".join(
            entry.mode + b" " + entry.oid + b"\t" + os.fsencode(name) + b"\0"
            for name, entry in overlay.items()
        )
        git("update-index", "-z", "--index-info", data=records, index=index)
    return git("write-tree", index=index).decode().strip()


def commit(tree_oid: str, parent: str, message: str) -> str:
    args = ("-p", parent) if parent else ()
    return git("commit-tree", tree_oid, *args, "-m", message).decode().strip()


def require_clean() -> None:
    if git("status", "--porcelain=v1", "-z", "--untracked-files=all"):
        raise ValueError(
            "Working tree is dirty. Run git status, then commit your work or stash it and retry."
        )


def solution_checked_out() -> bool:
    return f"branch {SOLUTION}".encode() in git("worktree", "list", "--porcelain", "-z").split(b"\0")


def save(key: str, force: str = "") -> None:
    key = exercise_key(key)
    module_states = learning.load().get("modules", {})
    if not learning.passed(module_states.get(key, {})):
        check = f"make challenge-{key[1:]}" if key.startswith("R") else f"make check-{key}"
        raise ValueError(f"No passing last check for {key}. Run {check} and get it green, then retry.")
    require_clean()
    main = ref(MAIN)
    if not main:
        raise ValueError("Create the main branch before saving, then retry.")
    head = ref("HEAD")
    tag = snapshot_name(key)
    tag_ref = f"refs/tags/{tag}"
    tag_old = ref(tag_ref)
    if tag_old and force != "1":
        raise ValueError(f"Tag {tag} already exists. Use make save N={key} FORCE=1 to replace it.")
    solution_old = ref(SOLUTION)
    solution_base = solution_old or ref(REMOTE_SOLUTION)
    skip_solution = solution_checked_out()

    entries = tree(head)
    baseline = tree(main)
    paths = entries.keys() | baseline.keys()
    excluded = ignored(paths) | {name for name in paths if private(name)}
    excluded.add(REPO_TOOLS_WORKFLOW)
    with TemporaryDirectory(prefix="learn-index-") as temp:
        snapshot_tree = write_tree(
            Path(temp) / "snapshot",
            head,
            remove=(entries.keys() & excluded) - baseline.keys(),
            overlay={
                name: baseline[name]
                for name in baseline.keys() & excluded
                if baseline[name] != entries.get(name)
            },
        )
        saved = tree(snapshot_tree)
        check_snapshot(saved, baseline)
        snapshot = commit(snapshot_tree, main, f"chore: save {tag}")
        solution = ""
        if not skip_solution:
            unpassed = [
                challenge
                for n, challenge in CHALLENGES.items()
                if not learning.passed(module_states.get(f"R{n}", {}))
            ]
            solution_parent = solution_base or main
            reference = tree(solution_parent)
            protected = {name for name in reference if any(item.owns(name) for item in unpassed)}
            overlay = {
                name: entry
                for name, entry in saved.items()
                if name not in protected and (entry != baseline.get(name) or name not in reference)
            }
            deleted = (baseline.keys() - saved.keys()) - protected
            combined = write_tree(Path(temp) / "solution", solution_parent, remove=deleted, overlay=overlay)
            solution = commit(combined, solution_parent, f"chore: add {tag} to solution")

    require_clean()
    zero = "0" * len(head)
    updates = [f"update {tag_ref} {snapshot} {tag_old or zero}\n"]
    if solution and not solution_checked_out():
        updates.append(f"update {SOLUTION} {solution} {solution_old or zero}\n")
    git("update-ref", "--stdin", data="".join(updates).encode())
    print(f"Saved {tag}.")
    if len(updates) == 2:
        print("Advanced the local solution branch.")
    else:
        print("Skipped the solution branch because it is checked out in a worktree.")


def borrow(key: str) -> None:
    key = exercise_key(key)
    if key.startswith("R"):
        raise ValueError("Borrow takes a module number. See make path for supporting modules.")
    tag = snapshot_name(key)
    source = ref(f"refs/tags/{tag}")
    if not source:
        raise ValueError(f"No local tag {tag}. Use /mode {key} walkthrough as an alternative.")
    exercise = EXERCISES[key]
    files = {
        name: entry
        for name, entry in tree(source).items()
        if exercise.owns(name)
        and PurePosixPath(name).name != ".gitkeep"
        and not private(name)
        and not restricted(name)
    }
    if not files:
        raise ValueError(f"{tag} has no files owned by module {key}. Use /mode {key} walkthrough.")
    written = []
    directories = []
    try:
        with learning.update() as state:
            missing = []
            conflicts = []
            for name, entry in files.items():
                path = Path(name)
                if any(part.casefold() in {".git", ".."} for part in path.parts):
                    conflicts.append(name)
                elif any(
                    parent.is_symlink() or (parent.exists() and not parent.is_dir())
                    for parent in path.parents
                ):
                    conflicts.append(name)
                elif entry.mode not in {b"100644", b"100755"} or path.is_symlink():
                    conflicts.append(name)
                elif not path.exists():
                    missing.append((path, entry))
                elif (
                    not path.is_file()
                    or bool(path.stat().st_mode & stat.S_IXUSR) != (entry.mode == b"100755")
                    or path.read_bytes() != entry.read()
                ):
                    conflicts.append(name)
            if conflicts:
                raise ValueError(
                    "Borrow would overwrite or cannot copy these paths. No files copied:\n  "
                    + "\n  ".join(sorted(conflicts))
                )
            for path, entry in missing:
                for parent in reversed(path.parents):
                    if not parent.exists():
                        parent.mkdir()
                        directories.append(parent)
                with path.open("xb") as output:
                    written.append(path)
                    output.write(entry.read())
                if entry.mode == b"100755":
                    path.chmod(path.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
            state.setdefault("modules", {}).setdefault(key, {})["borrowed"] = {
                "tag": tag,
                "at": learning.timestamp(),
            }
    except (OSError, ValueError):
        for path in reversed(written):
            path.unlink()
        for parent in reversed(directories):
            if not any(parent.iterdir()):
                parent.rmdir()
        raise
    print(f"📦 Borrowed module {key} from {tag}. Added {len(written)} file(s).")
    if key == "16":
        print("Regenerate module 16 artifacts (see guide/16_llm_finetuning.md). Run ollama serve if needed:")
        for command in (
            "uv sync --group llm",
            "ollama pull qwen3:0.6b",
            "make up-lake",
            "make llm-data",
            "make llm-train",
            "make llm-eval",
        ):
            print(f"  {command}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    for name, action, argument in (
        ("work-branch", work_branch, "name"),
        ("save", save, "key"),
        ("borrow", borrow, "key"),
    ):
        command = commands.add_parser(name)
        command.set_defaults(action=action)
        command.add_argument(argument)
        if name == "save":
            command.add_argument("--force", default="")
    args = vars(parser.parse_args())
    action = args.pop("action")
    args.pop("command")
    try:
        action(**args)
    except (OSError, ValueError) as exc:
        parser.exit(2, f"error: {exc}\n")


if __name__ == "__main__":
    main()
