"""Build preference pairs and review frozen model scores."""

from __future__ import annotations

import argparse
import json
import math
import random
from collections import defaultdict
from pathlib import Path
from statistics import fmean

import torch.nn.functional as F

SYSTEMS = ("base", "sft", "dpo")


def build_pairs(rows):
    votes = defaultdict(list)
    audit = dict(seen=0, duplicates=0, conflicts=0, identical=0,
                 chosen_longer=0, chosen_shorter=0, equal_length=0)
    for row in rows:
        if any(not isinstance(row.get(key), str) or not row[key].strip() for key in ("note", "a", "b")):
            raise ValueError("Each vote needs a note and two nonempty responses.")
        if row.get("choice") not in ("a", "b"):
            raise ValueError("Each vote must choose a or b.")
        note, a, b = (" ".join(row[key].split()) for key in ("note", "a", "b"))
        audit["seen"] += 1
        if a == b:
            audit["identical"] += 1
            continue
        chosen = a if row["choice"] == "a" else b
        first, second = sorted((a, b))
        votes[note, first, second].append(chosen)

    pairs = []
    for (note, first, second), choices in sorted(votes.items()):
        distinct = set(choices)
        audit["duplicates"] += len(choices) - len(distinct)
        if len(distinct) != 1:
            audit["conflicts"] += 1
            continue
        chosen = choices[0]
        rejected = second if chosen == first else first
        pairs.append(dict(prompt=note, chosen=chosen, rejected=rejected))
        difference = len(chosen.split()) - len(rejected.split())
        key = "chosen_longer" if difference > 0 else "chosen_shorter" if difference < 0 else "equal_length"
        audit[key] += 1
    return pairs, audit


def dpo_loss(policy_chosen, policy_rejected, ref_chosen, ref_rejected, beta):
    advantage = (policy_chosen - policy_rejected) - (ref_chosen - ref_rejected)
    return -F.logsigmoid(beta * advantage).mean()


def keyed(rows):
    result = {row["id"]: row for row in rows}
    if len(result) != len(rows):
        raise ValueError("IDs must be unique.")
    return result


def log_distribution(scores):
    highest = max(scores)
    offsets = [score - highest for score in scores]
    normalizer = math.log(sum(math.exp(s) for s in offsets))
    return [s - normalizer for s in offsets]


def evaluate(frozen, predictions, beta=0.1, seed=12):
    truth, saved = keyed(frozen), keyed(predictions)
    if truth.keys() != saved.keys():
        raise ValueError("Predictions must cover the frozen IDs exactly.")
    tasks = defaultdict(list)
    for key, row in sorted(truth.items()):
        if row["task"] not in ("preference", "regression") or row["answer"] not in ("a", "b"):
            raise ValueError("Each frozen row needs a known task and an answer of a or b.")
        tasks[row["task"]].append(row)
        scores_by_system = saved[key].get("scores")
        if not isinstance(scores_by_system, dict):
            raise ValueError(f"Missing scores for {key}.")
        for system in SYSTEMS:
            scores = scores_by_system.get(system)
            if not isinstance(scores, (list, tuple)) or len(scores) != 2 or any(
                type(s) not in (int, float) or not math.isfinite(s) or s > 0 for s in scores
            ):
                raise ValueError(f"Invalid {system} log scores for {key}.")
    if not tasks["preference"] or not tasks["regression"]:
        raise ValueError("Both tasks need at least one frozen example.")

    def scores(row, system):
        return saved[row["id"]]["scores"][system]

    def hit(row, system):
        a, b = scores(row, system)
        return row["answer"] == ("a" if a >= b else "b")

    result = {}
    prefs = tasks["preference"]
    for system in SYSTEMS:
        margins, divergences = [], []
        for row in prefs:
            policy, ref = scores(row, system), scores(row, "sft")
            offset = [p - r for p, r in zip(policy, ref, strict=True)]
            chosen = "ab".index(row["answer"])
            margins.append(beta * (offset[chosen] - offset[1 - chosen]))
            divergences.append(max(0.0, sum(
                math.exp(p) * (p - r)
                for p, r in zip(log_distribution(policy), log_distribution(ref), strict=True)
                if math.exp(p) > 0
            )))
        result[system] = {
            **{f"{task}_accuracy": fmean(hit(row, system) for row in rows) for task, rows in tasks.items()},
            "reward_margin": fmean(margins),
            "pair_kl": fmean(divergences),
        }

    paired = [int(hit(row, "dpo")) - int(hit(row, "sft")) for row in prefs]
    rng = random.Random(seed)
    samples = sorted(fmean(rng.choices(paired, k=len(paired))) for _ in range(2000))
    regression_delta = result["dpo"]["regression_accuracy"] - result["sft"]["regression_accuracy"]
    ship = samples[49] > 0 and regression_delta >= -0.05 - 1e-12 and result["dpo"]["pair_kl"] <= 0.15 + 1e-12
    return {**result, "gain": fmean(paired), "gain_ci95": [samples[49], samples[1949]],
            "regression_delta": regression_delta, "decision": "ship" if ship else "do-not-ship"}


def read_rows(path):
    return [json.loads(line) for line in Path(path).read_text(encoding="utf-8").splitlines() if line.strip()]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("frozen")
    parser.add_argument("predictions")
    parser.add_argument("--beta", type=float, default=0.1)
    parser.add_argument("--seed", type=int, default=12)
    args = parser.parse_args()
    report = evaluate(read_rows(args.frozen), read_rows(args.predictions), beta=args.beta, seed=args.seed)
    print(json.dumps(report, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
