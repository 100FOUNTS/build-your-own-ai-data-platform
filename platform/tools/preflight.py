"""Check local prerequisites and cache module availability for make progress."""

from __future__ import annotations

import argparse
import json
import os
import re
import shlex
import shutil
import socket
import subprocess
import sys
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path
from urllib.error import URLError
from urllib.request import ProxyHandler, build_opener

from catalog import MODULES, exercise_key

ROOT = Path(__file__).resolve().parents[2]
GIB = 1024**3
ALL = frozenset(MODULES)

# Minimums for the complete module checks. Shared Docker profiles reuse the
# same ports, so each port lists the owner and the modules that need it.
PORT_GROUPS = (
    ({"postgres", "valkey"}, {"postgres": (5433,), "valkey": (6380,)}),
    ({"redpanda"}, {"redpanda": (19092, 29092, 9644, 18081), "redpanda-console": (8088,)}),
    ({"s3", "iceberg", "mlflow"}, {"seaweedfs": (8333,), "iceberg-rest": (8181,), "mlflow": (5001,)}),
    ({"keycloak", "openbao"}, {"keycloak": (8089,), "openbao": (8200,)}),
    (
        {"otlp", "prometheus"},
        {"otel-collector": (4317, 4318, 8889), "prometheus": (9090,), "grafana": (3030,),
         "loki": (3100,), "tempo": (3200,)},
    ),
    ({"floci"}, {"floci": (4566,)}),
    ({"forgejo"}, {"forgejo": (3002,)}),
)
HOST_PORTS = {
    8000: ("API", {7, 9, 10, 14}), 8010: ("gateway", {7, 9, 14}), 3300: ("web", {9}),
    3400: ("Dagster", {5}), 8090: ("llama-server", {17}), 8702: ("mock CMMS", {15}),
}
DOCKER_MEMORY = {3: 8, 5: 8, 10: 8, 12: 8, 13: 8, 14: 8}
DOCKER_BUILDS = {3, 4, 5, 12, 13, 15, 16}
DOCKER_MODULES = frozenset(
    number for number, exercise in MODULES.items() if set(exercise.services) - {"ollama", "edge"}
)
OLLAMA_MODELS = {
    6: ("OLLAMA_EMBED_MODEL", "OLLAMA_CHAT_MODEL"),
    10: ("OLLAMA_EMBED_MODEL",),
    16: ("qwen3:0.6b",),
}
MODEL_DEFAULTS = {"OLLAMA_EMBED_MODEL": "mxbai-embed-large", "OLLAMA_CHAT_MODEL": "qwen3:4b-instruct"}
HOMEBREW_INSTALL = 'bash -c "$(curl -fsSL https://raw.githubusercontent.com/Homebrew/install/HEAD/install.sh)"'


@dataclass(frozen=True)
class Tool:
    args: tuple[str, ...]
    modules: frozenset[int] | set[int]
    minimum: tuple[int, ...] = ()
    brew: str = ""
    apt: str = ""


TOOLS = {
    "git": Tool(("--version",), ALL, (2, 28), apt="git"),
    "make": Tool(("--version",), ALL, (3, 81), apt="make"),
    "uv": Tool(("--version",), ALL),
    "docker": Tool(("--version",), DOCKER_MODULES, (24,), brew="colima docker"),
    "node": Tool(("--version",), {7, 9, 14}, (20,), brew="node"),
    "npm": Tool(("--version",), {7, 9, 14}, (9,), brew="node"),
    "tofu": Tool(("-version",), {11}, brew="opentofu"),
    "kubectl": Tool(("version", "--client"), {12, 13}),
    "kind": Tool(("version",), {12, 13}),
    "helm": Tool(("version", "--short"), {13}, (3, 0)),
    "act": Tool(("--version",), {13}),
    "trivy": Tool(("--version",), {13}),
    "syft": Tool(("version",), {13}),
    "cosign": Tool(("version",), {13}, (3, 0)),
    "semgrep": Tool(("--version",), {13}),
    "gitleaks": Tool(("version",), {13}, (8,)),
}
VERSION = re.compile(r"(?<![\d.])[vV]?(\d+(?:\.\d+){1,3})(?![\d.])")


@dataclass(frozen=True)
class Finding:
    reason: str
    fix: str
    modules: frozenset[int] | set[int]
    required: bool = False


