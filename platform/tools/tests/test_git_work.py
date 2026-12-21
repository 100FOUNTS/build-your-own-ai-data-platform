import os
from pathlib import Path

import git_work
import learning
import pytest
from git_work import git


def write(name, contents="example\n"):
    path = Path(name)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(contents)
    return path


def commit_all(message="chore: fixture"):
    git("add", "-A")
    git("commit", "-m", message)
    return git_work.ref("HEAD")


@pytest.fixture
def repo(tmp_path, monkeypatch):
    path = tmp_path / "repo"
    path.mkdir()
    monkeypatch.chdir(path)
    monkeypatch.setattr(learning, "LEARNING_FILE", path / "learning.json")
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", os.devnull)
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    git("init", "-b", "main")
    git("config", "user.email", "learner@example.invalid")
    git("config", "user.name", "Learner")
    write(".gitignore", "/learning.json\n/modes.json\n/ignored/\n")
    write("services/api/.gitkeep", "")
    write("platform.env", "PORT=1234\n")
    write("data/history/readings.parquet", "starter observations\n")
    write("data/history/previous.parquet", "earlier observations\n")
    write("pipelines/stream/models.py", "starter model\n")
    write("update-me.txt", "starter copy\n")
    commit_all()
    return path


def test_snapshot_filters_and_leaves_checkout_alone(repo):
    main = git_work.ref(git_work.MAIN)
    git_work.work_branch("my-work")
    assert git("config", "--local", "learn.branch").strip() == b"my-work"
    write("services/api/app/main.py")
    write("notes/private.md")
    write(".env.local")
    write("ignored/tracked.txt")
    write("platform.env", "PORT=5678\n")
    write("data/history/readings.parquet", "learner observations\n")
    Path("data/history/previous.parquet").unlink()
    write(".gitignore", Path(".gitignore").read_text() + "/data/\n")
    write("data/extra.parquet", "learner data\n")
    git("add", "-f", "data/extra.parquet")
    git("add", "-f", "ignored/tracked.txt")
    head = commit_all()
    learning.record_check("7", "pass")
    index = (repo / ".git/index").read_bytes()
    git_work.save("07")
    tag = git_work.ref("refs/tags/solution-m07")
    assert git("rev-list", "--parents", "-n", "1", tag).decode().split() == [tag, main]
    assert set(git_work.tree(tag)) == {
        ".gitignore",
        "services/api/.gitkeep",
        "services/api/app/main.py",
        "platform.env",
        "data/history/readings.parquet",
        "data/history/previous.parquet",
        "pipelines/stream/models.py",
        "update-me.txt",
    }
    for name in ("platform.env", "data/history/readings.parquet", "data/history/previous.parquet"):
        assert git("show", f"{tag}:{name}") == git("show", f"{main}:{name}")
    assert Path("platform.env").read_text() == "PORT=5678\n"
    assert git_work.ref("HEAD") == head
    assert git("symbolic-ref", "--short", "HEAD").strip() == b"my-work"
    assert (repo / ".git/index").read_bytes() == index
    assert (repo / ".env.local").exists()
    assert git("status", "--porcelain") == b""
    with pytest.raises(ValueError, match="FORCE=1"):
        git_work.save("7")
    write("services/api/app/main.py", "updated\n")
    commit_all()
    git_work.save("7", force="1")
    assert git_work.ref("refs/tags/solution-m07") != tag
    git_work.work_branch("my-work")
    assert git_work.ref("HEAD") != main


def test_save_preconditions_and_secret_detection(repo):
    with pytest.raises(ValueError, match="make check-7"):
        git_work.save("7")
    learning.record_check("7", "pass")
    write("draft")
    with pytest.raises(ValueError, match="git status"):
        git_work.save("7")
    Path("draft").unlink()
    write("services/api/odd.txt", "-----BEGIN " + "OPENSSH PRIVATE KEY-----\nexample")
    commit_all()
    with pytest.raises(ValueError, match="Possible private key"):
        git_work.save("7")
    assert not git_work.ref("refs/tags/solution-m07")
    assert not git_work.ref(git_work.SOLUTION)


