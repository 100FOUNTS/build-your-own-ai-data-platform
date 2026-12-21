"""R12 checks preference data, the objective, and evidence without loading a model."""

from __future__ import annotations

import importlib
import json
import math
import random

import pytest
import torch
from conftest import ROOT, ok, py, tail

pytestmark = pytest.mark.challenge
SYSTEMS = ("base", "sft", "dpo")


@pytest.fixture(scope="module")
def preferences():
    ok((ROOT / "ml/preference/pipeline.py").is_file(),
       "Build ml/preference/pipeline.py so the data and report can be checked without model weights.")
    return importlib.import_module("ml.preference.pipeline")


def test_pair_audit(preferences):
    votes = [
        ("  Étage\t3  ", "Need confirmation", "Bearing failed after lunch", "a"),
        ("Étage 3", "Bearing failed after lunch", "Need  confirmation", "b"),
        ("Cart 27", "Possible brake drag", "Brakes failed", "a"),
        ("Cart 27", "Brakes failed", "Possible brake drag", "a"),
        ("Cart 27", "Brakes failed", "Possible brake drag", "b"),
        ("Cart 27", "Seen at noon", "Seen yesterday", "b"),
        ("Rack 8", "Tag   unreadable", "Tag unreadable", "a"),
        ("Rack 9", "Needs another visual check", "Broken", "a"),
    ]
    rows = [dict(id=f"observation-{i}", note=n, a=a, b=b, choice=p) for i, (n, a, b, p) in enumerate(votes)]
    expected = {
        ("Étage 3", "Need confirmation", "Bearing failed after lunch"),
        ("Cart 27", "Seen yesterday", "Seen at noon"),
        ("Rack 9", "Needs another visual check", "Broken"),
    }
    for source in (rows, rows[::-1]):
        pairs, audit = preferences.build_pairs(source)
        actual = [(p["prompt"], p["chosen"], p["rejected"]) for p in pairs]
        ok(len(actual) == len(expected) and set(actual) == expected,
           "Clean pairs must keep the selected text once and exclude all votes for disputed or identical "
           "pairs. Choice order and spacing in the source must not change the result.")
        counts = dict(seen=8, duplicates=2, conflicts=1, identical=1,
                      chosen_longer=1, chosen_shorter=2, equal_length=0)
        for key, value in counts.items():
            ok(audit.get(key) == value, f"Pair audit {key} should be {value}. The audit is used to spot bias and lost votes.")


@pytest.mark.parametrize("change", [{"choice": "c"}, {"note": "\t"}, {"b": ""}, {"a": None}])
def test_invalid_votes_do_not_become_training_data(preferences, change):
    with pytest.raises(ValueError):
        preferences.build_pairs([{"id": "bad", "note": "New note", "a": "A", "b": "B", "choice": "b", **change}])


@pytest.mark.parametrize("beta", [0.13, 0.7])
def test_dpo_value_and_gradient(preferences, beta):
    values = ((-4.5, -14, -10, -3010, -7), (-7, -3, -11, -11, -3),
              (-3.5, -2, -3010, -10, -9), (-9, -6, -10, -10, -5))
    pc, pr, rc, rr = (torch.tensor(v, dtype=torch.float64, requires_grad=i < 2) for i, v in enumerate(values))
    z = [beta * (a - b - c + d) for a, b, c, d in zip(*values, strict=True)]
    expected = sum(max(-x, 0) + math.log1p(math.exp(-abs(x))) for x in z) / len(z)
    loss = preferences.dpo_loss(pc, pr, rc, rr, beta)
    ok(isinstance(loss, torch.Tensor) and loss.ndim == 0 and loss.requires_grad,
       "DPO must return a scalar tensor with a policy gradient so an optimizer can update the policy.")
    ok(loss.item() == pytest.approx(expected, abs=1e-10),
       "The DPO objective must account for both policy and reference choices and stay finite for extreme margins.")
    loss.backward()
    grad = torch.tensor([-beta * math.exp(min(x, 0) * -1 - abs(x)) / (1 + math.exp(-abs(x))) / len(z)
                         for x in z], dtype=torch.float64)
    ok(torch.allclose(pc.grad, grad) and torch.allclose(pr.grad, -grad),
       "The chosen and rejected policy terms must receive opposite, correctly scaled gradients.")


def scripted_scores(case):
    """Scores are saved data. The check never consults an LLM or a reviewer of prose."""
    frozen, predictions = [], []
    for task, n in (("preference", 20), ("regression", 10)):
        for i in range(n):
            key = f"{task}-{i:02}"
            answer = "ab"[i % 2]
            frozen.append(dict(id=key, task=task, answer=answer, prompt=f"Fresh prompt {key}", a="one", b="two"))
            signed = [(-1) ** i * 0.2, -0.18, 0.23]
            if task == "preference":
                if case == "uncertain":
                    signed = [0.2, (0.2 if i < 9 else -0.2), (0.2 if i >= 9 else -0.2)]
                if case == "diverged":
                    signed[2] = 5 + i / 20
                if case == "all_ties":
                    signed[1:] = [0.0, 0.0]
            else:
                signed[1:] = [0.3, -0.3 if case == "regression" and i < 2 else 0.3]
            scores = {s: ([-2 + v, -2] if answer == "a" else [-2, -2 + v])
                      if v <= 0 else ([-2, -2 - v] if answer == "a" else [-2 - v, -2])
                      for s, v in zip(SYSTEMS, signed, strict=True)}
            predictions.append(dict(id=key, scores=scores))
    return frozen, predictions