def command(*args: str) -> str | None:
    try:
        result = subprocess.run(args, capture_output=True, text=True, timeout=4, check=False)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return (result.stdout or result.stderr).strip() if result.returncode == 0 else None


def os_kind(system: str, release: str) -> str:
    if system == "win32" or ("microsoft" in release.lower() and not re.search(r"wsl2|microsoft-standard", release, re.I)):
        return "windows"
    if re.search(r"wsl2|microsoft-standard", release, re.I):
        return "wsl2"
    return "mac" if system == "darwin" else "linux"


def install(name: str, host: str) -> str:
    if name == "uv":
        return "curl -LsSf https://astral.sh/uv/install.sh | sh"
    if name == "docker" and host in ("linux", "wsl2"):
        return "curl -fsSL https://get.docker.com | sudo sh"
    if name == "ollama" and host != "mac":
        return "curl -fsSL https://ollama.com/install.sh | sh"
    tool = TOOLS.get(name)
    if host == "wsl2" and tool and tool.apt:
        return f"sudo apt-get update && sudo apt-get install -y {tool.apt}"
    if host == "linux" and tool and tool.apt:
        if shutil.which("apt-get"):
            return f"sudo apt-get update && sudo apt-get install -y {tool.apt}"
        for manager in ("dnf", "zypper", "pacman"):
            if shutil.which(manager):
                flags = {"dnf": "install -y", "zypper": "--non-interactive install", "pacman": "-S --needed"}
                return f"sudo {manager} {flags[manager]} {tool.apt}"
    formula = (tool.brew if tool else "") or name
    if host == "mac" and name == "ollama":
        formula = "ollama"
    prefix = "" if shutil.which("brew") else f"{HOMEBREW_INSTALL} && "
    if host in ("linux", "wsl2") and not shutil.which("brew"):
        return f'{prefix}/home/linuxbrew/.linuxbrew/bin/brew install {formula}'
    if host == "mac" and not shutil.which("brew"):
        brew = "/opt/homebrew/bin/brew" if os.uname().machine == "arm64" else "/usr/local/bin/brew"
        return f"{prefix}{brew} install {formula}"
    return f"brew install {formula}"


def docker_plugin_fix(plugin: str, host: str) -> str:
    if host == "mac":
        return (
            f"brew install docker-{plugin} && mkdir -p ~/.docker/cli-plugins && "
            f'ln -s "$(brew --prefix)/lib/docker/cli-plugins/docker-{plugin}" '
            f"~/.docker/cli-plugins/docker-{plugin}"
        )
    if shutil.which("dnf"):
        package = f"docker-{plugin}-plugin"
        return f"sudo dnf install {package}"
    if shutil.which("apt-get"):
        return f"sudo apt-get install docker-{plugin}-plugin"
    return install("docker", host)


def docker_start(host: str) -> str:
    if host == "mac":
        if Path("/Applications/Docker.app").is_dir():
            return "open -a Docker"
        return "colima start --memory 8"
    if host == "wsl2":
        return "sudo systemctl start docker || docker desktop start"
    return "sudo systemctl start docker"


def docker_memory_fix(host: str, floor: int) -> str:
    if host == "wsl2":
        return (
            "powershell.exe -NoProfile -Command 'notepad \"$env:USERPROFILE/.wslconfig\"'"
            f"  # set [wsl2] memory={floor}GB, then run wsl.exe --shutdown"
        )
    if host == "mac":
        if command("docker", "context", "show") == "desktop-linux":
            return (
                'open "docker-desktop://dashboard/settings/resources"'
                f"  # set the Docker memory limit to {floor} GB, then Apply & restart"
            )
        return f"colima stop && colima start --memory {floor}"
    return f"free -h  # allocate {floor} GiB to the Linux host or VM, then run sudo systemctl restart docker"


def listening(port: int) -> bool:
    for address in ("127.0.0.1", "::1"):
        try:
            with socket.create_connection((address, port), timeout=0.1):
                return True
        except OSError:
            continue
    return False


def listener_fix(port: int, host: str, *, inspect_only: bool = False) -> str:
    if host == "mac" or shutil.which("lsof"):
        inspect = f"lsof -nP -iTCP:{port} -sTCP:LISTEN"
        if inspect_only:
            return inspect
        return (
            f'for pid in $({inspect.replace("-nP", "-nPt")} | sort -u); do '
            'ps -p "$pid" -o pid,command; read -r -p "Stop this listener? [y/N] " answer; '
            '[ "$answer" != y ] || kill -TERM "$pid"; done'
        )
    inspect = f"sudo ss -ltnp 'sport = :{port}'"
    return inspect if inspect_only else f"{inspect}; sudo fuser -k -i -TERM {port}/tcp"


