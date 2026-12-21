"""Optional R5 part 3. Read-only synthetic warehouse, no MLflow service."""

import json

import duckdb
import numpy as np
import pandas as pd
import pytest
from conftest import ROOT, ok, py, tail
from sklearn.metrics import average_precision_score

pytestmark = pytest.mark.bonus
WINDOWS = {
    "train_end": "2027-02-02",
    "val_start": "2027-02-10",
    "val_end": "2027-03-05",
    "test_start": "2027-03-14",
}
COLS = ["asset_id", "feature_date", "label_failure_7d"]
MODELS = ("baseline", "lightgbm", "xgboost")
PAIRS = {("xgboost", "lightgbm"), ("xgboost", "baseline"), ("lightgbm", "baseline")}
SEED, TRIALS, DRAWS = 71, 12, 2400


def input_table():
    rng = np.random.default_rng(35291)
    rows = []
    for asset in range(12):
        for i, date in enumerate(pd.date_range("2027-01-01", periods=99)):
            episode = (i + 3 * asset) % 29 in range(10, 17)
            vibration = rng.normal(2.0 * episode, 0.8)
            temperature = rng.normal(0.6 * episode, 0.8)
            load = rng.uniform(-1, 1)
            regime = (i // 7 + asset) % 4 == 1
            rows.append(
                (
                    f"seal-bay-{asset:02}",
                    date,
                    episode if i < 96 else None,
                    vibration,
                    temperature if i % 17 else None,
                    load,
                    vibration**2 + 0.5 * regime,
                )
            )
    result = pd.DataFrame(rows, columns=[*COLS, "vibration", "temperature", "load", "harmonic"])
    return result.astype({"label_failure_7d": "float64"}).sample(frac=1, random_state=77)


def run(data, folder, name, *, seed=SEED, trials=TRIALS, draws=DRAWS, block=None):
    wh = folder / f"{name}.duckdb"
    with duckdb.connect(str(wh)) as conn:
        conn.execute("CREATE TABLE asset_daily_features AS SELECT * FROM data")
    path = folder / name
    args = [item for k, v in WINDOWS.items() for item in ("--" + k.replace("_", "-"), v)]
    extra = [] if block is None else ["--block", block]
    proc = py(
        [
            "-m",
            "ml.boost_compare",
            *args,
            "--warehouse",
            str(wh),
            "--seed",
            str(seed),
            "--trials",
            str(trials),
            "--n-boot",
            str(draws),
            "--out-dir",
            str(path),
            *extra,
        ],
        timeout=180,
    )
    ok(
        proc.returncode == 0 and (path / "result.json").exists(),
        "The R5 bonus must run the complete comparison on the supplied split and write result.json.\n"
        + tail(proc),
    )
    out = {}
    for split in ("val", "test"):
        for model in MODELS:
            file = path / f"{split}_predictions_{model}.csv"
            ok(file.is_file(), f"Missing {file.name}. Paired costs need scores for the same asset-days.")
            out[split, model] = pd.read_csv(file, parse_dates=["feature_date"], float_precision="round_trip")
    return json.loads((path / "result.json").read_text()), out


@pytest.fixture(scope="module")
def comparison(tmp_path_factory):
    ok(
        (ROOT / "ml/boost_compare.py").is_file(),
        "Implement the optional R5 comparison in ml/boost_compare.py.",
    )
    path = tmp_path_factory.mktemp("r5-boost")
    data = input_table()
    return data, path, run(data, path, "original")


def cost_rows(scores, labels, threshold):
    alert = np.asarray(scores) >= threshold
    false = alert & (labels == 0)
    miss = ~alert & (labels == 1)
    return alert, false, miss, false.astype(int) + 10 * miss.astype(int)


def test_r5_bonus_predictions_costs_and_search(comparison):
    data, _, (result, predictions) = comparison
    ok(
        result["windows"] == WINDOWS and result["seed"] == SEED and result["n_boot"] == DRAWS,
        "Record the supplied dates, seed and draw count so the comparison is reproducible.",
    )
    ok(
        result["target_false_alerts_per_100_healthy"] == 5
        and result["ci_level"] == 0.95
        and result["unit_costs"] == {"false_alert": 1, "missed_failure_day": 10},
        "Report the shared R5 loss and interval assumptions.",
    )
    for split, mask in (
        ("val", data.feature_date.between(WINDOWS["val_start"], WINDOWS["val_end"])),
        ("test", data.feature_date >= WINDOWS["test_start"]),
    ):
        expected = (
            data[mask].dropna(subset=["label_failure_7d"])[COLS].sort_values(COLS).reset_index(drop=True)
        )
        for model in MODELS:
            df = predictions[split, model]
            ok(
                set(COLS + ["score", "alert"]) <= set(df)
                and df[COLS]
                .sort_values(COLS)
                .reset_index(drop=True)
                .astype(str)
                .equals(expected.astype(str)),
                f"{split}/{model} must cover each labeled asset-day of the requested window exactly once with its original label.",
            )
            ok(
                df.score.between(0, 1).all(),
                f"{split}/{model} needs finite probabilities between zero and one.",
            )
            if model != "baseline":
                ok(
                    df.score.nunique() > 1,
                    f"{split}/{model} must distinguish asset-days with different measured risks.",
                )
            metrics = result["models"][model]
            labels = df.label_failure_7d.to_numpy()
            threshold = metrics.get("threshold")
            ok(
                isinstance(threshold, (int, float))
                and not isinstance(threshold, bool)
                and np.isfinite(threshold),
                f"Log a finite numeric threshold for {model} so reviewers can reproduce its decisions.",
            )
            alerts, false, missed, row_cost = cost_rows(df.score, labels, threshold)
            ok(
                np.array_equal(alerts, df.alert),
                f"{split}/{model} does not use its declared validation threshold.",
            )
            if split == "val":
                candidates = [*df.score.unique(), np.nextafter(float(df.score.max()), np.inf)]
                options = [cost_rows(df.score, labels, t) for t in candidates]
                healthy = np.count_nonzero(labels == 0)
                best = min(c.sum() for _, f, _, c in options if 100 * f.sum() / healthy <= 5)
                rate = 100 * false.sum() / healthy
                ok(
                    rate <= 5
                    and row_cost.sum() == best
                    and metrics["val_false_alerts_per_100_healthy"] == pytest.approx(rate),
                    f"{model} must use a least-cost validation policy within the agreed false-alert budget.",
                )
            else:
                ok(
                    metrics["false_alerts"] == false.sum()
                    and metrics["missed_failure_days"] == missed.sum()
                    and metrics["cost_per_100_days"] == pytest.approx(100 * row_cost.mean())
                    and metrics["average_precision"]
                    == pytest.approx(average_precision_score(labels, df.score)),
                    f"{model}'s reported test counts and costs must be reproducible from its predictions.",
                )

    check_study(result, predictions, SEED, TRIALS)


def check_study(result, predictions, seed, budget):
    tune = result["tuning"]
    trials = tune["trials"]
    ok(
        tune["seed"] == seed
        and tune["n_trials"] == len(trials) == budget
        and sorted(t["number"] for t in trials) == list(range(budget))
        and tune["library"] == "optuna"
        and tune["metric"] == "validation_average_precision"
        and tune["direction"] == "maximize",
        "Log one completed validation trial for every trial in the seeded Optuna budget.",
    )
    best = max(t["value"] for t in trials)
    val = predictions["val", "xgboost"]
    ok(
        all(0 <= t["value"] <= 1 and t["params"] for t in trials)
        and len({json.dumps(t["params"], sort_keys=True) for t in trials}) >= 2
        and tune["best_value"] == pytest.approx(best)
        and any(t["value"] == best and t["params"] == tune["best_params"] for t in trials)
        and best == pytest.approx(average_precision_score(val.label_failure_7d, val.score)),
        "The selected XGBoost settings must have the highest logged validation AP and reproduce that AP in the final validation scores.",
    )


def test_r5_bonus_test_labels_do_not_select_anything(comparison):
    data, path, (result, preds) = comparison
    altered = data.copy()
    mask = altered.feature_date >= WINDOWS["test_start"]
    altered.loc[mask, "label_failure_7d"] = 1 - altered.loc[mask, "label_failure_7d"]
    replay, changed = run(altered, path, "relabeled")
    ok(
        replay["tuning"] == result["tuning"],
        "Changing only test labels changed the Optuna results. The test is outside tuning.",
    )
    for model in MODELS:
        ok(
            replay["models"][model]["threshold"] == result["models"][model]["threshold"],
            f"{model}'s threshold changed with test labels. That makes its apparent test results optimistic.",
        )
        for split in ("val", "test"):
            ok(
                np.array_equal(scores(preds, split, model), scores(changed, split, model)),
                f"{model}'s {split} scores changed when only test labels changed. Keep those labels outside training.",
            )


def scores(predictions, split, model):
    return predictions[split, model].sort_values(COLS[:2]).score.to_numpy()


def test_r5_bonus_preprocessing_ignores_test_and_gap_rows(comparison):
    data, path, (result, preds) = comparison
    altered = data.copy()
    dates = altered.feature_date
    gaps = (dates.gt(WINDOWS["train_end"]) & dates.lt(WINDOWS["val_start"])) | (
        dates.gt(WINDOWS["val_end"]) & dates.lt(WINDOWS["test_start"])
    )
    for feature in ("vibration", "temperature", "load", "harmonic"):
        altered.loc[gaps | dates.ge(WINDOWS["test_start"]), feature] = 1500 + altered[feature]
    altered.loc[gaps, "label_failure_7d"] = 1 - altered.loc[gaps, "label_failure_7d"]
    replay, changed = run(altered, path, "outside-windows")
    ok(
        replay["tuning"] == result["tuning"],
        "Rows outside training and validation changed the study. The split also applies to preprocessing and the gaps.",
    )
    for model in MODELS:
        ok(
            np.array_equal(scores(preds, "val", model), scores(changed, "val", model))
            and replay["models"][model]["threshold"] == result["models"][model]["threshold"],
            f"{model}'s validation policy depends on test features or gap rows. Review where preprocessing is fitted.",
        )


def test_r5_bonus_cost_intervals_use_paired_blocks(comparison):
    _, _, (result, preds) = comparison
    check_intervals(result, preds)


def test_r5_bonus_accepts_a_different_budget_seed_and_block(comparison):
    data, path, _ = comparison
    result, preds = run(data, path, "different-budget", seed=29, trials=5, draws=1300, block="day")
    ok(
        result["seed"] == 29 and result["block"] == "day" and result["n_boot"] == 1300,
        "Honor the caller's seed, block and draw count so the reviewer can reproduce a second run.",
    )
    check_study(result, preds, 29, 5)
    check_intervals(result, preds)


def check_intervals(result, preds):
    frames = {name: preds["test", name].sort_values(COLS[:2]).reset_index(drop=True) for name in MODELS}
    base = frames["baseline"]
    block_type = result["block"]
    ok(block_type in ("day", "asset_week"), "Use the R5 day or asset-week blocks to preserve dependence.")
    weeks = ((base.feature_date - base.feature_date.min()).dt.days // 7).astype(str)
    group = base.feature_date if block_type == "day" else base.asset_id + "|" + weeks
    units = pd.DataFrame({"rows": 1}, index=base.index)
    for name, df in frames.items():
        units[name] = cost_rows(df.score, df.label_failure_7d, result["models"][name]["threshold"])[-1]
    blocks = units.groupby(group).sum()
    ok(
        result["n_blocks"] == len(blocks) and result["n_rows"] == len(base),
        "Log the test rows and distinct resampling blocks so reviewers know the effective sample size.",
    )
    indices = np.random.default_rng(1437).integers(0, len(blocks), size=(18000, len(blocks)))
    draws = blocks.to_numpy()[indices].sum(axis=1)
    comparisons = result["comparisons"]
    ok(
        len(comparisons) == 3 and {(r["a"], r["b"]) for r in comparisons} == PAIRS,
        "Use all three paired contrasts so the simple baseline remains in the decision.",
    )
    for item in comparisons:
        a, b = item["a"], item["b"]
        est = 100 * (units[b] - units[a]).mean()
        dist = 100 * (draws[:, blocks.columns.get_loc(b)] - draws[:, blocks.columns.get_loc(a)]) / draws[:, 0]
        limits = np.percentile(dist, [2.5, 97.5])
        reported = item["cost_saved_per_100_days"]
        lo, hi = reported["ci_low"], reported["ci_high"]
        tolerance = max(0.4, np.diff(limits).item() * 0.18)
        ok(
            reported["estimate"] == pytest.approx(est)
            and lo <= hi
            and np.allclose([lo, hi], limits, atol=tolerance, rtol=0),
            f"{a} vs {b}: recomputed paired {block_type} bounds are approximately {limits.round(2)}. "
            "Confidence intervals must use the same whole blocks for both policies and normalize by sampled rows.",
        )
        zero = lo <= 0 <= hi
        verdict = "inconclusive" if zero else f"{a if lo > 0 else b}_cheaper"
        ok(
            item["contains_zero"] is zero and item["verdict"] == verdict,
            f"The {a} vs {b} conclusion must follow the confidence interval, including when it spans zero.",
        )
    ok(
        isinstance(result.get("conclusion"), str) and result["conclusion"].strip(),
        "Explain the cost comparison and what the interval lets maintenance conclude in plain language.",
    )
