"""Spoilers: this module builds and verifies the incident, including its cause."""

import io
import json
import os
import re
import subprocess
import sys
import tarfile
from pathlib import Path
from tempfile import TemporaryDirectory

SYMPTOM = (
    "Maintenance: the morning backlog report shows zero for P101, but a technician "
    "still has work assigned. Dispatch is using that report to plan today's shifts."
)
WHERE = "Sandbox: .incidents/m00/repo. Reproduce with python reproduce.py inside it."
SERVICES = ()
PROGRAM = """import json
import sys
from collections import Counter
from pathlib import Path


def backlog(orders):
    return dict(Counter(order["asset"] for order in orders if PREDICATE))


if __name__ == "__main__":
    print(json.dumps(backlog(json.loads(Path(sys.argv[1]).read_text())), sort_keys=True))
"""
REPRODUCE = '''"""Run with Python 3.12 to reproduce the dispatch report."""
import json
from pathlib import Path

from backlog import backlog

reported = backlog(json.loads(Path(__file__).with_name("sample.json").read_text()))
print(f"P101: report shows {reported.get('P101', 0)}. Dispatch expects 1.")
raise SystemExit(reported.get("P101", 0) != 1)
'''


def git(repo, *args, check=True):
    env = {key: value for key, value in os.environ.items() if not key.startswith("GIT_")}
    env.update(
        GIT_CONFIG_NOSYSTEM="1",
        GIT_CONFIG_GLOBAL=os.devnull,
        GIT_CEILING_DIRECTORIES=str(repo.parent.resolve()),
    )
    result = subprocess.run(
        ["git", *args],
        cwd=repo,
        env=env,
        capture_output=True,
        check=False,
        timeout=20,
    )
    if check and result.returncode:
        raise ValueError(result.stderr.decode(errors="replace").strip() or f"git {args[0]} failed.")
    return result


def start(folder: Path) -> dict:
    repo = folder / "repo"
    repo.mkdir()
    git(repo, "init", "-b", "main")
    git(repo, "config", "user.name", "Maintenance team")
    git(repo, "config", "user.email", "maintenance@example.invalid")

    def record(message, **files):
        for name, content in files.items():
            file = repo / name
            file.parent.mkdir(parents=True, exist_ok=True)
            file.write_text(content, encoding="utf-8")
        git(repo, "add", ".")
        git(repo, "commit", "-m", message)
        return git(repo, "rev-parse", "HEAD").stdout.decode().strip()

    good_program = PROGRAM.replace("PREDICATE", 'order["status"] in ("OPEN", "ACKNOWLEDGED")')
    record(
        "feat: add dispatch backlog report",
        **{
            "backlog.py": good_program,
            "reproduce.py": REPRODUCE,
            "sample.json": '[{"asset":"P101","status":"ACKNOWLEDGED"},{"asset":"P101","status":"CLOSED"}]\n',
        },
    )
    for name, content in (
        ("inputs", "Orders are exported as a JSON array with an asset and a status."),
        ("states", "Open and acknowledged work count toward the dispatch backlog."),
        ("owners", "Dispatch owns the morning report. Maintenance owns the source export."),
        ("schedule", "Dispatch reviews the backlog before the morning shift begins."),
        ("usage", "Run python backlog.py sample.json to produce the report."),
        ("support", "Keep a copy of the source export when a report looks wrong."),
        ("handoff", "Record the report date and affected assets when handing off."),
    ):
        record(f"docs: record {name}", **{f"docs/{name}.md": content + "\n"})
    culprit = record(
        "chore: align report with dispatch export",
        **{
            "backlog.py": PROGRAM.replace("PREDICATE", 'order["status"] == "OPEN"'),
        },
    )
    for name, content in (
        ("retention", "Keep daily reports for the last month."),
        ("access", "Dispatch can read reports. Source corrections go through maintenance."),
        ("timezone", "The handoff lists the plant's local shift date."),
        ("format", "Output maps asset IDs to their outstanding work order counts."),
        ("fallback", "Dispatch can confirm assignments with the shift lead."),
        ("review", "Review the report from each site after an export change."),
    ):
        record(f"docs: record {name}", **{f"docs/{name}.md": content + "\n"})
    return {"culprit": culprit, "inherited_tip": git(repo, "rev-parse", "HEAD").stdout.decode().strip()}


def check(folder: Path, state: dict, note: dict[str, str]) -> None:
    repo = folder / "repo"
    if not (repo / ".git").is_dir():
        raise ValueError("The incident repository is missing. Run make incident-reset N=0.")
    tip = state["inherited_tip"]
    ancestor = git(repo, "merge-base", "--is-ancestor", tip, "HEAD", check=False)
    if ancestor.returncode:
        raise ValueError(
            "The inherited tip is no longer in your history. Fix forward from the inherited history."
        )
    if git(repo, "rev-parse", "HEAD").stdout.decode().strip() == tip:
        raise ValueError("The report is still at the inherited tip. Commit your repair and regression test.")

    # Use the committed tree and an independent probe. Leave the learner's checkout alone.
    with TemporaryDirectory(prefix="incident-m00-check-") as temp:
        work = Path(temp)
        archive = git(repo, "archive", "HEAD").stdout
        with tarfile.open(fileobj=io.BytesIO(archive)) as source:
            source.extractall(work, filter="data")
        probe = work / "_check_orders.json"
        probe.write_text(
            json.dumps(
                [
                    {"asset": "A", "status": "OPEN"},
                    {"asset": "A", "status": "ACKNOWLEDGED"},
                    {"asset": "A", "status": "CLOSED"},
                    {"asset": "B", "status": "ACKNOWLEDGED"},
                    {"asset": "C", "status": "CLOSED"},
                ]
            ),
            encoding="utf-8",
        )
        env = {**os.environ, "PYTHONPATH": str(work)}
        result = subprocess.run(
            [sys.executable, "backlog.py", probe.name],
            cwd=work,
            env=env,
            capture_output=True,
            check=False,
            timeout=20,
        )
        try:
            valid = result.returncode == 0 and json.loads(result.stdout) == {"A": 2, "B": 1}
        except ValueError:
            valid = False
        if not valid:
            raise ValueError("The committed report still gives incorrect backlog counts.")
        command = [sys.executable, "-m", "pytest", "-c", os.devnull, "-q", "-p", "no:cacheprovider", "."]
        fixed = subprocess.run(command, cwd=work, env=env, capture_output=True, check=False, timeout=30)
        if fixed.returncode != 0:
            raise ValueError("Commit a passing pytest regression test for the report.")
        (work / "backlog.py").write_bytes(git(repo, "show", f"{state['culprit']}:backlog.py").stdout)
        # Remove bytecode loaded by the first pytest process before trying the old implementation.
        subprocess_cache = work / "__pycache__"
        for bytecode in subprocess_cache.glob("backlog.*.pyc"):
            bytecode.unlink()
        broken = subprocess.run(command, cwd=work, env=env, capture_output=True, check=False, timeout=30)
        if broken.returncode != 1:
            raise ValueError("Your regression test must fail on the incident version and pass on your fix.")

    hashes = re.findall(r"\b[0-9a-fA-F]{7,64}\b", note["root cause"])
    if not any(state["culprit"].startswith(candidate.lower()) for candidate in hashes):
        raise ValueError("Name the culprit commit by hash in the Root cause section.")
