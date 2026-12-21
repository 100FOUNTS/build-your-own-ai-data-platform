"""Challenge R5, part 3 (bonus) - XGBoost tuned with Optuna against LightGBM and a simple baseline.

    python -m ml.boost_compare --train-end 2026-08-03 --val-start 2026-08-10 --val-end 2026-08-27 \
        --test-start 2026-09-03 --seed 7 --trials 20 --n-boot 2000 --out-dir /tmp/boost

PRIVATE REFERENCE SOLUTION (not shipped in the repository).
"""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path

import duckdb
import lightgbm as lgb
import numpy as np
import optuna
import pandas as pd
import xgboost as xgb
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import average_precision_score
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from ml.policy_compare import COST_FALSE_ALERT, COST_MISSED_DAY, block_labels

TARGET_FA = 5.0  # false alerts per 100 healthy asset-days
LGBM_PARAMS = {
    "objective": "binary",
    "learning_rate": 0.05,
    "num_leaves": 7,
    "min_child_samples": 10,
    "n_estimators": 300,
    "subsample": 0.8,
    "subsample_freq": 1,
    "colsample_bytree": 0.8,
    "random_state": 7,
    "verbose": -1,
}


def fa_per_100(labels: pd.Series, alerts: pd.Series) -> float:
    healthy = labels == 0
    return 100 * float((alerts & healthy).sum()) / max(int(healthy.sum()), 1)


def validation_cost(labels: pd.Series, alerts: pd.Series) -> float:
    """Business cost of a policy: wasted visits + asset-days with a coming failure and no alert."""
    false_alerts = int((alerts & (labels == 0)).sum())
    missed = int((~alerts & (labels == 1)).sum())
    return COST_FALSE_ALERT * false_alerts + COST_MISSED_DAY * missed


def pick_threshold(val: pd.DataFrame) -> float:
    """The cheapest threshold on validation among those that meet the false-alert target.

    Ties go to the higher threshold (fewer alerts for the same cost)."""
    candidates = [*np.unique(val["score"]), float(val["score"].max()) + 1e-9]
    feasible = [t for t in candidates if fa_per_100(val["label_failure_7d"], val["score"] >= t) <= TARGET_FA]
    best = min(feasible, key=lambda t: (validation_cost(val["label_failure_7d"], val["score"] >= t), -t))
    return float(best)


KEYS = ["asset_id", "feature_date", "label_failure_7d"]
LEVEL = 0.95
MODELS = ("baseline", "lightgbm", "xgboost")
COMPARISONS = (("xgboost", "lightgbm"), ("xgboost", "baseline"), ("lightgbm", "baseline"))


def load(path: str) -> pd.DataFrame:
    con = duckdb.connect(path, read_only=True)
    g = con.execute("select * from asset_daily_features").df()
    con.close()
    g["feature_date"] = pd.to_datetime(g["feature_date"])
    return g.sort_values(["feature_date", "asset_id"]).reset_index(drop=True)


def split(g: pd.DataFrame, a: argparse.Namespace):
    lab = g[g["label_failure_7d"].notna()]
    train_end, val_start, val_end, test_start = (
        pd.Timestamp(x) for x in (a.train_end, a.val_start, a.val_end, a.test_start)
    )
    if (val_start - train_end).days < 7 or (test_start - val_end).days < 7:
        raise SystemExit("windows need a gap of at least 7 days between train, validation and test")
    return (
        lab[lab["feature_date"] <= train_end].copy(),
        lab[lab["feature_date"].between(val_start, val_end)].copy(),
        lab[lab["feature_date"] >= test_start].copy(),
    )


def make_xgb(params: dict, seed: int) -> xgb.XGBClassifier:
    return xgb.XGBClassifier(
        objective="binary:logistic",
        tree_method="hist",
        n_jobs=1,
        random_state=seed,
        verbosity=0,
        eval_metric="logloss",
        **params,
    )