def compose_ports() -> set[tuple[str, int]]:
    output = command("docker", "compose", "--profile", "all", "ps", "--format", "json")
    if not output:
        return set()
    try:
        rows = json.loads(output) if output.startswith("[") else [json.loads(line) for line in output.splitlines()]
        return {
            (row["Service"], port["PublishedPort"])
            for row in rows
            for port in row.get("Publishers") or []
            if port.get("Protocol") == "tcp"
        }
    except (ValueError, TypeError, KeyError):
        return set()


def ollama_json(url: str, endpoint: str) -> dict | None:
    try:
        # Requests go directly to the configured server, including under corporate proxy settings.
        with build_opener(ProxyHandler({})).open(f"{url}/api/{endpoint}", timeout=2) as response:
            payload = json.load(response)
        return payload if isinstance(payload, dict) else None
    except (OSError, URLError, ValueError):
        return None


def model_tag(name: str) -> str:
    return name if ":" in name.rsplit("/", 1)[-1] else f"{name}:latest"


def check_ollama(selected: set[int], host: str):
    modules = selected & OLLAMA_MODELS.keys()
    if not modules:
        return
    names = defaultdict(set)
    for number in sorted(modules):
        for model in OLLAMA_MODELS[number]:
            names[os.environ.get(model, MODEL_DEFAULTS.get(model, model))].add(number)
    url = os.environ.get("OLLAMA_URL", "http://localhost:11434").rstrip("/")
    tags = ollama_json(url, "tags")
    if tags is None:
        available = command("ollama", "--version") is not None or shutil.which("ollama")
        fix = "ollama serve" if available else f"{install('ollama', host)} && ollama serve"
        yield Finding("Ollama server unavailable at the configured OLLAMA_URL", fix, modules)
        return
    version = (ollama_json(url, "version") or {}).get("version", "unknown")
    print(f"  Ollama server {version}")
    installed = {model_tag(item["name"]) for item in tags.get("models", [])
                 if isinstance(item, dict) and isinstance(item.get("name"), str)}
    for name, needed in names.items():
        if model_tag(name) not in installed:
            fix = f"OLLAMA_HOST={shlex.quote(url)} ollama pull {shlex.quote(name)}"
            if not shutil.which("ollama"):
                fix = f"{install('ollama', host)} && {fix}"
            yield Finding(f"Ollama model {name} is missing", fix, needed)


