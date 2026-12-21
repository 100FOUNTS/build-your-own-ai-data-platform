"""Measure llama-server requests and size a replica pool from saved observations."""

from __future__ import annotations

import argparse
import json
import math
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import httpx


def measure(url, prompts, concurrency, cache_prompt, n_predict, timeout_s):
    started = time.perf_counter()

    def request(item):
        index, prompt = item
        start_s = time.perf_counter() - started
        status = generated = evaluated = cached = 0
        try:
            response = client.post("/completion", json=dict(
                prompt=prompt, stream=False, cache_prompt=cache_prompt, n_predict=n_predict, temperature=0,
            ))
            status = response.status_code
            if status == 200:
                timings = response.json()["timings"]
                generated, evaluated, cached = (timings[key] for key in ("predicted_n", "prompt_n", "cache_n"))
                if any(type(value) is not int or value < 0 for value in (generated, evaluated, cached)):
                    raise ValueError("Invalid token count.")
        except (httpx.RequestError, ValueError, KeyError, TypeError):
            status = generated = evaluated = cached = 0
        return dict(index=index, start_s=start_s, end_s=time.perf_counter() - started,
                    status=status, generated_tokens=generated, prompt_tokens=evaluated, cached_tokens=cached)

    with httpx.Client(base_url=url, timeout=timeout_s, trust_env=False,
                      limits=httpx.Limits(max_connections=concurrency)) as client:
        with ThreadPoolExecutor(max_workers=concurrency) as pool:
            requests = list(pool.map(request, enumerate(prompts)))
    return dict(concurrency=concurrency, requests=requests)


def capacity_plan(runs, slo_ms, peak_rps):
    curve = []
    saturation = None
    for run in sorted(runs, key=lambda item: item["concurrency"]):
        requests = run["requests"]
        duration = max(row["end_s"] for row in requests) - min(row["start_s"] for row in requests)
        good = [r for r in requests if r["status"] == 200]
        latencies = sorted((r["end_s"] - r["start_s"]) * 1000 for r in good)
        p95 = latencies[math.ceil(0.95 * len(good)) - 1] if good else None
        rps = len(good) / duration
        concurrency = run["concurrency"]
        passes = len(good) == len(requests) and p95 is not None and p95 <= slo_ms
        if saturation is None and (not passes or (curve and rps < 1.10 * curve[-1]["requests_per_s"])):
            saturation = concurrency
        curve.append(dict(
            concurrency=concurrency, p95_ms=p95, requests_per_s=rps, passes=passes,
            generated_tokens_per_s=sum(row["generated_tokens"] for row in good) / duration,
            error_rate=1 - len(good) / len(requests),
        ))
    eligible = [row for row in curve if row["passes"]]
    selected = max(eligible, key=lambda row: row["requests_per_s"], default=None)
    safe = 0.7 * selected["requests_per_s"] if selected else 0.0
    return dict(curve=curve, saturation_concurrency=saturation,
                recommended_concurrency=selected["concurrency"] if selected else None,
                safe_rps_per_replica=safe, replicas=math.ceil(peak_rps / safe) if safe else None)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--url", default="http://127.0.0.1:8090")
    parser.add_argument("--prompts", type=Path, default=Path("platform/challenges/r13/prompts.json"))
    parser.add_argument("--levels", type=int, nargs="+", default=[1, 2, 4, 8])
    parser.add_argument("--n-predict", type=int, default=24)
    parser.add_argument("--timeout", type=float, default=15)
    parser.add_argument("--slo-ms", type=float, default=2000)
    parser.add_argument("--peak-rps", type=float, default=6)
    parser.add_argument("--cache", action=argparse.BooleanOptionalAction, default=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    prompts = json.loads(args.prompts.read_text(encoding="utf-8"))
    runs = []
    for concurrency in args.levels:
        measure(args.url, prompts[:concurrency], concurrency, args.cache, args.n_predict, args.timeout)
        runs.append(measure(args.url, prompts, concurrency, args.cache, args.n_predict, args.timeout))
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps({
        "runs": runs, "plan": capacity_plan(runs, args.slo_ms, args.peak_rps),
        "slo_ms": args.slo_ms, "peak_rps": args.peak_rps, "cache_prompt": args.cache,
        "n_predict": args.n_predict, "timeout_s": args.timeout, "url": args.url,
    }, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