def accuracy(rows, by_id, system):
    return sum((by_id[r["id"]][system][0] >= by_id[r["id"]][system][1]) == (r["answer"] == "a")
               for r in rows) / len(rows)


def test_report_recomputed_from_saved_predictions(preferences):
    for case, decision in (("ship", "ship"), ("uncertain", "do-not-ship"), ("diverged", "do-not-ship"),
                           ("regression", "do-not-ship"), ("all_ties", "do-not-ship")):
        frozen, predictions = scripted_scores(case)
        beta, seed = 0.37, 783
        by_id = {p["id"]: p["scores"] for p in predictions}
        prefs = [r for r in frozen if r["task"] == "preference"]
        reg = [r for r in frozen if r["task"] == "regression"]
        report = preferences.evaluate(frozen[::-1], predictions[3:] + predictions[:3], beta=beta, seed=seed)
        for system in SYSTEMS:
            for rows, metric in ((prefs, "preference_accuracy"), (reg, "regression_accuracy")):
                value = report[system].get(metric)
                ok(value == pytest.approx(accuracy(rows, by_id, system)),
                   f"{case}: {system} {metric} must follow the ID-matched scores and frozen answer key.")

            margins, divergences = [], []
            for row in prefs:
                score, ref = (by_id[row["id"]][s] for s in (system, "sft"))
                chosen = "ab".index(row["answer"])
                offsets = [s - r for s, r in zip(score, ref, strict=True)]
                margins.append(beta * (offsets[chosen] - offsets[1 - chosen]))
                gap, ref_gap = score[1] - score[0], ref[1] - ref[0]
                prob_a = 1 / (1 + math.exp(gap))
                divergences.append(math.log1p(math.exp(ref_gap)) - math.log1p(math.exp(gap))
                                   + (1 - prob_a) * (gap - ref_gap))
            for metric, values in (("reward_margin", margins), ("pair_kl", divergences)):
                ok(report[system].get(metric) == pytest.approx(sum(values) / len(prefs), abs=1e-10),
                   f"{case}: {system} {metric} must measure movement relative to the frozen SFT reference.")

        deltas = [sum((1 if s == "dpo" else -1)
                      for s in ("sft", "dpo") if accuracy([row], by_id, s))
                  for row in prefs]
        rng = random.Random(seed)
        means = sorted(sum(rng.choices(deltas, k=len(deltas))) / len(deltas) for _ in range(2000))
        ok(report.get("gain") == pytest.approx(sum(deltas) / len(deltas))
           and report.get("gain_ci95") == pytest.approx([means[49], means[1949]]),
           f"{case}: give the paired 95% interval and the DPO minus SFT accuracy gain from the same rows.")
        ok(report.get("decision") == decision,
           f"{case}: the release call must follow all three gates, even when one metric looks good.")


@pytest.mark.parametrize("fault", [
    "missing", "duplicate", "extra", "nonfinite", "positive", "wrong_type",
    "missing_system", "duplicate_frozen", "empty_regression",
])
def test_report_rejects_misaligned_or_invalid_predictions(preferences, fault):
    frozen, predictions = scripted_scores("ship")
    if fault == "missing":
        predictions.pop()
    elif fault == "duplicate":
        predictions.append(predictions[0])
    elif fault == "extra":
        predictions.append({**predictions[0], "id": "unknown"})
    elif fault in {"nonfinite", "positive"}:
        predictions[0]["scores"]["base"][0] = float("nan") if fault == "nonfinite" else 1.0
    elif fault == "wrong_type":
        predictions[0]["scores"]["dpo"] = ["-1", -2]
    elif fault == "missing_system":
        del predictions[0]["scores"]["sft"]
    elif fault == "duplicate_frozen":
        frozen.append(frozen[0])
    else:
        frozen, predictions = frozen[:20], predictions[:20]
    with pytest.raises(ValueError):
        preferences.evaluate(frozen, predictions)


def test_report_cli_reads_saved_jsonl(preferences, tmp_path):
    frozen, predictions = scripted_scores("uncertain")
    paths = [tmp_path / name for name in ("frozen.jsonl", "predictions.jsonl")]
    for path, rows in zip(paths, (frozen, predictions[::-1]), strict=True):
        path.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")
    result = py(["-m", "ml.preference.pipeline", *map(str, paths), "--beta", "0.25", "--seed", "864"], timeout=20)
    ok(result.returncode == 0,
       "The report command must open both saved JSONL inputs so the release decision can be reproduced.\n"
       + tail(result))
    report = json.loads(result.stdout)
    expected = preferences.evaluate(frozen, predictions, beta=0.25, seed=864)
    for key in (*SYSTEMS, "gain", "gain_ci95", "regression_delta", "decision"):
        want = expected[key]
        ok(report[key] == (want if isinstance(want, str) else pytest.approx(want)),
           f"The replayed {key} must match the saved predictions and the selected evaluation settings.")
