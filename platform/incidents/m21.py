"""Spoilers: the deployment capture and checks for the approval replay incident."""

import json
import re
import subprocess
import sys
from pathlib import Path

SYMPTOM = (
    "Weekend dispatch: two approvals are still waiting after the rollout, and an alert with a lost "
    "CMMS response may have been drafted twice."
)
WHERE = "Sandbox: .incidents/m21. Read ticket.txt, then run uv run python replay.py capture.json."
SERVICES = ()

POLICY = '''def commands(history):
    return ["read_history", "check_stock", "wait_for_approval"]


def draft_key(history, attempt):
    return f"{history['proposal_id']}-{attempt}"
'''

REPLAY = '''"""Replay the captured commands and retry messages without connecting to the plant."""

import json
import sys
from pathlib import Path

from deployed import commands, draft_key


def replay(histories):
    results = []
    for history in histories:
        row = {"alert_id": history["alert_id"], "status": "awaiting_approval", "draft_keys": []}
        planned = list(commands(history))
        if planned[:len(history["recorded"])] != history["recorded"]:
            row["status"] = "replay_blocked"
        elif not planned or planned[-1] != "wait_for_approval":
            row["status"] = "approval_missing"
        elif history["approved"]:
            row["status"] = "created"
            # The previous attempt may have been stored before its response was lost.
            keys = list(history["existing_keys"])
            for attempt in history["retry_attempts"]:
                key = draft_key(history, attempt)
                if key not in keys:
                    keys.append(key)
            row["draft_keys"] = keys
        results.append(row)
    return results


if __name__ == "__main__":
    print(json.dumps(replay(json.loads(Path(sys.argv[1]).read_text(encoding="utf-8")))))
'''


def capture(base: int) -> list[dict]:
    rows = []
    for index, (release, approved, committed) in enumerate([
        (1, True, False), (2, True, True), (1, True, False), (2, False, False), (2, True, False),
    ]):
        alert_id = f"AL-{base + index}"
        proposal_id = f"P-{base * 3 + index * 17}"
        commands = ["read_history", "wait_for_approval"]
        if release == 2:
            commands.insert(1, "check_stock")
        rows.append({
            "alert_id": alert_id, "release": release, "proposal_id": proposal_id, "recorded": commands,
            "approved": approved, "existing_keys": [proposal_id] if committed else [],
            "retry_attempts": [2, 3] if committed else ([1] if approved else []),
        })
    return rows


def start(folder: Path) -> dict:
    files = {
        "deployed.py": POLICY,
        "replay.py": REPLAY,
        "capture.json": json.dumps(capture(6308), indent=2) + "\n",
        "ticket.txt": (
            "06:40 handover from Samira, dispatch\n"
            "Yesterday's approved jobs are still waiting. One alert shows a timed-out CMMS request. "
            "The receipt export includes earlier accepted draft keys. Reconcile the whole batch.\n\n"
            "This is an offline replay of the Sunday capture. Each row has the commands already "
            "recorded, the release at start, the supervisor's decision, confirmed external receipts, "
            "and the attempts still to reconcile. Release 2 requires a stock check before approval. "
            "The CMMS documents proposal ID as the external draft key. Dispatch expects every approval "
            "to finish with one draft and awaiting work to stay pending.\n"
        ),
    }
    for name, content in files.items():
        (folder / name).write_text(content, encoding="utf-8")
    return {}


def check(folder: Path, state: dict, note: dict[str, str]) -> None:
    cases = capture(7811)
    # The incident check feeds a separate capture over stdin to keep the original intact.
    program = "import json, sys; from replay import replay; print(json.dumps(replay(json.load(sys.stdin))))"
    result = subprocess.run(
        [sys.executable, "-c", program], cwd=folder, input=json.dumps(cases), text=True,
        capture_output=True, timeout=8, check=False,
    )
    if result.returncode:
        raise ValueError("The deployment replay did not finish with a readable disposition for each alert.")
    try:
        rows = json.loads(result.stdout)
    except ValueError as exc:
        raise ValueError("The deployment replay must report its results as JSON.") from exc
    expected = [
        {"alert_id": row["alert_id"], "status": "created" if row["approved"] else "awaiting_approval",
         "draft_keys": [row["proposal_id"]] if row["approved"] else []}
        for row in cases
    ]
    if not isinstance(rows, list) or len(rows) != len(cases) or any(not isinstance(row, dict) for row in rows):
        raise ValueError("The replay must account for every alert from both releases.")
    statuses = [(row.get("alert_id"), row.get("status")) for row in rows]
    if statuses != [(row["alert_id"], row["status"]) for row in expected]:
        raise ValueError("Both releases must resume their approved histories and leave pending work waiting.")
    if [row.get("draft_keys") for row in rows] != [row["draft_keys"] for row in expected]:
        raise ValueError("A retry with an existing CMMS receipt must result in a single draft for that proposal.")

    impact = note.get("impact", "")
    blocked = re.findall(r"^\s*Blocked approvals:\s*(.+)$", impact, re.I | re.M)
    duplicate = re.findall(r"^\s*Duplicate draft risk:\s*(.+)$", impact, re.I | re.M)
    if (sorted(re.findall(r"\bAL-[0-9]+\b", " ".join(blocked))) != ["AL-6308", "AL-6310"]
            or re.findall(r"\bAL-[0-9]+\b", " ".join(duplicate)) != ["AL-6309"]):
        raise ValueError("In Impact, reconcile the IDs using the Blocked approvals and Duplicate draft risk lines.")