def findings(selected: set[int], host: str):
    for name, tool in TOOLS.items():
        modules = selected & tool.modules
        if not modules:
            continue
        output = command(name, *tool.args)
        match = VERSION.search(output or "")
        version = tuple(map(int, match[1].split("."))) if match else ()
        if not match or version < tool.minimum:
            minimum = " ≥ " + ".".join(map(str, tool.minimum)) if tool.minimum else ""
            yield Finding(f"{name}{minimum} needed" + (f" (found {match[1]})" if match else ""),
                          install(name, host), modules, name in {"git", "make", "uv"})
        else:
            print(f"  {name} {match[1]}")
    if shutil.which("uv"):
        python = command("uv", "python", "find", "--no-python-downloads", "3.12")
        if not python:
            yield Finding("Python 3.12 is missing", "uv python install 3.12", selected, True)
        else:
            print(f"  {command(python, '--version') or 'Python 3.12'}")

    disk = shutil.disk_usage(ROOT).free / GIB
    print(f"  Free disk at checkout: {disk:.1f} GiB")
    check_disk = "uv cache prune; docker image prune  # then move unused large files off this disk"
    if disk < 25 and selected & DOCKER_MODULES:
        yield Finding("Less than the recommended 25 GiB free for images and data",
                      check_disk, selected & DOCKER_MODULES if disk < 5 else set())
    if disk < 35 and selected & {16, 17}:
        yield Finding("Less than the recommended 35 GiB free for model weights and exports",
                      check_disk, selected & {16, 17} if disk < 10 else set())

    docker_modules = selected & DOCKER_MODULES
    if docker_modules and shutil.which("docker"):
        compose = command("docker", "compose", "version", "--short")
        match = VERSION.search(compose or "")
        if not match or int(match[1].split(".")[0]) < 2:
            yield Finding("Docker Compose plugin v2+ is missing", docker_plugin_fix("compose", host), docker_modules)
        else:
            print(f"  Docker Compose {match[1]}")
        if docker_modules & DOCKER_BUILDS:
            buildx = VERSION.search(command("docker", "buildx", "version") or "")
            if buildx:
                print(f"  Docker Buildx {buildx[1]}")
            else:
                yield Finding("Docker Buildx plugin is missing", docker_plugin_fix("buildx", host),
                              docker_modules & DOCKER_BUILDS)
        memory = command("docker", "info", "--format", "{{.MemTotal}}")
        if not memory or not memory.isdecimal() or int(memory) == 0:
            yield Finding("Docker daemon is unreachable", docker_start(host), docker_modules)
        else:
            total = int(memory) / GIB
            print(f"  Docker memory: {total:.1f} GiB")
            # Desktop reports MemTotal after the guest kernel reserves some of its allocation.
            for floor in (4, 8):
                low = {n for n in docker_modules if DOCKER_MEMORY.get(n, 4) == floor}
                if low and total < floor - 0.5:
                    yield Finding(f"Docker needs {floor} GiB for this group of modules",
                                  docker_memory_fix(host, floor), low)
            expected = compose_ports() if compose else set()
            for services, owners in PORT_GROUPS:
                needed = {n for n in selected if services.intersection(MODULES[n].services)}
                if not needed:
                    continue
                for service, ports in owners.items():
                    for port in ports:
                        if (service, port) not in expected and listening(port):
                            yield Finding(f"TCP {port} is busy (reserved for {service})",
                                          listener_fix(port, host), needed)
    for port, (name, modules) in HOST_PORTS.items():
        if selected & modules and listening(port):
            yield Finding(f"TCP {port} is listening (check that it is your {name})",
                          listener_fix(port, host, inspect_only=True), set())

    yield from check_ollama(selected, host)
    if 17 in selected:
        directory = Path(os.environ.get("LLAMA_CPP_DIR", ".tools/llama.cpp"))
        if not (directory / "bin/llama-server").is_file() and not shutil.which("llama-server"):
            yield Finding("llama-server is missing", "make edge-setup", {17})
    if selected & {16, 17}:
        if (host == "mac" and os.uname().machine == "arm64") or command("nvidia-smi", "-L"):
            print("  Apple Silicon or NVIDIA acceleration detected (the CPU path also works).")
        else:
            print("  GPU paths for modules 16–17 are not available here. Use the CPU path: uv sync --group llm")


def cache(selected: set[int], problems: list[Finding]) -> None:
    import learning

    with learning.update() as state:
        saved = state.setdefault("preflight", {})
        for number in sorted(selected):
            reasons = [problem.reason for problem in problems if number in problem.modules]
            if reasons:
                saved[str(number)] = reasons
            else:
                saved.pop(str(number), None)
        if not saved:
            state.pop("preflight", None)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("module", nargs="?", default="")
    target = parser.parse_args().module
    try:
        selected = {int(exercise_key(target))} if target else set(MODULES)
    except ValueError:
        parser.error("N must be a module number from the catalog.")
    host = os_kind(sys.platform, os.uname().release if hasattr(os, "uname") else "")
    if host == "windows":
        distro = os.environ.get("WSL_DISTRO_NAME")
        fix = f"wsl.exe --set-version {shlex.quote(distro)} 2" if distro else "wsl.exe --install -d Ubuntu"
        print(f"Run this repository inside WSL2. In PowerShell run: {fix}")
        return 1
    print(f"Preflight on {host}" + (f" for module {target}" if target else ""))
    problems = list(findings(selected, host))
    for problem in problems:
        modules = ", ".join(map(str, sorted(problem.modules)))
        impact = f" (modules {modules})" if modules else ""
        print(f"  {problem.reason}{impact}\n    {problem.fix}")
    try:
        cache(selected, problems)
    except (OSError, ValueError) as exc:
        print(f"Could not write learning.json: {exc}. Check with: ls -ld . learning.json", file=sys.stderr)
        return 1
    print("Run make preflight again after changing this machine or starting Docker.")
    return int(any(problem.required for problem in problems))


if __name__ == "__main__":
    raise SystemExit(main())