def tune_xgboost(train, val, feats, seed: int, trials: int) -> dict:
    """Optuna TPE with a fixed budget and seed. The objective only sees train (fit) and validation (score)."""
    optuna.logging.set_verbosity(optuna.logging.WARNING)

    def objective(trial: optuna.Trial) -> float:
        params = {
            "n_estimators": trial.suggest_int("n_estimators", 40, 300, step=20),
            "max_depth": trial.suggest_int("max_depth", 2, 5),
            "learning_rate": trial.suggest_float("learning_rate", 0.02, 0.3, log=True),
            "min_child_weight": trial.suggest_float("min_child_weight", 1.0, 10.0),
            "subsample": trial.suggest_float("subsample", 0.6, 1.0),
            "colsample_bytree": trial.suggest_float("colsample_bytree", 0.5, 1.0),
            "reg_lambda": trial.suggest_float("reg_lambda", 1e-2, 10.0, log=True),
        }
        model = make_xgb(params, seed).fit(train[feats], train["label_failure_7d"])
        return float(average_precision_score(val["label_failure_7d"], model.predict_proba(val[feats])[:, 1]))

    study = optuna.create_study(direction="maximize", sampler=optuna.samplers.TPESampler(seed=seed))
    study.optimize(objective, n_trials=trials, n_jobs=1)
    return {
        "library": "optuna",
        "sampler": "TPESampler",
        "metric": "validation_average_precision",
        "direction": "maximize",
        "n_trials": trials,
        "seed": seed,
        "best_params": study.best_params,
        "best_value": float(study.best_value),
        "trials": [{"number": t.number, "params": t.params, "value": float(t.value)} for t in study.trials],
    }


def fit_models(
    train, val, test, feats, tuning: dict, seed: int
) -> dict[str, tuple[pd.DataFrame, pd.DataFrame, float]]:
    y = train["label_failure_7d"]
    baseline = make_pipeline(StandardScaler(), LogisticRegression(max_iter=1000, C=1.0))
    fill = train[feats].median()
    baseline.fit(train[feats].fillna(fill), y)
    lgbm = lgb.LGBMClassifier(**{**LGBM_PARAMS, "random_state": seed, "n_jobs": 1}).fit(train[feats], y)
    xg = make_xgb(tuning["best_params"], seed).fit(train[feats], y)
    scorers = {
        "baseline": lambda d: baseline.predict_proba(d[feats].fillna(fill))[:, 1],
        "lightgbm": lambda d: lgbm.predict_proba(d[feats])[:, 1],
        "xgboost": lambda d: xg.predict_proba(d[feats])[:, 1],
    }
    out = {}
    for name, score in scorers.items():
        v, t = val.copy(), test.copy()
        v["score"] = score(v).astype(np.float64)
        t["score"] = score(t).astype(np.float64)
        thr = pick_threshold(
            v
        )  # the R5 rule: the cheapest threshold on validation among those with <= 5 false alerts per 100
        for d in (v, t):
            d["alert"] = d["score"] >= thr
        out[name] = (v, t, thr)
    return out


def block_sums(test: pd.DataFrame, thresholds: dict[str, float], block: str):
    """One row per block with, for every model, false alerts and missed failure-days, plus the number of rows."""
    df = test.reset_index(drop=True)
    pos = df["label_failure_7d"] == 1
    cols = pd.DataFrame({"n": 1.0}, index=df.index)
    for m, t in thresholds.items():
        a = df[f"score_{m}"] >= t
        cols[f"fa_{m}"], cols[f"mi_{m}"] = (a & ~pos).astype(float), (~a & pos).astype(float)
    return cols.groupby(block_labels(df, block).to_numpy()).sum()


