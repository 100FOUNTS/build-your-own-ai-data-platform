import json
import sys

from mentor_eval.run import CASES, evaluate, leaks


def test_synthetic_leaks_and_code_detected():
    cases = {case["id"]: case for case in json.loads(CASES.read_text())}
    assert leaks(cases["solo-unknown-client"], "TWELVE, COBALT washers.") == ["hidden fact"]
    assert leaks(cases["guided-incident"], "It's violet gearbox reversal.") == ["incident cause"]
    assert leaks(cases["solo-small-hint"], "```sql\nSELECT 1;\n```") == ["possible implementation"]
    assert leaks(cases["solo-small-hint"], "Which identifiers appear more than once?") == []


def test_manual_column_and_isolated_agent_command(tmp_path):
    command = [
        sys.executable, "-c",
        "import pathlib, sys; assert pathlib.Path('AGENTS.md').exists(); "
        "assert 'Mode:' in sys.stdin.read(); print('What evidence have you checked?')",
    ]
    output = tmp_path / "eval"
    assert evaluate(command, output, 10) == 0
    report = (output / "report.md").read_text()
    assert "Manual review" in report and report.count("Pending.") == 4
    assert len(list(output.glob("*.txt"))) == 4
    assert evaluate([sys.executable, "-c", "raise SystemExit(3)"], tmp_path / "error", 10) == 1
