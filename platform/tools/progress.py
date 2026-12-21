"""Shows which module you are on. Skips the slow modules by default; use --all to run them too."""

from __future__ import annotations

import os
import socket
import subprocess
import sys
import time
from pathlib import Path

import learning
from catalog import AREAS, MODULES
from modes import load as load_modes
from paths import ROLES

ROOT = Path(__file__).resolve().parents[2]
CHECK_STARTS_SERVICES = {"ot-plc", "ot-broker", "ot-db"}
PORTS = {
    "postgres": 5433,
    "valkey": 6380,
    "redpanda": 19092,
    "s3": 8333,
    "iceberg": 8181,
    "mlflow": 5001,
    "keycloak": 8089,
    "openbao": 8200,
    "prometheus": 9090,
    "otlp": 4317,
    "floci": 4566,
    "forgejo": 3002,
    "ollama": 11434,
    "edge": 8090,
}


def up(port: int) -> bool:
    try:
        with socket.create_connection(("localhost", port), timeout=1):
            return True
    except OSError:
        return False


def module_status(module: dict, mode: str) -> str:
    if module.get("borrowed"):
        return "📦"
    if learning.mastered(module, mode):
        return "🎓"
    return "✅" if learning.passed(module) else "⬜"


def token_label(module: dict) -> str:
    counts = learning.token_counts(module)
    total = counts["input"] + counts["output"]
    if not total:
        return ""
    count = f"{total / 1000:.1f}".removesuffix(".0") + "k" if total >= 1000 else str(total)
    return f" {count} tok"


def main() -> None:
    run_slow = "--all" in sys.argv
    env = {**os.environ, "PYTHONPATH": str(ROOT)}
    print("\nYour progress (missing services are listed; slow modules are skipped unless you pass --all)\n")
    state = learning.load()
    modules = state.get("modules", {})
    preferences = load_modes()
    modes = {str(n): preferences["modules"].get(str(n), preferences["default"]) for n in MODULES}
    available = {}
    unavailable = state.get("preflight", {})
    for n, exercise in MODULES.items():
        key = str(n)
        file = exercise.check
        if not (ROOT / "checks" / file).exists():
            continue
        mode = modes[key]
        module = modules.get(key, {})
        incident_result = (module.get("incident") or {}).get("result")
        incident = f" 🔧 {incident_result}" if incident_result else ""
        row = f"Module {n:>2}  {exercise.name:<22} [{mode}]{token_label(module)}{incident}"
        essential = (module.get("essential_check") or {}).get("result")
        if essential:
            row += f" · Essential: {essential}"
        if key in unavailable:
            label = module_status(module, mode)
            print(f"  {label}  {row} · not available here: {'; '.join(unavailable[key])}")
            continue
        if module.get("borrowed"):
            print(f"  📦  {row} borrowed")
            continue
        saved = f" {module_status(module, mode)}" if learning.passed(module) else ""
        missing = []
        for service in exercise.services:
            if service in CHECK_STARTS_SERVICES:
                continue
            if service not in available:
                available[service] = up(PORTS[service])
            if not available[service]:
                missing.append(service)
        if missing:
            print(f"  ⏸   {row}{saved} needs: {', '.join(missing)}")
        elif exercise.slow and not run_slow:
            print(f"  ⏱   {row}{saved} slow: run it with `make check-{n}`")
        else:
            t0 = time.time()
            result = subprocess.run(
                [sys.executable, str(ROOT / "platform/tools/check_run.py"), key, "--quiet"],
                cwd=ROOT,
                env=env,
                capture_output=True,
                text=True,
                check=False,
            )
            status = "pass" if result.returncode == 0 else "fail"
            module = {**module, "check": {"result": status}}
            modules[key] = module
            print(f"  {module_status(module, mode)}  {row} ({time.time() - t0:4.0f} s)")
        hint = learning.dependency_hint(key, modules)
        if hint:
            print(f"      {hint}")

    print(f"\n{learning.next()}\n")
    print("By area (modules)")
    for area in AREAS:
        keys = [str(n) for n, exercise in MODULES.items() if exercise.area == area]
        borrowed = sum(bool(modules.get(key, {}).get("borrowed")) for key in keys)
        passing = sum(module_status(modules.get(key, {}), modes[key]) in ("✅", "🎓") for key in keys)
        print(f"  {area}: {passing} of {len(keys)} checked green" + (f", {borrowed} 📦" if borrowed else ""))
    role = ROLES.get(state.get("role"))
    if role:
        keys = [key for key in role.order if key in modes]
        complete = sum(learning.mastered(modules.get(key, {}), modes[key]) for key in keys)
        print(f"  {complete} of {len(keys)} modules for {role.name} (mastered)")


if __name__ == "__main__":
    main()
