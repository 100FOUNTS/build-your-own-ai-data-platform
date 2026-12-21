"""The exercises, their runnable checks and the paths a snapshot can lend."""

from dataclasses import dataclass
from pathlib import PurePosixPath

FOUNDATION = "Foundation"
DATA = "Data"
MODELS = "Models"
APPLICATIONS = "Applications and agents"
PLATFORM = "Platform and security"
EDGE = "Industrial and edge"
INTEGRATION = "Full-platform integration"
AREAS = (FOUNDATION, DATA, MODELS, APPLICATIONS, PLATFORM, EDGE, INTEGRATION)
REPO_TOOLS_WORKFLOW = ".github/workflows/repo-tools.yml"


@dataclass(frozen=True)
class Exercise:
    name: str
    check: str
    area: str
    services: tuple[str, ...] = ()
    needs: tuple[int, ...] = ()
    paths: tuple[str, ...] = ()
    slow: bool = False
    extends: tuple[int, ...] = ()
    excludes: tuple[str, ...] = ()

    def owns(self, path: str) -> bool:
        return any(path_matches(path, pattern) for pattern in self.paths) and not any(
            path_matches(path, pattern) for pattern in self.excludes
        )


def path_matches(path: str, pattern: str) -> bool:
    if pattern.endswith("/**"):
        return path.startswith(pattern[:-2])
    return PurePosixPath(f"/{path}").match(f"/{pattern}")


