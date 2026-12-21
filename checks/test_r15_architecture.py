"""R15 verifies the dossier's machine-checkable contract. A person reviews the design."""

import json
import math
import re
import shutil

import pytest
from conftest import ROOT, ok, py, sh, tail

pytestmark = pytest.mark.challenge
DOSSIER = ROOT / "docs/architecture"
KINDS = {"no_ai", "local_ai", "hosted_ai"}
FRAMEWORKS = {"EU AI Act", "ISO/IEC 42001", "NIST AI RMF", "GDPR"}


def artifact(name):
    path = DOSSIER / name
    ok(path.is_file(), f"Missing docs/architecture/{name}. The committee needs a complete dossier to review.")
    return path


def read_object(path):
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except ValueError:
        ok(False, f"{path.name} must be valid JSON so reviewers can check it locally.")
    ok(isinstance(data, dict), f"{path.name} must contain a JSON object.")
    return data


def text_fields(row, keys, context):
    ok(
        isinstance(row, dict) and all(isinstance(row.get(key), str) and row[key].strip() for key in keys),
        f"Give {context} a value for {', '.join(keys)} so a reader can act on it.",
    )


def rows(data, key, minimum):
    value = data.get(key)
    ok(
        isinstance(value, list) and len(value) >= minimum and all(isinstance(row, dict) for row in value),
        f"Document at least {minimum} {key} entries in design.json so the stated scope can be reviewed.",
    )
    return value


def index(data, key, minimum):
    entries = rows(data, key, minimum)
    for row in entries:
        text_fields(row, ["id"], key)
    indexed = {row["id"]: row for row in entries}
    ok(len(indexed) == len(entries), f"{key} IDs must be unique so reviewers can follow a trace.")
    return indexed


def numeric(value):
    return (
        isinstance(value, (int, float))
        and not isinstance(value, bool)
        and math.isfinite(value)
        and value >= 0
    )


@pytest.fixture(scope="module")
def dossier():
    return read_object(artifact("design.json"))


def walk_connections(diagram, start):
    reached = {start}
    edges = [(rel["from"], rel["to"]) for rel in diagram["relations"]]
    while True:
        adjacent = {other for a, b in edges for here, other in ((a, b), (b, a)) if here in reached}
        if adjacent <= reached:
            return reached
        reached.update(adjacent)


@pytest.fixture(scope="module")
def diagrams():
    files = [artifact(name) for name in ("context.mmd", "containers.mmd")]
    ok(shutil.which("node"), "Install Node.js 22 or newer to parse the dossier with Mermaid.")
    result = sh(["node", str(ROOT / "platform/architecture/parse_c4.mjs"), *map(str, files)], timeout=30)
    ok(
        result.returncode == 0,
        "Mermaid could not parse the diagrams. Run make architecture-tools to install the pinned parser.\n"
        + tail(result),
    )
    parsed = [json.loads(line) for line in result.stdout.splitlines()]
    ok(
        [d["kind"] for d in parsed] == ["C4Context", "C4Container"],
        "Submit a C4Context and a C4Container so reviewers can see both system boundaries.",
    )
    context, container = parsed
    for diagram in (context, container):
        ids = {s["alias"] for s in diagram["shapes"]}
        boundary_ids = {b["alias"] for b in diagram["boundaries"]}
        ok(
            not ids & boundary_ids,
            "Use distinct aliases for shapes and boundaries so a relationship has one meaning.",
        )
        known = ids | boundary_ids
        ok(
            all(rel["from"] in known and rel["to"] in known for rel in diagram["relations"]),
            "A Mermaid relationship points at an undefined element. The reader needs both ends of each flow.",
        )
    systems = {s["alias"] for s in context["shapes"] if s["type"] == "system"}
    people = {s["alias"] for s in context["shapes"] if s["type"] in {"person", "external_person"}}
    boundaries = {b["alias"]: b for b in container["boundaries"]}
    expanded = systems & {alias for alias, b in boundaries.items() if b["type"].lower() == "system"}
    ok(
        len(expanded) == 1,
        "Expand one context system using the same alias for its system boundary. Reviewers need to join the two views.",
    )
    system = next(iter(expanded))
    ok(
        people & walk_connections(context, system),
        "Show who uses the system and how they reach it on the context diagram.",
    )
    parents = {system}
    while True:
        children = {alias for alias, b in boundaries.items() if b["parentBoundary"] in parents}
        if children <= parents:
            break
        parents.update(children)
    inside = {
        s["alias"]
        for s in container["shapes"]
        if s["parentBoundary"] in parents and s["type"] in {"container", "container_db", "container_queue"}
    }
    ok(
        len(inside) >= 2,
        "Show at least two deployable parts inside the system boundary in the container diagram.",
    )
    ok(
        inside
        <= {
            node
            for rel in container["relations"]
            if rel["from"] != rel["to"]
            for node in (rel["from"], rel["to"])
        },
        "Each internal container needs a relationship so the reader can see its role in the system.",
    )
    return inside