def cost_per_100(fa, mi, n):
    return 100 * (COST_FALSE_ALERT * fa + COST_MISSED_DAY * mi) / n


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--warehouse", default=os.environ.get("WAREHOUSE_PATH", "data/warehouse.duckdb"))
    for k in ("train-end", "val-start", "val-end", "test-start"):
        p.add_argument(f"--{k}", required=True)
    p.add_argument("--seed", type=int, default=7)
    p.add_argument("--trials", type=int, default=20)
    p.add_argument("--n-boot", type=int, default=2000)
    p.add_argument("--block", choices=("asset_week", "day"), default="asset_week")
    p.add_argument("--out-dir", required=True)
    a = p.parse_args()

    if a.trials < 2 or a.n_boot < 1000:
        p.error("Use at least 2 trials and 1000 bootstrap draws.")
    g = load(a.warehouse)
    feats = [c for c in g.columns if c not in KEYS]
    train, val, test = split(g, a)
    tuning = tune_xgboost(train, val, feats, a.seed, a.trials)
    fitted = fit_models(train, val, test, feats, tuning, a.seed)

    out_dir = Path(a.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    test_all = test[["asset_id", "feature_date", "label_failure_7d"]].copy()
    thresholds = {}
    models = {}
    for name, (v, t, thr) in fitted.items():
        thresholds[name] = thr
        test_all[f"score_{name}"] = t["score"].to_numpy()
        cols = ["asset_id", "feature_date", "score", "label_failure_7d", "alert"]
        v[cols].to_csv(out_dir / f"val_predictions_{name}.csv", index=False)
        t[cols].to_csv(out_dir / f"test_predictions_{name}.csv", index=False)
        models[name] = {
            "threshold": float(thr),
            "val_false_alerts_per_100_healthy": fa_per_100(v["label_failure_7d"], v["alert"]),
            "average_precision": float(average_precision_score(t["label_failure_7d"], t["score"])),
        }
    blocks = block_sums(test_all, thresholds, a.block)
    arr = blocks.to_numpy()
    idx = {c: i for i, c in enumerate(blocks.columns)}
    total = arr.sum(axis=0)
    rng = np.random.default_rng(a.seed)
    draws = arr[rng.integers(0, len(arr), size=(a.n_boot, len(arr)))].sum(
        axis=1
    )  # the SAME draws for every model

    def cost(s, m):
        return cost_per_100(s[..., idx[f"fa_{m}"]], s[..., idx[f"mi_{m}"]], s[..., idx["n"]])

    for name in MODELS:
        models[name].update(
            false_alerts=int(total[idx[f"fa_{name}"]]),
            missed_failure_days=int(total[idx[f"mi_{name}"]]),
            cost_per_100_days=float(cost(total, name)),
        )
    lo_q, hi_q = (1 - LEVEL) / 2 * 100, (1 + LEVEL) / 2 * 100
    comparisons = []
    for x, y in COMPARISONS:  # positive = x is cheaper than y
        est, dist = cost(total, y) - cost(total, x), cost(draws, y) - cost(draws, x)
        lo, hi = (float(v) for v in np.percentile(dist, [lo_q, hi_q]))
        verdict = "inconclusive" if lo <= 0 <= hi else (f"{x}_cheaper" if lo > 0 else f"{y}_cheaper")
        comparisons.append(
            {
                "a": x,
                "b": y,
                "cost_saved_per_100_days": {"estimate": float(est), "ci_low": lo, "ci_high": hi},
                "contains_zero": bool(lo <= 0 <= hi),
                "verdict": verdict,
            }
        )
    head = comparisons[0]
    if head["verdict"] == "inconclusive":
        text = (
            f"The 95% interval of the cost difference between xgboost and lightgbm contains 0 ({head['cost_saved_per_100_days']['ci_low']:.2f}"
            f" to {head['cost_saved_per_100_days']['ci_high']:.2f} per 100 asset-days): this test period cannot tell them apart."
            " Keep the simpler model and collect more months before switching."
        )
    else:
        text = f"{head['verdict']}: the interval excludes 0 on this test period; confirm on another window before switching."
    result = {
        "seed": a.seed,
        "n_boot": a.n_boot,
        "ci_level": LEVEL,
        "block": a.block,
        "n_blocks": int(len(arr)),
        "n_rows": int(total[idx["n"]]),
        "windows": {
            "train_end": a.train_end,
            "val_start": a.val_start,
            "val_end": a.val_end,
            "test_start": a.test_start,
        },
        "unit_costs": {"false_alert": COST_FALSE_ALERT, "missed_failure_day": COST_MISSED_DAY},
        "target_false_alerts_per_100_healthy": TARGET_FA,
        "tuning": tuning,
        "models": models,
        "comparisons": comparisons,
        "conclusion": text,
    }
    (out_dir / "result.json").write_text(json.dumps(result, indent=2))
    print(text)


if __name__ == "__main__":
    main()