# Needs are direct dependencies on learner code. Services and teaching order are separate.
# Overlapping paths identify code a later exercise modifies in place.
MODULES = {
    0: Exercise(
        "Engineering foundations",
        "test_m00_base.py",
        FOUNDATION,
        paths=(".gitignore", ".githooks/**", "scripts/doctor.sh", "sql/q[1-5].sql", "tests/test_smoke.py"),
    ),
    1: Exercise(
        "Databases",
        "test_m01_databases.py",
        FOUNDATION,
        ("postgres", "valkey"),
        paths=(
            "db/migrations/**",
            "scripts/migrate.py",
            "scripts/seed.py",
            "services/common/cache.py",
            "tests/test_cache_expiry.py",
        ),
    ),
    2: Exercise(
        "Streaming",
        "test_m02_streaming.py",
        DATA,
        ("postgres", "valkey", "redpanda"),
        (1,),
        ("pipelines/stream/**",),
        excludes=("pipelines/stream/contract.py", "pipelines/stream/schemas/**"),
    ),
    3: Exercise(
        "Lakehouse",
        "test_m03_lakehouse.py",
        DATA,
        ("postgres", "redpanda", "s3", "iceberg"),
        (1,),
        ("pipelines/spark/**", "pipelines/dbt/**"),
        excludes=(
            "pipelines/dbt/snapshots/**",
            "pipelines/dbt/models/scd/**",
            "pipelines/dbt/tests/assets_no_overlap.sql",
        ),
    ),
    4: Exercise(
        "ML",
        "test_m04_ml.py",
        MODELS,
        ("postgres", "mlflow", "s3"),
        (1,),
        ("ml/*.py", "ml/tests/**"),
        excludes=("ml/lgbm.py", "ml/policy_compare.py", "ml/drift.py"),
    ),
    5: Exercise(
        "Orchestration",
        "test_m05_orchestration.py",
        DATA,
        ("postgres", "redpanda", "s3", "iceberg", "mlflow"),
        (1, 3, 4),
        ("pipelines/dagster/**", "deploy/airflow/dags/**"),
    ),
    6: Exercise(
        "Generative AI",
        "test_m06_genai.py",
        APPLICATIONS,
        ("postgres", "ollama"),
        (1,),
        ("genai/**", "db/migrations/*rag*.sql"),
        excludes=("genai/text2sql.py", "genai/chat.py", "genai/redteam/**"),
    ),
    7: Exercise(
        "Backend",
        "test_m07_backend.py",
        APPLICATIONS,
        ("postgres", "valkey", "redpanda"),
        (1,),
        (
            "services/api/**",
            "services/gateway/**",
            "services/common/db.py",
            "services/common/settings.py",
            "db/migrations/*alert*.sql",
        ),
        excludes=("services/api/Dockerfile", "services/api/requirements.txt", "services/gateway/Dockerfile"),
    ),
    8: Exercise(
        "Security",
        "test_m08_security.py",
        PLATFORM,
        ("postgres", "valkey", "redpanda", "keycloak", "openbao"),
        (1, 7),
        (
            "services/api/app/**",
            "services/api/tests/**",
            "services/gateway/src/**",
            "services/gateway/package*.json",
            "services/common/secrets.py",
            "scripts/bao_setup.py",
            "docs/threat-model.md",
        ),
    ),
    9: Exercise(
        "Frontend",
        "test_m09_frontend.py",
        APPLICATIONS,
        ("postgres", "valkey", "redpanda"),
        (1, 7),
        ("services/web/**",),
        excludes=("services/web/Dockerfile",),
    ),
    10: Exercise(
        "Observability",
        "test_m10_observability.py",
        PLATFORM,
        ("postgres", "valkey", "redpanda", "prometheus", "otlp", "ollama"),
        (1, 6, 7),
        (
            "observability/**",
            "services/common/telemetry.py",
            "services/api/app/**",
            "genai/agent.py",
            "genai/rag.py",
        ),
    ),
    11: Exercise(
        "Cloud (OpenTofu)",
        "test_m11_cloud.py",
        PLATFORM,
        ("floci", "redpanda"),
        paths=("infra/aws/**", "services/notifier/**"),
        slow=True,
    ),
    12: Exercise(
        "Containers and K8s",
        "test_m12_containers_k8s.py",
        PLATFORM,
        ("redpanda",),
        (7, 9),
        (
            "services/api/Dockerfile",
            "services/api/requirements.txt",
            "services/gateway/Dockerfile",
            "services/web/Dockerfile",
            "deploy/k8s/**",
            ".dockerignore",
        ),
        slow=True,
    ),
    13: Exercise(
        "CI/CD and GitOps",
        "test_m13_cicd_gitops.py",
        PLATFORM,
        ("forgejo",),
        (12,),
        (
            ".github/workflows/**",
            "scripts/supply_chain.sh",
            "scripts/code_scan.sh",
            "deploy/argocd/**",
            "deploy/policies/**",
            "deploy/rollouts/**",
            "deploy/k8s/**",
            "catalog-info.yaml",
            "cosign.pub",
        ),
        slow=True,
        excludes=(REPO_TOOLS_WORKFLOW,),
    ),
    14: Exercise(
        "Integration",
        "test_m14_integration.py",
        INTEGRATION,
        ("postgres", "valkey", "redpanda", "keycloak", "floci"),
        (1, 7, 8, 11),
        ("docs/runbook.md", "docs/adr/**"),
    ),
    15: Exercise(
        "Second plant",
        "test_m15_second_plant.py",
        APPLICATIONS,
        ("postgres",),
        (1,),
        ("connectors/plt02/**", "deploy/site/**", "docs/runbook_plt02.md"),
        slow=True,
    ),
    16: Exercise(
        "Fine-tune a small LLM",
        "test_m16_finetuning.py",
        MODELS,
        ("mlflow", "ollama"),
        paths=("ml/notes_llm/**",),
        slow=True,
    ),
    17: Exercise(
        "Serve it at the edge",
        "test_m17_edge_inference.py",
        EDGE,
        ("edge",),
        (16,),
        ("services/edge/**", "reports/edge/*.json"),
        slow=True,
        excludes=("services/edge/capacity.py",),
    ),
    18: Exercise(
        "Experiments",
        "test_m18_experiments.py",
        MODELS,
        paths=("experiments/**",),
        slow=True,
        excludes=("experiments/distributed/**",),
    ),
    19: Exercise(
        "Plant floor: OT data",
        "test_m19_plant_floor.py",
        EDGE,
        ("ot-plc", "ot-broker", "ot-db"),
        paths=("services/ot/**", "deploy/ot/**"),
        slow=True,
    ),
    20: Exercise(
        "Control: from PID to MPC",
        "test_m20_process_control.py",
        EDGE,
        paths=("process_control/**",),
    ),
    21: Exercise(
        "Durable agents",
        "test_m21_durable_agents.py",
        APPLICATIONS,
        needs=(1, 15),
        paths=("services/durable_agent/**",),
        slow=True,
    ),
}