def test_solution_layers_learner_and_unpassed_challenges(repo):
    git_work.work_branch("reference")
    write("pipelines/stream/consumer.py", "vendor-aware\n")
    write("pipelines/stream/models.py", "vendor model\n")
    write("update-me.txt", "old solution revision\n")
    write("pipelines/stream/contract.py", "schema registry\n")
    write("ml/lgbm.py", "challenge model\n")
    write("SOLUTIONS.md", "reference guide\n")
    write("notes/R8_agent_review.md", "reference review\n")
    write("preexisting.txt", "solution revision\n")
    write("remove-me.txt", "old solution copy\n")
    remote = commit_all()
    git("update-ref", git_work.REMOTE_SOLUTION, remote)
    git("switch", "main")
    write("preexisting.txt", "main revision\n")
    write("remove-me.txt", "old copy\n")
    write("new-in-main.txt", "upstream addition\n")
    commit_all()
    git_work.work_branch("learner")
    Path("remove-me.txt").unlink()
    Path("pipelines/stream/models.py").unlink()
    write("update-me.txt", "learner revision\n")
    write("pipelines/stream/consumer.py", "learner v1\n")
    write("pipelines/stream/metrics.py")
    commit_all()
    learning.record_check("2", "pass")
    git_work.save("2")
    solution = git_work.ref(git_work.SOLUTION)
    assert git_work.ref(f"{git_work.SOLUTION}^") == remote
    assert git("show", "solution-m02:pipelines/stream/consumer.py") == b"learner v1\n"
    assert git("show", "solution:pipelines/stream/consumer.py") == b"vendor-aware\n"
    assert git("show", "solution:ml/lgbm.py") == b"challenge model\n"
    assert git("show", "solution:pipelines/stream/metrics.py") == b"example\n"
    assert git("show", "solution:SOLUTIONS.md") == b"reference guide\n"
    assert git("show", "solution:notes/R8_agent_review.md") == b"reference review\n"
    assert git("show", "solution:preexisting.txt") == b"solution revision\n"
    assert git("show", "solution:update-me.txt") == b"learner revision\n"
    assert git("show", "solution:pipelines/stream/models.py") == b"vendor model\n"
    assert "pipelines/stream/models.py" not in git_work.tree("solution-m02")
    assert git("show", "solution:new-in-main.txt") == b"upstream addition\n"
    assert "remove-me.txt" not in git_work.tree(solution)
    write("pipelines/stream/consumer.py", "learner v2\n")
    write("pipelines/stream/contract.py", "learner registry\n")
    commit_all()
    learning.record_check("R1", "pass")
    git_work.save("r01")
    assert git_work.ref(f"{git_work.SOLUTION}^") == solution
    assert git("show", "solution:pipelines/stream/consumer.py") == b"learner v2\n"
    assert "pipelines/stream/models.py" not in git_work.tree("solution")
    assert git_work.ref("refs/tags/solution-r01")


def test_skip_solution_checked_out_in_linked_worktree(repo, tmp_path, capsys):
    git("update-ref", git_work.SOLUTION, git_work.ref("HEAD"))
    solution = git_work.ref(git_work.SOLUTION)
    git("worktree", "add", str(tmp_path / "reference"), "solution")
    learning.record_check("7", "pass")
    git_work.save("7")
    assert git_work.ref("refs/tags/solution-m07")
    assert git_work.ref(git_work.SOLUTION) == solution
    assert "checked out in a worktree" in capsys.readouterr().out


def test_borrow_preflights_and_records_without_passing(repo):
    git_work.work_branch("author")
    write("services/api/app/main.py")
    write("services/gateway/start.sh").chmod(0o755)
    write("services/api/app/.gitkeep", "")
    write("docs/other.md")
    commit_all()
    learning.record_check("7", "pass")
    git_work.save("7")
    learning.LEARNING_FILE.unlink()
    git("switch", "main")
    conflicting = write("services/api/app/main.py", "learner\n")
    with pytest.raises(ValueError, match="services/api/app/main.py"):
        git_work.borrow("7")
    assert not Path("services/gateway/start.sh").exists()
    assert learning.load() == {}
    conflicting.write_text("example\n")
    git_work.borrow("7")
    assert Path("services/gateway/start.sh").stat().st_mode & 0o111
    assert not Path("docs/other.md").exists()
    assert not Path("services/api/app/.gitkeep").exists()
    state = learning.load()["modules"]["7"]
    assert not learning.passed(state)
    assert state["borrowed"]["tag"] == "solution-m07"
    assert "📦" in learning.show(7)
    learning.start(7)
    assert "module 7" not in learning.next()
    assert "📦 Borrowed: 7" in learning.next()
    learning.record_check(7, "pass")
    learning.done(7, "questions")
    assert not learning.mastered(learning.load()["modules"]["7"], "guided")


def test_borrow_missing_tag_and_symlink_parent(repo, tmp_path):
    with pytest.raises(ValueError, match="/mode 7 walkthrough"):
        git_work.borrow("7")
    git_work.work_branch("author")
    write("services/api/app/main.py")
    commit_all()
    learning.record_check("7", "pass")
    git_work.save("7")
    git("switch", "main")
    target = tmp_path / "elsewhere"
    target.mkdir()
    Path("services/api/app").symlink_to(target)
    with pytest.raises(ValueError, match="services/api/app/main.py"):
        git_work.borrow("7")
    assert not list(target.iterdir())


def test_module_13_save_and_borrow_leave_repo_workflow_alone(repo):
    from catalog import MODULES, REPO_TOOLS_WORKFLOW

    own_workflow = ".github/workflows/ci.yml"
    assert MODULES[13].owns(own_workflow)
    assert not MODULES[13].owns(REPO_TOOLS_WORKFLOW)
    write(REPO_TOOLS_WORKFLOW, "maintainer workflow\n")
    commit_all()
    git_work.work_branch("ci-work")
    write(own_workflow, "learner workflow\n")
    write(REPO_TOOLS_WORKFLOW, "local edits to maintainer workflow\n")
    commit_all()
    learning.record_check(13, "pass")
    git_work.save("13")
    tag = git_work.ref("refs/tags/solution-m13")
    assert git("show", f"{tag}:{REPO_TOOLS_WORKFLOW}") == b"maintainer workflow\n"
    assert git("show", f"{tag}:{own_workflow}") == b"learner workflow\n"

    git("switch", "main")
    write(REPO_TOOLS_WORKFLOW, "new upstream workflow\n")
    git_work.borrow("13")
    assert Path(own_workflow).read_text() == "learner workflow\n"
    assert Path(REPO_TOOLS_WORKFLOW).read_text() == "new upstream workflow\n"
