"""Spoilers: this module builds and verifies the manual-search incident."""

import json
import random
import subprocess
import sys
from pathlib import Path
from uuid import uuid4

SYMPTOM = (
    "Workshop handover: since last night's re-index, the assistant sometimes quotes another "
    "pump's manual even though the ticket names the pump."
)
WHERE = "In .incidents/m06, run uv run python replay.py and compare the citations with the index export."
SERVICES = ()

ASSISTANT = """\
import math
import re


def embed(text):
    return set(re.findall(r"[a-z]+", text.lower()))


def similarity(query, text):
    words = embed(text)
    return len(query & words) / math.sqrt(len(query) * len(words)) if query and words else 0


def retrieve(index, asset, question, k):
    query = embed(question)
    scored = [(similarity(query, row["text"]), row) for row in index["chunks"]]
    scored.sort(key=lambda pair: pair[0], reverse=True)
    return [row for score, row in scored if score > 0][:k]


def answer(index, asset, question, k=2):
    hits = retrieve(index, asset, question, k)
    return {
        "answer": " ".join(f'{row["text"]} [{row["doc_id"]}]' for row in hits)
        or "No matching manual excerpt.",
        "sources": [row["doc_id"] for row in hits],
    }
"""

REPLAY = """\
import json
from pathlib import Path

from assistant import answer

index = json.loads(Path("index.json").read_text(encoding="utf-8"))
print("Service desk replay: pump=P214, question='seal inspection interval'")
print("Workshop copy: P214 maintenance handbook, release 32, section 4")
print(json.dumps(answer(index, "P214", "seal inspection interval"), indent=2))
"""


def chunk(doc_id: str, asset: str, release: int, text: str) -> dict:
    return {"doc_id": doc_id, "asset": asset, "release": release, "text": text}


def start(folder: Path) -> dict:
    index = {
        "active_release": 32,
        "chunks": [
            chunk("P708-field-card", "P708", 32, "Seal inspection interval."),
            chunk("P214-handbook-r31", "P214", 31, "Seal inspection interval: routine service."),
            chunk("P214-handbook-r32-s4", "P214", 32, "Seal inspection interval: see the revised schedule."),
            chunk("P214-handbook-r32-s5", "P214", 32, "Coupling alignment record."),
        ],
    }
    (folder / "assistant.py").write_text(ASSISTANT, encoding="utf-8")
    (folder / "replay.py").write_text(REPLAY, encoding="utf-8")
    (folder / "index.json").write_text(json.dumps(index, indent=2) + "\n", encoding="utf-8")
    return {}


PROBE = """\
import json
import sys

from assistant import answer

workloads = json.load(sys.stdin)
print(json.dumps([answer(index, *request) for index, requests in workloads for request in requests]))
"""


def check(folder: Path, state: dict, note: dict[str, str]) -> None:
    label = uuid4().hex
    asset, neighbor, missing = (f"{prefix}-{label}" for prefix in ("A", "B", "C"))
    release = 100 + int(label[:4], 16)
    primary = chunk(f"{label}-primary", asset, release, "impeller clearance gauge record")
    secondary = chunk(f"{label}-secondary", asset, release, "impeller clearance worksheet reference record")
    other = chunk(f"{label}-other", neighbor, release, "impeller clearance gauge")
    sensor = chunk(f"{label}-sensor", asset, release, f"discharge pressure sensor reference {label}")
    previous = chunk(f"{label}-previous", asset, release - 1, "impeller clearance gauge")
    withdrawn = chunk(f"{label}-withdrawn", asset, release - 1, "bearing housing diagram")
    rows = [
        primary,
        secondary,
        other,
        sensor,
        previous,
        chunk(f"{label}-staged", asset, release + 1, "impeller clearance gauge"),
        withdrawn,
    ]
    random.Random(label).shuffle(rows)
    index = {"active_release": release, "chunks": rows}
    requests = [
        (asset, "impeller clearance gauge", 1),
        (asset, "impeller clearance gauge", 6),
        (neighbor, "impeller clearance gauge", 3),
        (asset, "discharge pressure sensor", 2),
        (asset, "bearing housing diagram", 3),
        (missing, "impeller clearance gauge", 2),
    ]
    before_publish = {**index, "active_release": release - 1}
    earlier_requests = [(asset, "impeller clearance gauge", 3), (asset, "bearing housing diagram", 2)]
    expected = [[primary], [primary, secondary], [other], [sensor], [], [], [previous], [withdrawn]]
    result = subprocess.run(
        [sys.executable, "-B", "-c", PROBE],
        cwd=folder,
        input=json.dumps([[before_publish, earlier_requests], [index, requests]]),
        encoding="utf-8",
        capture_output=True,
        check=False,
        timeout=15,
    )
    try:
        replies = json.loads(result.stdout)
    except ValueError:
        replies = None
    if result.returncode or not isinstance(replies, list) or len(replies) != len(expected):
        raise ValueError("The assistant could not replay the verification questions. Check assistant.py.")
    for reply, hits in zip(replies, expected[-2:] + expected[:-2], strict=True):
        if not isinstance(reply, dict) or reply.get("sources") != [row["doc_id"] for row in hits]:
            raise ValueError("A verification question returned the wrong manual citations.")
        answer = reply.get("answer")
        if not isinstance(answer, str) or (
            answer != "No matching manual excerpt."
            if not hits
            else any(f"{row['text']} [{row['doc_id']}]" not in answer for row in hits)
        ):
            raise ValueError("The answer did not match its cited excerpts or the no-result response.")
