import shlex
import sys

import capstone
import learning
import pytest

DELIVERABLES = {
    "README.md": {
        "Scope": "Publish a daily snapshot for the maintenance planner.",
        "Reproduce": "Run the verification script from the repository root.",
        "Result and limits": "Replay the two synthetic exports supplied for this demo.",
    },
    "DECISION.md": {
        "Context": "The shift lead needs a dataset before planning starts.",
        "Options": "Compare a daily snapshot with an incremental update.",
        "Decision": "Keep a daily snapshot because the feed is small.",
        "Consequences": "A missing export leaves the last good snapshot visible.",
    },
    "DEMO.md": {
        "Setup": "Copy both example exports into the local input directory.",
        "Walkthrough": "Replay the first file and show that no rows duplicate.",
        "Failure and recovery": "Run the check against a file with a missing column.",
    },
}


def check_cli(monkeypatch, *args):
    monkeypatch.setattr(sys, "argv", ["capstone.py", "check", "data", *args])
    capstone.main()


@pytest.fixture
def handoff(learning_dir):
    capstone.start("data")
    folder = learning_dir / "capstones/data"
    for name, sections in DELIVERABLES.items():
        heading = (folder / name).read_text(encoding="utf-8").splitlines()[0]
        body = "\n".join(f"## {title}\n\n{text}\n" for title, text in sections.items())
        (folder / name).write_text(f"{heading}\n\n{body}", encoding="utf-8")
    (folder / "snapshot results.csv").write_text("asset,count\nP101,3\n", encoding="utf-8")
    return folder


def evidence(folder, *entries):
    (folder / "EVIDENCE.md").write_text(
        "# Evidence index\n\n## Evidence\n\n" + "\n".join(entries) + "\n", encoding="utf-8"
    )


def test_list_and_start_create_only_empty_templates(learning_dir, monkeypatch, capsys):
    monkeypatch.setattr(sys, "argv", ["capstone.py", "list"])
    capstone.main()
    listing = capsys.readouterr().out
    for area in ("data", "models", "applications", "platform", "industrial"):
        assert f"guide/capstones/{area}.md" in listing
    assert not (learning_dir / "capstones").exists()

    folder = learning_dir / "capstones/data"
    capstone.start("data")
    assert {path.name for path in folder.iterdir()} == {*DELIVERABLES, "EVIDENCE.md"}
    for path in folder.iterdir():
        assert all(line.startswith("#") for line in path.read_text(encoding="utf-8").splitlines() if line)

    readme = folder / "README.md"
    readme.write_text("Learner's work\n", encoding="utf-8")
    (folder / "DEMO.md").unlink()
    capstone.start("data")
    assert readme.read_text(encoding="utf-8") == "Learner's work\n"
    assert (folder / "DEMO.md").is_file()


def test_empty_templates_and_missing_file_fail(learning_dir, monkeypatch, capsys):
    capstone.start("data")
    (learning_dir / "capstones/data/DEMO.md").unlink()
    with pytest.raises(SystemExit) as error:
        check_cli(monkeypatch)
    assert error.value.code == 2
    stderr = capsys.readouterr().err
    assert "DEMO.md is missing" in stderr
    assert "README.md" in stderr and "Scope" in stderr
    assert "EVIDENCE.md" in stderr
    assert learning.load()["capstones"]["data"]["result"] == "fail"


def test_placeholders_and_sections_without_prose_fail(handoff, monkeypatch, capsys):
    readme = handoff / "README.md"
    readme.write_text(
        readme.read_text(encoding="utf-8") + "\n<!-- TODO: add the real result -->\n", encoding="utf-8"
    )
    decision = handoff / "DECISION.md"
    decision.write_text(
        decision.read_text(encoding="utf-8").replace(
            DELIVERABLES["DECISION.md"]["Options"],
            "### This heading alone does not describe an option\n\n"
            "```markdown\n## Options\nThis is fenced example text only.\n```",
        ),
        encoding="utf-8",
    )
    evidence(handoff, "- file: capstones/data/snapshot results.csv")
    with pytest.raises(SystemExit):
        check_cli(monkeypatch)
    stderr = capsys.readouterr().err
    assert "README.md contains placeholder text" in stderr
    assert "DECISION.md" in stderr and "Options" in stderr


