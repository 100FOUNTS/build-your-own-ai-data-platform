from repo_checks import link_errors, solution_paths


def test_relative_paths_references_fragments_and_case(tmp_path):
    guide = tmp_path / "guide"
    guide.mkdir()
    (guide / "A file.md").write_text("# Bell & **Pump**\n\n# Bell & Pump\n", encoding="utf-8")
    (tmp_path / "README.md").write_text(
        "[valid][ref]\n[second](guide/A%20file.md#bell--pump-1)\n"
        "[wrong case](guide/a%20file.md)\n[missing](guide/A%20file.md#no-such-section)\n"
        "`[example](fake.md)`\n[external](https://example.invalid)\n"
        "[ref]: <guide/A file.md#bell--pump>\n",
        encoding="utf-8",
    )
    names = {"README.md", "guide/A file.md", ".claude/commands/client-plt02.md"}
    errors = link_errors(tmp_path, names)
    assert len(errors) == 2
    assert "missing relative target" in errors[0]
    assert "missing Markdown anchor" in errors[1]


def test_solution_guard_accepts_starter_paths_and_rejects_learner_paths():
    assert solution_paths({
        "platform/tools/repo_checks.py", ".github/workflows/repo-tools.yml", ".gitignore",
        "ml/.gitkeep", "legacy/report/report.py", "observability/prometheus.yml",
        ".github/workflows/ci.yml", "ml/lgbm.py", "scripts/doctor.sh", "notes/new.md",
    }) == [".github/workflows/ci.yml", "ml/lgbm.py", "notes/new.md", "scripts/doctor.sh"]
