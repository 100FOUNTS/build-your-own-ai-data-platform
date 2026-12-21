"""Spoilers: this module builds and verifies the incident, including its cause."""

import hashlib
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

SYMPTOM = (
    "Service desk: the save button worked right after the operator's fix. "
    "At the next sync it went back to returning 500."
)
WHERE = "Sandbox: .incidents/m13. Run uv run python reconcile.py request, then read handoff.log."
SERVICES = ()
IMAGE = "registry.example.invalid/dispatch"
RECONCILER = '''import argparse
import os
import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def tick():
    env = {key: value for key, value in os.environ.items() if not key.startswith("GIT_")}
    env.update(GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull)
    image = subprocess.check_output(
        ["git", "--git-dir", str(ROOT / "deploy.git"), "show", "refs/heads/main:image.txt"],
        env=env, text=True, timeout=5,
    ).strip()
    (ROOT / "live-image.txt").write_text(image + "\\n", encoding="utf-8")
    print(f"synced main: {image}")


def request():
    image = (ROOT / "live-image.txt").read_text(encoding="utf-8").strip()
    if not image.startswith("registry.example.invalid/dispatch"):
        raise SystemExit("Unknown image: " + image)
    ref = image.removeprefix("registry.example.invalid/dispatch")
    if re.fullmatch(r":[a-z0-9-]+", ref):
        ref = (ROOT / "registry" / "tags" / ref[1:]).read_text(encoding="utf-8").strip()
    else:
        ref = ref.removeprefix("@")
    if not re.fullmatch(r"sha256:[0-9a-f]{64}", ref):
        raise SystemExit("Unknown release reference: " + ref)
    print((ROOT / "registry" / ref.removeprefix("sha256:")).read_text(encoding="utf-8").strip())


parser = argparse.ArgumentParser()
parser.add_argument("action", choices=("sync", "request"))
args = parser.parse_args()
if args.action == "sync":
    tick()
else:
    request()
'''


def git(work: Path, *args: str, check: bool = True) -> subprocess.CompletedProcess:
    env = {key: val for key, val in os.environ.items() if not key.startswith("GIT_")}
    env.update(
        GIT_CONFIG_NOSYSTEM="1",
        GIT_CONFIG_GLOBAL=os.devnull,
        GIT_CEILING_DIRECTORIES=str(work.parent.resolve()),
        GIT_ALLOW_PROTOCOL="file",
    )
    result = subprocess.run(
        ["git", "-c", "core.hooksPath=" + os.devnull, *args],
        cwd=work, env=env, text=True, capture_output=True, timeout=5, check=False,
    )
    if check and result.returncode:
        raise ValueError(f"git {args[0]} failed.\n{result.stderr.strip()}")
    return result


def reconcile(folder: Path, action: str) -> str:
    result = subprocess.run(
        [sys.executable, str(folder / "reconcile.py"), action],
        cwd=folder, text=True, capture_output=True, timeout=8, check=False,
    )
    if result.returncode:
        raise ValueError("The release could not be reconciled or served.\n" + result.stderr.strip())
    return result.stdout.strip()


def release(folder: Path, version: str, response: str) -> str:
    artifact = json.dumps({"version": version, "response": response}) + "\n"
    digest = hashlib.sha256(artifact.encode("utf-8")).hexdigest()
    (folder / "registry" / digest).write_text(response + "\n", encoding="utf-8")
    return "sha256:" + digest


def start(folder: Path) -> dict:
    (folder / "registry" / "tags").mkdir(parents=True)
    good = release(folder, "2.8.1", "200 saved")
    bad = release(folder, "2.8.2", "500 save failed")
    (folder / "registry" / "tags" / "previous").write_text(good + "\n", encoding="utf-8")
    (folder / "registry" / "tags" / "current").write_text(bad + "\n", encoding="utf-8")

    repo = folder / "work"
    repo.mkdir()
    remote = folder / "deploy.git"
    remote.mkdir()
    git(remote, "init", "--bare", "-b", "main")
    git(remote, "config", "receive.denyNonFastForwards", "true")
    git(remote, "config", "receive.denyDeletes", "true")
    git(repo, "init", "-b", "main")
    git(repo, "config", "user.name", "Dispatch release team")
    git(repo, "config", "user.email", "release@example.invalid")
    git(repo, "remote", "add", "origin", "../deploy.git")

    for tag, version in (("previous", "2.8.1"), ("current", "2.8.2")):
        (repo / "image.txt").write_text(f"{IMAGE}:{tag}\n", encoding="utf-8")
        git(repo, "add", "image.txt")
        git(repo, "commit", "-m", f"deploy: dispatch {version}")
    git(repo, "push", "-u", "origin", "main")
    tip = git(repo, "rev-parse", "HEAD").stdout.strip()

    (folder / "reconcile.py").write_text(RECONCILER, encoding="utf-8")
    live = folder / "live-image.txt"
    live.write_text(f"{IMAGE}@{good}\n", encoding="utf-8")
    repaired = reconcile(folder, "request")
    sync = reconcile(folder, "sync")
    broken = reconcile(folder, "request")
    (folder / "handoff.log").write_text(
        f"07:52  Build record: 2.8.1  {IMAGE}@{good}  Save smoke test passed.\n"
        f"08:04  Build record: 2.8.2  {IMAGE}@{bad}  Save smoke test failed.\n"
        f"08:07  Operator changed the live image. Save returned {repaired}.\n"
        f"08:08  Controller: {sync}. Save returned {broken}.\n",
        encoding="utf-8",
    )
    return {"tip": tip, "approved_image": f"{IMAGE}@{good}", "failed_image": f"{IMAGE}@{bad}"}


def check(folder: Path, state: dict, note: dict[str, str]) -> None:
    script = folder / "reconcile.py"
    if not script.is_file() or script.read_text(encoding="utf-8") != RECONCILER:
        raise ValueError("Keep the original controller running. Make the recovery in deployment Git.")
    remote = folder / "deploy.git"
    tip = "refs/heads/main"
    if git(remote, "merge-base", "--is-ancestor", state["tip"], tip, check=False).returncode:
        raise ValueError("Keep the inherited deployment history on main. Recover with a new commit.")
    if git(remote, "rev-parse", tip).stdout.strip() == state["tip"]:
        raise ValueError("Deployment Git still points at the incident commit. Publish a recovery to main.")
    if git(remote, "show", f"{tip}:image.txt").stdout.strip() != state["approved_image"]:
        raise ValueError("Deployment Git must pin the known-good build by its digest.")
    for key in ("denyNonFastForwards", "denyDeletes"):
        if git(remote, "config", "--bool", f"receive.{key}", check=False).stdout.strip() != "true":
            raise ValueError("Keep the remote's protections against rewriting deployment history.")

    with TemporaryDirectory(prefix="incident-m13-") as temp:
        probe = Path(temp)
        shutil.copytree(remote, probe / "deploy.git")
        shutil.copytree(folder / "registry", probe / "registry")
        shutil.copyfile(script, probe / script.name)
        for tag in (probe / "registry" / "tags").iterdir():
            tag.write_text(state["failed_image"].split("@", 1)[1] + "\n", encoding="utf-8")
        live = probe / "live-image.txt"
        live.write_text(state["failed_image"] + "\n", encoding="utf-8")
        for _ in range(2):
            reconcile(probe, "sync")
            if live.read_text(encoding="utf-8").strip() != state["approved_image"]:
                raise ValueError("A fresh sync did not restore the approved digest after live drift.")
            if reconcile(probe, "request") != "200 saved":
                raise ValueError("The reconciled release still fails the save request.")
