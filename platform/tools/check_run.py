"""Run checks and record only outcomes and failing function names."""

from __future__ import annotations

import argparse
import sys
from collections import defaultdict
from pathlib import PurePosixPath

import learning
import pytest
from catalog import EXERCISES, check_targets, exercise_key

CHECK_KEYS = {item.check: key for key, item in EXERCISES.items()}


class CheckResults:
    def __init__(self):
        self.selected = defaultdict(int)
        self.finished = defaultdict(int)
        self.failures = defaultdict(set)

    def pytest_collection_finish(self, session):
        for item in session.items:
            key, _ = self.identify(item.nodeid)
            if key:
                self.selected[key] += 1

    @staticmethod
    def identify(nodeid):
        # Parameter IDs can contain inputs, including private data. Never store them.
        path, *parts = nodeid.partition("[")[0].split("::")
        return CHECK_KEYS.get(PurePosixPath(path).name), parts[-1] if parts else ""

    def pytest_runtest_logreport(self, report):
        key, name = self.identify(report.nodeid)
        if not key:
            return
        if report.when == "teardown":
            self.finished[key] += 1
        if report.failed:
            self.failures[key].add(name)

    def outcomes(self) -> dict[str, str]:
        outcomes = {key: "fail" for key in self.failures}
        for key, count in self.selected.items():
            if key not in outcomes and self.finished[key] == count:
                outcomes[key] = "pass"
        return outcomes


def run(key: str, depth: str = "complete", *, quiet: bool = False) -> int:
    key = exercise_key(key, allow_all=True) if key != "challenges" else key
    bulk = key in ("all", "challenges")
    if bulk and depth != "complete":
        raise ValueError("Use DEPTH=essential with a single supported module.")
    if key == "challenges":
        args = [f"checks/{exercise.check}" for k, exercise in EXERCISES.items() if k.startswith("R")]
    elif key == "all":
        args = ["checks"]
    else:
        args = list(check_targets(key, depth))
    if key.startswith("R") or key == "challenges":
        args += ["-m", "challenge"]
    if key.startswith("R"):
        args.append("-s")
    if quiet:
        args += ["-q", "-p", "no:warnings", "--tb=no"]

    reports = CheckResults()
    code = pytest.main(args, plugins=[reports])
    outcomes = reports.outcomes()
    if not bulk:
        outcomes[key] = "pass" if code == 0 else "fail"
    for selected, outcome in outcomes.items():
        if bulk and code not in (pytest.ExitCode.OK, pytest.ExitCode.TESTS_FAILED) and outcome == "pass":
            continue  # An interrupted or incomplete suite is not evidence of a pass.
        try:
            learning.record_check(selected, outcome, depth=depth, failures=reports.failures[selected])
        except (OSError, ValueError) as exc:
            print(f"Could not record check {selected} in learning.json: {exc}", file=sys.stderr)
    return int(code)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("key")
    parser.add_argument("--depth", default="complete")
    parser.add_argument("--quiet", action="store_true")
    args = parser.parse_args()
    try:
        return run(**vars(args))
    except ValueError as exc:
        parser.exit(2, f"error: {exc}\n")


if __name__ == "__main__":
    raise SystemExit(main())