def test_r15_requirements_trace_to_diagram_and_acceptance_tests(dossier, diagrams):
    reqs = index(dossier, "requirements", 6)
    tests = index(dossier, "acceptance_tests", 6)
    for row in tests.values():
        text_fields(row, ["procedure", "pass_condition"], "each acceptance test")
    for name, req in reqs.items():
        text_fields(
            req, ["dimension", "metric", "unit", "operator", "owner", "source"], f"requirement {name}"
        )
        ok(
            numeric(req.get("target")) and req["operator"] in {"<", "<=", "=", ">=", ">"},
            f"Requirement {name} needs a numeric target and comparison so it can be tested.",
        )
        for key, allowed in (("component_ids", diagrams), ("test_ids", tests.keys())):
            links = req.get(key)
            ok(
                isinstance(links, list) and links and all(isinstance(v, str) and v in allowed for v in links),
                f"Requirement {name} needs valid {key} links. Reviewers must be able to find the implementation and proof.",
            )
    ok(
        {"latency", "capacity", "availability", "privacy", "access", "budget"}
        <= {r["dimension"] for r in reqs.values()},
        "Give the committee numeric targets for latency, capacity, availability, privacy, access and budget.",
    )


def test_r15_decision_governance_and_exit(dossier):
    options = index(dossier, "options", 3)
    for row in options.values():
        text_fields(row, ["kind", "approach", "benefit", "tradeoff"], "each option")
    ok(
        len(options) == 3 and {r["kind"] for r in options.values()} == KINDS,
        "Compare a no-AI, a local-AI and a hosted-AI option so the committee has real alternatives.",
    )
    decision = dossier.get("decision")
    text_fields(decision, ["option_id", "reason", "tradeoff", "revisit_when"], "the decision")
    ok(decision["option_id"] in options, "The decision must pick a costed option.")
    for row in rows(dossier, "open_questions", 3):
        text_fields(row, ["question", "assumption", "owner", "impact"], "each unresolved question")
    for row in rows(dossier, "data_classes", 3):
        text_fields(row, ["dataset", "class", "location", "retention", "access"], "each data class")
    for row in rows(dossier, "risks", 3):
        text_fields(row, ["risk", "likelihood", "impact", "mitigation", "owner", "trigger"], "each risk")
    for row in rows(dossier, "rollout", 2):
        text_fields(row, ["stage", "owner", "gate", "stop_condition"], "each rollout stage")
    text_fields(
        dossier.get("exit"),
        ["trigger", "owner", "fallback", "export", "deletion", "verification"],
        "the exit plan",
    )
    governance = rows(dossier, "governance", 4)
    for row in governance:
        text_fields(row, ["framework", "scope", "owner", "evidence", "date"], "each governance item")
        ok(
            "to-verify" in row["date"].lower(),
            "Mark governance dates to-verify. The named owner must confirm the applicable schedule.",
        )
    ok(
        FRAMEWORKS <= {row["framework"] for row in governance},
        "The governance checklist must cover the EU AI Act, ISO/IEC 42001, NIST AI RMF and GDPR.",
    )

    script = artifact("presentation.md").read_text(encoding="utf-8")
    sections = list(re.finditer(r"^## (\d{2}):(\d{2})[–-](\d{2}):(\d{2}) \S.*$", script, re.M))
    ok(len(sections) >= 4, "Use at least four timed presentation sections to fit the 10-minute meeting.")
    cursor = 0
    for i, match in enumerate(sections):
        minutes, seconds, end_minutes, end_seconds = map(int, match.groups())
        start, end = minutes * 60 + seconds, end_minutes * 60 + end_seconds
        stop = sections[i + 1].start() if i + 1 < len(sections) else len(script)
        ok(
            seconds < 60
            and end_seconds < 60
            and start == cursor
            and start < end <= 600
            and len(script[match.end() : stop].split()) >= 20,
            "Give each presentation segment a contiguous time range and spoken text. Rehearse the full ten minutes.",
        )
        cursor = end
    ok(cursor == 600, "The presentation must finish at 10:00.")
    print(
        "\n  A human reviewer must judge feasibility, trade-offs, assumptions, regulatory applicability and presentation quality."
    )