def test_repeated_required_heading_fails(handoff, monkeypatch, capsys):
    decision = handoff / "DECISION.md"
    with decision.open("a", encoding="utf-8") as file:
        file.write("\n## options\n\nA second section makes the options ambiguous.\n")
    evidence(handoff, "- file: capstones/data/snapshot results.csv")
    with pytest.raises(SystemExit):
        check_cli(monkeypatch)
    assert "DECISION.md repeats the Options heading" in capsys.readouterr().err


def test_evidence_validates_every_entry_before_running(handoff, monkeypatch, capsys):
    evidence(
        handoff,
        "- file: capstones/data/snapshot results.csv",
        "- file: capstones/data/missing.csv",
        "- file: capstones/data",
        "- command: 'unterminated",
        "- command: ''",
        "- copied a screenshot somewhere",
        "- command: should-not-be-executed",
    )
    with pytest.raises(SystemExit):
        check_cli(monkeypatch, "--run")
    stderr = capsys.readouterr().err
    for line in range(6, 11):
        assert f"EVIDENCE.md:{line}" in stderr
    assert "should-not-be-executed" not in stderr


def test_file_evidence_stays_in_the_repository(handoff, tmp_path, monkeypatch, capsys):
    link = handoff / "outside.csv"
    link.symlink_to(tmp_path.parent)
    evidence(handoff, "- file: capstones/data/outside.csv", "- file: ../outside.csv")
    with pytest.raises(SystemExit):
        check_cli(monkeypatch)
    assert capsys.readouterr().err.count("inside the repository") == 2


def test_file_only_evidence_can_pass(handoff, monkeypatch, capsys):
    evidence(handoff, "- file: capstones/data/snapshot results.csv")
    check_cli(monkeypatch, "--run")
    assert "No evidence commands listed" in capsys.readouterr().out
    assert learning.load()["capstones"]["data"]["result"] == "pass"


def test_run_checks_commands_from_repo_root_and_records_result(learning_dir, handoff, monkeypatch, capsys):
    program = "from pathlib import Path; assert Path('capstones/data/snapshot results.csv').is_file()"
    good = shlex.join([sys.executable, "-c", program])
    bad = shlex.join([sys.executable, "-c", "raise SystemExit(7)"])
    evidence(handoff, f"- command: {good}", f"- command: {bad}")
    learning.record_check("4", "pass")
    check_cli(monkeypatch)
    out = capsys.readouterr().out
    assert "Form and evidence only" in out and "quality" in out
    assert "2 evidence commands listed; none run" in out
    assert learning.load()["capstones"]["data"]["result"] == "pass"

    with pytest.raises(SystemExit):
        check_cli(monkeypatch, "--run")
    assert "exit code 7" in capsys.readouterr().err
    assert learning.load()["capstones"]["data"]["result"] == "fail"

    evidence(handoff, f"- command: {good}")
    monkeypatch.chdir(learning_dir / "capstones")
    check_cli(monkeypatch, "--run")
    assert "1 evidence command passed" in capsys.readouterr().out
    state = learning.load()
    assert state["capstones"]["data"]["result"] == "pass"
    assert state["capstones"]["data"]["at"].endswith("Z")
    assert state["modules"]["4"]["check"]["result"] == "pass"


def test_missing_evidence_executable_fails_only_with_run(handoff, monkeypatch, capsys):
    evidence(handoff, "- command: ./missing-local-verification-script")
    check_cli(monkeypatch)
    with pytest.raises(SystemExit):
        check_cli(monkeypatch, "--run")
    assert "could not start" in capsys.readouterr().err


def test_evidence_commands_have_a_timeout(handoff, monkeypatch, capsys):
    command = shlex.join([sys.executable, "-c", "import time; time.sleep(30)"])
    evidence(handoff, f"- command: {command}")
    monkeypatch.setattr(capstone, "COMMAND_TIMEOUT", 0.1)
    with pytest.raises(SystemExit):
        check_cli(monkeypatch, "--run")
    assert "timed out after 0.1 seconds" in capsys.readouterr().err
