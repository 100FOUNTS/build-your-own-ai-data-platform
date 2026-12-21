from types import SimpleNamespace

import learning
import preflight
import progress


def test_scoped_preflight_probes_only_relevant_ports_and_tools(monkeypatch):
    def command(*args):
        calls.append(args)
        if args[0] == "uv":
            return "/usr/bin/python3.12" if args[1] == "python" else "uv 0.13.5"
        if args[:2] == ("docker", "info"):
            return str(6 * preflight.GIB)
        if args[:2] == ("docker", "context"):
            return "desktop-linux"
        return {
            "git": "git version 2.52.0", "make": "GNU Make 3.81", "node": "v18.0.0",
            "npm": "9.0.0", "/usr/bin/python3.12": "Python 3.12.15", "docker": "Docker version 28.0.0",
        }.get(args[0], "v2.39.4")

    calls = []
    ports = []
    monkeypatch.setattr(preflight, "command", command)
    monkeypatch.setattr(preflight.shutil, "which", lambda _: "/bin/exists")
    monkeypatch.setattr(preflight.shutil, "disk_usage", lambda _: SimpleNamespace(free=45 * preflight.GIB))
    monkeypatch.setattr(preflight, "listening", lambda port: ports.append(port) or port == 5433)
    monkeypatch.setattr(preflight, "compose_ports", lambda: {("postgres", 5433)})
    results = list(preflight.findings({7}, "mac"))
    assert any("node" in item.reason and item.fix == "brew install node" for item in results)
    assert not any("5433" in item.reason or "Docker needs" in item.reason for item in results)
    assert 9090 not in ports and 8333 not in ports
    assert not any(call[0] in ("tofu", "kubectl", "ollama") for call in calls)

    monkeypatch.setattr(preflight, "compose_ports", lambda: set())
    results = list(preflight.findings({3}, "mac"))
    assert any("5433 is busy" in item.reason and "lsof" in item.fix for item in results)
    assert any("8 GiB" in item.reason and "open" in item.fix for item in results)


def test_models_and_wsl2(monkeypatch):
    monkeypatch.setattr(preflight, "ollama_json", lambda _, endpoint: {
        "tags": {"models": [{"name": "mxbai-embed-large:latest"}]}, "version": {"version": "0.20.0"}
    }[endpoint])
    monkeypatch.setattr(preflight.shutil, "which", lambda _: "/bin/exists")
    results = list(preflight.check_ollama({6, 10, 16}, "wsl2"))
    assert {item.reason for item in results} == {
        "Ollama model qwen3:4b-instruct is missing", "Ollama model qwen3:0.6b is missing",
    }
    assert all("ollama pull" in item.fix for item in results)
    assert preflight.os_kind("linux", "5.10.102.1-microsoft-standard-WSL2") == "wsl2"
    assert preflight.os_kind("linux", "4.4.0-22000-Microsoft") == "windows"
    assert preflight.os_kind("win32", "") == "windows"


def test_cache_replaces_scoped_entries_and_progress_skips_their_probes(learning_dir, monkeypatch, capsys):
    problem = preflight.Finding("Docker daemon is unreachable", "start Docker", {7})
    preflight.cache({7}, [problem])
    preflight.cache({6}, [])
    assert learning.load()["preflight"] == {"7": [problem.reason]}
    learning.record_check(6, "pass", depth="essential")
    monkeypatch.setattr(progress, "MODULES", {key: progress.MODULES[key] for key in (6, 7)})
    monkeypatch.setattr(progress, "up", lambda port: False if port in (5433, 11434) else pytest_fail(port))
    progress.main()
    rows = capsys.readouterr().out
    assert "not available here: Docker daemon is unreachable" in rows
    assert "Essential: pass" in rows
    preflight.cache({7}, [])
    assert "preflight" not in learning.load()


def pytest_fail(port):
    raise AssertionError(f"Unexpected probe of cached module's port {port}")