def run_costs(path):
    artifact("costs.py")
    result = py(["-m", "docs.architecture.costs", "--inputs", str(path)], timeout=30)
    ok(
        result.returncode == 0,
        "The local cost CLI did not read the supplied inputs. A reviewer needs to rerun the estimate.\n"
        + tail(result),
    )
    try:
        return json.loads(result.stdout)
    except ValueError:
        ok(False, "The cost CLI must print one JSON object to stdout so scenarios can be compared.")


def compare_costs(data, result):
    ok(
        isinstance(result, dict) and result.keys() == data["scenarios"].keys(),
        "Return an estimate for every supplied scenario. The committee needs the range alongside the base case.",
    )
    for scenario, loads in data["scenarios"].items():
        ok(
            isinstance(result[scenario], dict) and result[scenario].keys() == data["options"].keys(),
            f"Return an estimate for every option in {scenario}; the decision uses a common workload.",
        )
        for option, price in data["options"].items():
            month = price["fixed_monthly_usd"] + loads["sites"] * price["per_site_monthly_usd"]
            month += loads["lookups_per_month"] * price["per_lookup_usd"]
            actual = result[scenario][option]
            ok(
                isinstance(actual, dict)
                and numeric(actual.get("monthly_usd"))
                and numeric(actual.get("first_year_usd"))
                and abs(actual["monthly_usd"] - month) <= 0.005001
                and abs(actual["first_year_usd"] - (12 * month + price["setup_usd"])) <= 0.005001,
                f"Cost for {scenario}/{option} does not match current assumptions. Reviewers need to see how usage, sites and setup affect the total.",
            )


def test_r15_costs_recompute_on_changed_inputs(dossier, tmp_path):
    default = artifact("cost_inputs.json")
    data = read_object(default)
    options = index(dossier, "options", 3)
    ok(
        isinstance(data.get("options"), dict) and set(data["options"]) == set(options),
        "cost_inputs.json must price every option from design.json.",
    )
    scenarios = data.get("scenarios")
    ok(
        isinstance(scenarios, dict) and {"low", "base", "high"} <= set(scenarios),
        "Give the cost model low, base and high scenarios so finance can see sensitivity.",
    )
    for loads in scenarios.values():
        ok(
            isinstance(loads, dict)
            and all(type(loads.get(k)) is int and loads[k] >= 0 for k in ("sites", "lookups_per_month")),
            "Every scenario needs nonnegative whole counts for sites and lookups.",
        )
    ok(
        scenarios["low"]["lookups_per_month"]
        < scenarios["base"]["lookups_per_month"]
        < scenarios["high"]["lookups_per_month"],
        "The low, base and high lookup volumes must differ so finance can see the uncertainty.",
    )
    rates = ("setup_usd", "fixed_monthly_usd", "per_site_monthly_usd", "per_lookup_usd")
    for option, price in data["options"].items():
        text_fields(price, ["basis"], f"cost option {option}")
        ok(
            all(numeric(price.get(k)) for k in rates),
            f"Cost option {option} needs nonnegative explicit rates, including any zero rates.",
        )
    compare_costs(data, run_costs(default))

    data["scenarios"]["exercise"] = {"sites": 3, "lookups_per_month": 43217}
    data["scenarios"]["low"] = {"sites": 0, "lookups_per_month": 0}
    for i, price in enumerate(data["options"].values()):
        price.update(
            setup_usd=437 + i,
            fixed_monthly_usd=35 + 4 * i,
            per_site_monthly_usd=191 + i,
            per_lookup_usd=0.018125 * (i + 1),
        )
    custom = tmp_path / "new-conditions.json"
    custom.write_text(json.dumps(data), encoding="utf-8")
    compare_costs(data, run_costs(custom))
