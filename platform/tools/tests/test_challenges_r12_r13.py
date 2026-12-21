"""Check that the shipped fixtures and learning paths support both exercises."""

import json
import os
from collections import Counter
from pathlib import Path

from catalog import CHALLENGES, EXERCISES, MODELS, PLATFORM
from paths import COMPLETE_ORDER, ROLES

ROOT = Path(__file__).resolve().parents[3]
FIXTURES = ROOT / "platform/challenges"


def jsonl(path):
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


def test_r12_platform_data_is_separate_and_has_both_tasks():
    votes = jsonl(FIXTURES / "r12/technician_votes.jsonl")
    frozen = jsonl(FIXTURES / "r12/frozen_eval.jsonl")
    for rows in (votes, frozen):
        assert len({row["id"] for row in rows}) == len(rows)
        assert all(row["a"].strip() and row["b"].strip() for row in rows)
    train_notes = {" ".join(row["note"].split()) for row in votes}
    assert train_notes.isdisjoint(" ".join(row["prompt"].split()) for row in frozen)
    assert all(row["choice"] in ("a", "b") for row in votes)
    for task in ("preference", "regression"):
        answers = Counter(row["answer"] for row in frozen if row["task"] == task)
        assert answers["a"] == answers["b"] >= 4


def test_r13_platform_data_can_be_sharded_and_reuse_a_prefix():
    samples = json.loads((FIXTURES / "r13/samples.json").read_text(encoding="utf-8"))
    assert len(samples) and all(len(samples) % (2 * ranks) == 0 for ranks in (2, 3, 4))
    assert len({row["id"] for row in samples}) == len(samples)
    assert all(len(row["x"]) == 2 for row in samples)
    prompts = json.loads((FIXTURES / "r13/prompts.json").read_text(encoding="utf-8"))
    assert len(prompts) >= 8 and len(set(prompts)) == len(prompts)
    assert len(os.path.commonprefix(prompts).split()) >= 40


def test_challenge_registration_and_owned_paths():
    for key, parent, area, path in (
        (12, 16, MODELS, "ml/preference/pipeline.py"),
        (13, 17, PLATFORM, "services/edge/capacity.py"),
    ):
        challenge = CHALLENGES[key]
        code = f"R{key}"
        assert challenge.area == area and challenge.extends == (parent,)
        assert (ROOT / "checks" / challenge.check).is_file()
        assert len(list((ROOT / "guide/challenges").glob(f"{code}_*.md"))) == 1
        assert challenge.owns(path) and not EXERCISES[str(parent)].owns(path)
        assert COMPLETE_ORDER.index(code) > COMPLETE_ORDER.index(str(parent))
        assert code in ROLES["post-training"].order
    assert EXERCISES["R13"].owns("experiments/distributed/train.py")
    assert not EXERCISES["18"].owns("experiments/distributed/train.py")
