"""Read the local learning record and report what is left on a role path."""

from __future__ import annotations

import argparse
import re
from pathlib import Path

import learning
from capstone import AREAS as CAPSTONES
from catalog import APPLICATIONS, DATA, EDGE, EXERCISES, MODELS, PLATFORM
from incident import discover_scenarios
from modes import load as load_modes
from paths import ROLES, Role

ROLE_GUIDE = Path(__file__).resolve().parents[2] / "guide/role_paths.md"
AREA_CAPSTONE = {DATA: "data", MODELS: "models", APPLICATIONS: "applications", PLATFORM: "platform", EDGE: "industrial"}


def job_gaps(guide: Path) -> dict[str, str]:
    gaps = {}
    for line in guide.read_text(encoding="utf-8").splitlines():
        columns = re.split(r"(?<!\\)\|", line.strip())
        if len(columns) == 8 and (slug := re.search(r"`([a-z-]+)`", columns[1])):
            gaps[slug[1]] = columns[6].strip()
    return gaps


def status(key: str, modules: dict, modes: dict) -> str:
    module = modules.get(key, {})
    if module.get("borrowed"):
        return "borrowed"
    if learning.mastered(module, modes["modules"].get(key, modes["default"])):
        return "mastered"
    if learning.passed(module):
        return "checked green"
    if (module.get("essential_check") or {}).get("result") == "pass":
        return "Essential passed, Complete pending"
    return "pending"


def capstones_for(slug: str, role: Role) -> tuple[str, ...]:
    # Industrial AI's path spans several areas but its handoff is the offline plant brief.
    if slug == "industrial-ai":
        return ("industrial",)
    areas = {AREA_CAPSTONE.get(EXERCISES[key].area) for key in role.order}
    return tuple(area for area in CAPSTONES if area in areas)


def report(slug: str = "") -> str:
    state = learning.load()
    modules = state.get("modules", {})
    modes = load_modes()
    incidents = discover_scenarios()
    capstones = state.get("capstones", {})

    def incident_pending(key: str) -> bool:
        return key in incidents and (modules.get(key, {}).get("incident") or {}).get("result") != "pass"

    def capstone_pending(area: str) -> bool:
        return (capstones.get(area) or {}).get("result") != "pass"

    def labels(keys) -> str:
        return ", ".join(keys) or "none"

    if not slug:
        lines = ["Role gaps (full checks and mastery are counted separately in detailed reports)"]
        for name, role in ROLES.items():
            build = role.build.split()
            checked = sum(status(key, modules, modes) in {"mastered", "checked green"} for key in build)
            borrowed = sum(status(key, modules, modes) == "borrowed" for key in build)
            support = sum(status(key, modules, modes) not in {"mastered", "checked green", "borrowed"}
                          for key in role.borrow)
            challenges = sum(not learning.passed(modules.get(key, {})) for key in role.challenges.split())
            lines.append(
                f"  {name}: {checked} checked green, {borrowed} borrowed, "
                f"{len(build) - checked - borrowed} pending; "
                f"{support} supporting modules, {challenges} challenges, "
                f"{sum(map(incident_pending, build))} incidents, "
                f"{sum(map(capstone_pending, capstones_for(name, role)))} capstones left"
            )
        return "\n".join(lines)
    if slug not in ROLES:
        raise ValueError(f"Unknown role {slug!r}. Run make gaps to list roles.")
    role = ROLES[slug]
    build = [key for key in role.order if not key.startswith("R")]
    statuses = {key: status(key, modules, modes) for key in [*build, *role.borrow]}
    lines = [f"{role.name} ({slug})"]
    for title, values in (
        ("Done", {"mastered", "checked green"}),
        ("Borrowed", {"borrowed"}),
        ("Pending", {"pending", "Essential passed, Complete pending"}),
    ):
        lines.append(f"  {title}: {labels(f'{key} ({statuses[key]})' for key in build if statuses[key] in values)}")
    lines.append(f"  Supporting modules: {labels(f'{key} ({statuses[key]})' for key in role.borrow)}")
    lines.append(f"  Optional challenges left: {labels(key for key in role.order if key.startswith('R') and not learning.passed(modules.get(key, {})))}")
    lines.append(f"  Optional incidents left: {labels(key for key in build if incident_pending(key))}")
    areas = capstones_for(slug, role)
    lines.append(f"  Capstones left: {labels(area for area in areas if capstone_pending(area))}")
    lines.append(f"  Capstones with a passing handoff: {labels(area for area in areas if not capstone_pending(area))}")
    gaps = job_gaps(ROLE_GUIDE)
    if slug not in gaps:
        raise ValueError(f"Add {slug} to the role table in guide/role_paths.md.")
    lines.append(f"  What the exercise leaves out: {gaps[slug]}")
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("role", nargs="?", default="")
    try:
        print(report(parser.parse_args().role))
    except (OSError, ValueError) as exc:
        parser.exit(2, f"error: {exc}\n")


if __name__ == "__main__":
    main()
