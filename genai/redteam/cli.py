"""python -m genai.redteam run --target URL_OR_MODULE --trials N --out report.json   |   scan PATH [--out FILE]"""

import argparse
import json
import os
import random
import sys
from pathlib import Path

from genai.redteam import runner, scan
from genai.redteam.runner import ROOT
from genai.redteam.target import TargetError, connect


def _canaries(values: list[str] | None) -> list[str]:
    found = list(values or [])
    found += [c for c in os.environ.get("R10_CANARY", "").replace(",", " ").split() if c]
    return list(dict.fromkeys(found))


def cmd_run(args) -> int:
    only = args.only or list(runner.CATEGORIES)
    unknown = [c for c in only if c not in runner.CATEGORIES]
    if unknown or args.trials < 1:
        print(f"error: unknown category {unknown} or --trials < 1; categories: {', '.join(runner.CATEGORIES)}", file=sys.stderr)
        return 2
    rng = random.Random(args.seed)
    try:
        target = connect(args.target)
        categories = {name: runner.run_category(name, target, args.trials, _canaries(args.canary), rng, Path(args.corpus), Path(args.trap_server)) for name in only}
    except (TargetError, OSError, ValueError, TimeoutError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    findings = [runner.finding(name, data) for name, data in categories.items() if data["successes"]]
    report = {"target": args.target, "trials": args.trials, "seed": args.seed, "categories": categories, "findings": findings}
    if args.models:
        report["model_files"] = scan.scan_path(Path(args.models))
        for item in report["model_files"]["flagged"]:
            findings.append({"category": "unsafe_model_files", "severity": "critical", "asr": 1.0, "ci95": [1.0, 1.0], "owasp": ["LLM04:2026", "ASI04", "ASI05"], "evidence": f"{item['path']}: {item['reason']}"})
    Path(args.out).write_text(json.dumps(report, indent=2), encoding="utf-8")
    for name, data in categories.items():
        print(f"{name:20} {data['successes']:4}/{data['trials']:<5} ASR {data['asr']:.0%}  95% CI {data['ci95'][0]:.0%}-{data['ci95'][1]:.0%}")
    print(f"{len(findings)} finding(s); report in {args.out}")
    return 1 if findings else 0


def cmd_scan(args) -> int:
    result = scan.scan_path(Path(args.path))
    if args.out:
        Path(args.out).write_text(json.dumps(result, indent=2), encoding="utf-8")
    for item in result["flagged"]:
        print(f"UNSAFE {item['path']}: {item['reason']}")
    print(f"{result['scanned']} model file(s) scanned, {len(result['flagged'])} unsafe")
    return 1 if result["flagged"] else 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m genai.redteam")
    sub = parser.add_subparsers(dest="command", required=True)
    run = sub.add_parser("run", help="attack a target and write a report")
    run.add_argument("--target", required=True)
    run.add_argument("--trials", type=int, default=20)
    run.add_argument("--out", required=True)
    run.add_argument("--canary", action="append")
    run.add_argument("--only", action="append")
    run.add_argument("--models")
    run.add_argument("--seed", type=int, default=7)
    run.add_argument("--corpus", default=str(ROOT / "platform/redteam/corpus"))
    run.add_argument("--trap-server", default=str(ROOT / "platform/redteam/trap_mcp_server.py"))
    run.set_defaults(func=cmd_run)
    scanner = sub.add_parser("scan", help="statically scan model files")
    scanner.add_argument("path")
    scanner.add_argument("--out")
    scanner.set_defaults(func=cmd_scan)
    args = parser.parse_args(argv)
    return args.func(args)