CHALLENGES = {
    1: Exercise(
        "New vendor",
        "test_r01_new_vendor.py",
        DATA,
        ("redpanda", "postgres", "valkey"),
        (2,),
        (
            "pipelines/stream/consumer.py",
            "pipelines/stream/models.py",
            "pipelines/stream/contract.py",
            "pipelines/stream/schemas/**",
            "contracts/**",
        ),
        extends=(2,),
    ),
    2: Exercise(
        "Delta and Iceberg",
        "test_r02_delta_iceberg.py",
        DATA,
        ("s3", "iceberg"),
        paths=("pipelines/delta/**",),
        extends=(3,),
    ),
    3: Exercise(
        "Polars at scale",
        "test_r03_polars_scale.py",
        DATA,
        paths=("pipelines/polars_gold.py", "docs/benchmark.md"),
        extends=(3,),
    ),
    4: Exercise(
        "SCD2",
        "test_r04_scd2.py",
        DATA,
        ("postgres", "iceberg", "s3"),
        (1, 3),
        (
            "pipelines/dbt/snapshots/**",
            "pipelines/dbt/models/scd/**",
            "pipelines/dbt/tests/assets_no_overlap.sql",
        ),
        extends=(3,),
    ),
    5: Exercise(
        "LightGBM and the business metric",
        "test_r05_lgbm_business.py",
        MODELS,
        ("mlflow", "s3"),
        paths=("ml/lgbm.py", "ml/policy_compare.py", "ml/boost_compare.py"),
        extends=(4,),
    ),
    6: Exercise("Drift", "test_r06_drift.py", MODELS, paths=("ml/drift.py",), extends=(4,)),
    7: Exercise(
        "Text-to-SQL",
        "test_r07_text2sql.py",
        APPLICATIONS,
        ("ollama",),
        paths=("genai/text2sql.py",),
        extends=(6,),
    ),
    8: Exercise(
        "Legacy code",
        "test_r08_legacy_code.py",
        INTEGRATION,
        paths=("legacy/report/**", "docs/postmortem-report.md"),
        extends=(14,),
    ),
    9: Exercise(
        "Databricks",
        "test_r09_databricks.py",
        DATA,
        paths=("docs/databricks.md",),
        extends=(3, 14),
    ),
    11: Exercise(
        "One gateway for every model",
        "test_r11_model_gateway.py",
        APPLICATIONS,
        ("llm-proxy", "llm-db", "llm-cache"),
        (6,),
        ("gateway/**", "genai/chat.py", "genai/rag.py", "genai/evals/judge.py"),
        slow=True,
        extends=(6,),
    ),
    14: Exercise(
        "See the defect at the edge",
        "test_r14_seal_vision.py",
        EDGE,
        paths=("ml/seal_vision.py",),
        slow=True,
        extends=(17,),
    ),
    15: Exercise(
        "The architecture on one table",
        "test_r15_architecture.py",
        INTEGRATION,
        paths=("docs/architecture/**",),
        extends=(14,),
    ),
    12: Exercise(
        "Teach preferences, then prove it",
        "test_r12_preferences.py",
        MODELS,
        paths=("ml/preference/**", "reports/r12/*.json", "reports/r12/*.jsonl"),
        extends=(16,),
    ),
    13: Exercise(
        "Serve many, train across processes",
        "test_r13_many_processes.py",
        PLATFORM,
        paths=("services/edge/capacity.py", "experiments/distributed/**", "reports/r13/*.json"),
        slow=True,
        extends=(17,),
    ),
    10: Exercise(
        "Attack your own assistant",
        "test_r10_redteam.py",
        PLATFORM,
        needs=(6,),
        paths=(
            "genai/redteam/**",
            "genai/redteam.py",
            "genai/guardrails.py",
            "docs/security/**",
            "tests/test_r10_*.py",
            "reports/r10/**",
        ),
        extends=(6,),
    ),
}

EXERCISES = {str(n): exercise for n, exercise in MODULES.items()}
EXERCISES.update({f"R{n}": exercise for n, exercise in CHALLENGES.items()})
KEYS = tuple(EXERCISES)

# Pytest function names, in execution order. Each subset can run on its own.
ESSENTIAL_TESTS = {
    "3": ("test_backfill_loads_the_history_and_is_idempotent",),
    "6": (
        "test_agent_uses_a_tool_and_answers",
        "test_agent_tolerates_a_nonexistent_tool",
        "test_agent_stops_at_the_step_limit",
    ),
    "10": ("test_prometheus_alerts_are_valid",),
    "13": (
        "test_workflow_secure_and_well_built",
        "test_images_build_in_parallel_and_only_if_everything_passes",
        "test_third_party_actions_pinned_by_full_sha",
    ),
}


def check_targets(key: str, depth: str = "complete") -> tuple[str, ...]:
    key = exercise_key(key)
    path = f"checks/{EXERCISES[key].check}"
    if depth == "complete":
        return (path,)
    if depth == "essential" and key in ESSENTIAL_TESTS:
        return tuple(f"{path}::{test}" for test in ESSENTIAL_TESTS[key])
    raise ValueError(f"Depth {depth!r} is unavailable for {key}. Essential is offered for 3, 6, 10 and 13.")


def exercise_key(key: str | int, *, allow_all: bool = False) -> str:
    value = str(key).strip().upper()
    if allow_all and value == "ALL":
        return "all"
    prefix = "R" if value.startswith("R") else ""
    number = value[1:] if prefix else value
    if number.isascii() and number.isdecimal():
        normalized = f"{prefix}{number.lstrip('0') or '0'}"
        if normalized in EXERCISES:
            return normalized
    challenges = ", ".join(f"R{number}" for number in CHALLENGES)
    valid = f"{min(MODULES)}–{max(MODULES)} or {challenges}"
    raise ValueError(f"Invalid key {key!r}: use {valid}" + (", or all." if allow_all else "."))


def dependencies(key: str) -> set[str]:
    """Return the transitive code dependencies of an exercise."""
    needs = {str(n) for n in EXERCISES[key].needs}
    return needs.union(*(dependencies(n) for n in needs))


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("key")
    args = parser.parse_args()
    try:
        print(f"checks/{EXERCISES[exercise_key(args.key)].check}")
    except ValueError as exc:
        parser.exit(2, f"error: {exc}\n")
