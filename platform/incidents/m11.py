"""Spoilers: this module builds and verifies the incident, including its cause."""

import hashlib
import json
import os
import shutil
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

SYMPTOM = (
    "Storage review: the plan for a folder tidy-up wants to replace the archive that holds "
    "the plant's work-order history. Operations has paused the change."
)
WHERE = "Sandbox: .incidents/m11/archive. Run tofu plan there to reproduce the proposed replacement."
SERVICES = ()
OLD_ADDRESS = "terraform_data.history"
NEW_ADDRESS = "module.archive.terraform_data.history"
STATE_FILE = "terraform.tfstate"
VARIABLE = 'variable "manifest" { type = string }\n'
ORIGINAL = VARIABLE + """
resource "terraform_data" "history" {
  input = var.manifest
}
"""
REFACTORED = VARIABLE + """
module "archive" {
  source   = "./archive"
  manifest = var.manifest
}
"""


def tofu(work: Path, *args: str) -> str:
    env = {key: val for key, val in os.environ.items() if not key.startswith(("TF_", "TOFU_"))}
    env.update(TF_IN_AUTOMATION="1", TF_INPUT="0")
    result = subprocess.run(
        ["tofu", *args, "-no-color"] if args[0] != "show" else ["tofu", *args],
        cwd=work,
        env=env,
        text=True,
        capture_output=True,
        timeout=7,
        check=False,
    )
    if result.returncode:
        raise ValueError(f"tofu {args[0]} failed.\n{result.stderr.strip()}")
    return result.stdout


def seed(work: Path, manifest: str) -> Path:
    work.mkdir()
    (work / "main.tf").write_text(ORIGINAL, encoding="utf-8")
    (work / "archive.auto.tfvars.json").write_text(json.dumps({"manifest": manifest}), encoding="utf-8")
    tofu(work, "init", "-backend=false")
    tofu(work, "apply", "-auto-approve")
    return work / STATE_FILE


def start(folder: Path) -> dict:
    work = folder / "archive"
    state_file = seed(work, "PLT01 work orders / 2018–2025")
    (work / "main.tf").write_text(REFACTORED, encoding="utf-8")
    (work / "archive").mkdir()
    (work / "archive" / "main.tf").write_text(ORIGINAL, encoding="utf-8")
    tofu(work, "init", "-backend=false")
    (folder / "review.txt").write_text(
        "Storage review, 08:41\n"
        "Change requested: move the history resource under the archive module.\n"
        "No change to the archive contents was approved.\n"
        "Plan summary: 1 to add, 0 to change, 1 to destroy. Release held.\n",
        encoding="utf-8",
    )
    return {"state_digest": hashlib.sha256(state_file.read_bytes()).hexdigest()}


def verify_plan(work: Path) -> None:
    state = json.loads((work / STATE_FILE).read_text(encoding="utf-8"))
    archive_id = state["resources"][0]["instances"][0]["attributes"]["id"]
    tofu(work, "plan", "-out=review.plan")
    plan = json.loads(tofu(work, "show", "-json", "review.plan"))
    managed = [item for item in plan.get("resource_changes", []) if item["mode"] == "managed"]
    if any("delete" in item["change"]["actions"] for item in managed):
        raise ValueError("The plan still proposes destroying the existing archive.")
    if not any(item["address"] == NEW_ADDRESS for item in managed):
        raise ValueError("The plan must keep the history resource inside module.archive.")
    if len(managed) != 1 or managed[0]["change"]["actions"] != ["no-op"]:
        raise ValueError("The archive move must need no create, update or replacement.")
    before, after = managed[0]["change"]["before"], managed[0]["change"]["after"]
    # State wraps dynamic values with their type. The plan shows both sides in the same plain form.
    if before.get("id") != archive_id or any(after[key] != before[key] for key in ("id", "input", "output")):
        raise ValueError("The plan must preserve the identity and contents of the existing archive.")


def check(folder: Path, state: dict, note: dict[str, str]) -> None:
    sandbox = folder / "archive"
    current = (sandbox / STATE_FILE).read_bytes()
    if hashlib.sha256(current).hexdigest() != state["state_digest"]:
        raise ValueError("The inherited state has changed. Reset and put the repair in the configuration.")
    with TemporaryDirectory(prefix="incident-m11-") as temp:
        root = Path(temp)
        work = root / "candidate"
        # Keep local configuration and modules. Use fresh init metadata and an independent copy of state.
        shutil.copytree(
            sandbox,
            work,
            ignore=shutil.ignore_patterns(".terraform", "terraform.tfstate*", "*.plan"),
        )
        (work / STATE_FILE).write_bytes(current)
        tofu(work, "init", "-backend=false")
        verify_plan(work)
        alternate = seed(root / "previous", f"PLT02 archive / batch {uuid4().hex}")
        shutil.copyfile(alternate, work / STATE_FILE)
        shutil.copyfile(alternate.with_name("archive.auto.tfvars.json"), work / "archive.auto.tfvars.json")
        verify_plan(work)
