"""Spoilers: this module builds and verifies the incident, including its cause."""

import json
import shutil
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory

import yaml

SYMPTOM = (
    "Dispatch: the work-order desk saw 40 minutes of failed saves. The on-call "
    "pager stayed quiet until the shift lead called."
)
WHERE = "Sandbox: .incidents/m10. Read shift.log and replay the handoff with promtool test rules replay.yml."
SERVICES = ()
COMPOSE = Path(__file__).resolve().parents[2] / "compose.yaml"
RULES = """groups:
- name: work-order-desk
  rules:
  - alert: DispatchErrors
    expr: |
      (
        sum(rate(desk_saves_total{job="dispatch",code=~"5.."}[5m]))
        / clamp_min(sum(rate(desk_saves_total{job="dispatch"}[5m])), 1)
      ) > 0.20
      and
      (
        sum(rate(desk_saves_total{job="dispatch",code=~"5.."}[1h]))
        / clamp_min(sum(rate(desk_saves_total{job="dispatch"}[1h])), 1)
      ) > 0.20
    labels:
      severity: page
    annotations:
      summary: Work order saves are failing at the dispatch desk.
"""
SHIFT_LOG = """06:00  Shift change. Dispatch desk opens for early work.
06:05  First report of an error saving an assignment.
06:20  Export: dispatch, last 15m: 60 attempts, 30 HTTP 503.
06:45  Export: dispatch, last 40m: 160 attempts, 80 HTTP 503.
06:45  On-call checks alert history: no DispatchErrors page.
06:46  Dispatch calls on-call.

Pager policy in the service handoff:
Page as DispatchErrors (severity=page) when over 20% of dispatch saves return
HTTP 5xx in BOTH the last 5m and the last 15m. The ratio applies at any traffic
volume. An idle desk does not page. A failed-only scrape is still traffic.
"""


def image() -> str:
    return yaml.safe_load(COMPOSE.read_text(encoding="utf-8"))["services"]["prometheus"]["image"]


def available() -> bool:
    if shutil.which("promtool"):
        return True
    if not shutil.which("docker"):
        return False
    try:
        return (
            subprocess.run(
                ["docker", "image", "inspect", image()],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=5,
                check=False,
            ).returncode
            == 0
        )
    except subprocess.TimeoutExpired:
        return False


def promtool(folder: Path, test_file: str) -> subprocess.CompletedProcess:
    if local := shutil.which("promtool"):
        command = [local]
    else:
        command = [
            "docker", "run", "--rm", "--pull=never",
            "--network=none", "--entrypoint", "/bin/promtool",
            "--mount", f"type=bind,source={folder.resolve()},target=/incident,readonly",
            "-w", "/incident", image(),
        ]
    return subprocess.run(
        [*command, "test", "rules", test_file],
        cwd=folder,
        capture_output=True,
        text=True,
        timeout=45,
        check=False,
    )


def series(code: str, values: list[int] | None, job: str = "dispatch") -> list[dict]:
    if values is None:
        return []
    count = 0
    samples = [str(count)]
    for value in values:
        count += value
        samples.append(str(count))
    return [{"series": f'desk_saves_total{{job="{job}",code="{code}"}}', "values": " ".join(samples)}]


def case(name, successes, failures, *expectations, background=None):
    samples = series("200", successes) + series("503", failures)
    if background is not None:
        samples += series("500", background, job="training")
    expectations = [
        {
            "expr": 'ALERTS{alertname="DispatchErrors",alertstate="firing",severity="page"}'
            if fires else 'ALERTS{alertstate="firing"}',
            "eval_time": f"{minute}m",
            "exp_samples": [
                {
                    "labels": 'ALERTS{alertname="DispatchErrors",alertstate="firing",severity="page"}',
                    "value": 1,
                }
            ] if fires else [],
        }
        for minute, fires in expectations
    ]
    return {"name": name, "interval": "1m", "input_series": samples, "promql_expr_test": expectations}


def write_test(path: Path, cases: list[dict]) -> None:
    path.write_text(
        json.dumps({"rule_files": ["rules.yml"], "evaluation_interval": "1m", "tests": cases}, indent=2)
        + "\n",
        encoding="utf-8",
    )


def start(folder: Path) -> dict:
    (folder / "rules.yml").write_text(RULES, encoding="utf-8")
    (folder / "shift.log").write_text(SHIFT_LOG, encoding="utf-8")
    write_test(
        folder / "replay.yml",
        [case("morning shift", [4] * 5 + [2] * 40, [0] * 5 + [2] * 40, (45, True))],
    )
    return {}


def check(folder: Path, state: dict, note: dict[str, str]) -> None:
    if not available():
        raise ValueError(f"Install promtool locally or first pull {image()} with Docker.")
    with TemporaryDirectory(prefix="incident-m10-") as temp:
        work = Path(temp)
        shutil.copyfile(folder / "rules.yml", work / "rules.yml")
        write_test(
            work / "verify.yml",
            [
                case("quiet shift, sustained errors", [3] * 50, [1] * 50, (45, True)),
                case("failed saves only", None, [1] * 50, (45, True)),
                case("busy shift, sustained errors", [450] * 50, [160] * 50, (45, True)),
                case("busy shift, within budget", [900] * 50, [100] * 50, (45, False)),
                case("ordinary shift, no error series", [4] * 50, None, (45, False), background=[800] * 50),
                case("counter present, no saves", [0] * 50, [0] * 50, (45, False)),
                case("no counters for dispatch", None, None, (45, False), background=[30] * 50),
                case("new errors after a healthy shift", [25] * 47, [0] * 45 + [25] * 2, (47, False)),
                case("traffic has recovered", [40] * 58, [40] * 50 + [0] * 8, (50, True), (58, False)),
                case("sustained after a long healthy shift", [20] * 60, [0] * 43 + [15] * 17, (60, True)),
            ],
        )
        result = promtool(work, "verify.yml")
    if result.returncode:
        raise ValueError("The alert failed a traffic replay.\n" + (result.stdout + result.stderr).strip())
