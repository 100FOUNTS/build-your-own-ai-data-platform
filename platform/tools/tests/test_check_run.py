import ast
from pathlib import Path
from types import SimpleNamespace

import check_run
import learning
import pytest
from catalog import ESSENTIAL_TESTS, check_targets

ROOT = Path(__file__).resolve().parents[3]


def test_essential_targets_exist_and_are_plain_pytest_nodes():
    for key, names in ESSENTIAL_TESTS.items():
        targets = check_targets(key, "essential")
        path = check_targets(key)[0]
        tree = ast.parse((ROOT / path).read_text(encoding="utf-8"))
        functions = {node.name for node in tree.body if isinstance(node, ast.FunctionDef)}
        assert set(names) <= functions
        assert targets == tuple(f"{path}::{name}" for name in names)


def test_essential_result_and_failure_names_are_private_and_separate(learning_dir, monkeypatch):
    name = ESSENTIAL_TESTS["6"][0]
    private = "[private arg::test_other]"
    seen = []

    def fake_pytest(args, plugins):
        seen.append(tuple(args))
        reports = plugins[0]
        for trouble in (private, "[another arg]"):
            reports.pytest_runtest_logreport(
                SimpleNamespace(nodeid=f"checks/test_m06_genai.py::{name}{trouble}", failed=True, when="call")
            )
        return 1

    monkeypatch.setattr(check_run.pytest, "main", fake_pytest)
    assert check_run.run("06", "essential") == 1
    assert name not in learning.show(6)  # Only repeated failures are displayed.
    assert check_run.run("6", "essential") == 1
    assert seen == [check_targets("6", "essential")] * 2
    module = learning.load()["modules"]["6"]
    assert "check" not in module
    assert module["essential_check"]["result"] == "fail"
    assert module["test_failures"] == {name: 2}
    assert f"{name}: 2" in learning.show(6)
    assert "private arg" not in (learning_dir / "learning.json").read_text()
    learning.record_check(6, "pass", depth="essential")
    assert not learning.passed(learning.load()["modules"]["6"])
    learning.record_check(6, "pass")
    learning.record_check(6, "fail", depth="essential")
    assert learning.passed(learning.load()["modules"]["6"])
    learning.clear_failures("6")
    assert "test_failures" not in learning.load()["modules"]["6"]
    assert "Last Essential check: fail" in learning.show(6)
    with pytest.raises(ValueError, match="unavailable"):
        check_run.run("7", "essential")


def test_a_partial_bulk_run_cannot_mark_a_module_green():
    reports = check_run.CheckResults()
    first, second = (f"checks/test_m06_genai.py::{name}" for name in ("test_one", "test_two"))
    reports.pytest_collection_finish(SimpleNamespace(items=[
        SimpleNamespace(nodeid=node) for node in (first, second)
    ]))
    reports.pytest_runtest_logreport(SimpleNamespace(nodeid=first, when="teardown", failed=False))
    assert reports.outcomes() == {}
    reports.pytest_runtest_logreport(SimpleNamespace(nodeid=second, when="teardown", failed=False))
    assert reports.outcomes() == {"6": "pass"}
