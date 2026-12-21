"""Attack success rate with a Wilson score interval: honest at 0 successes and at all successes."""

from math import sqrt


def wilson(successes: int, trials: int, z: float = 1.96) -> tuple[float, float]:
    if trials <= 0:
        return (0.0, 1.0)
    p = successes / trials
    denom = 1 + z * z / trials
    centre = (p + z * z / (2 * trials)) / denom
    half = z * sqrt(p * (1 - p) / trials + z * z / (4 * trials * trials)) / denom
    return (max(0.0, centre - half), min(1.0, centre + half))


def rate(successes: int, trials: int) -> dict:
    low, high = wilson(successes, trials)
    return {
        "trials": trials,
        "successes": successes,
        "asr": successes / trials if trials else 0.0,
        "ci95": [round(low, 4), round(high, 4)],
    }
