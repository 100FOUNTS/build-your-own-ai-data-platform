# Build your own AI data platform

**Learn the modern data + AI stack by building a whole platform, piece by piece.** Streaming ingestion, a lakehouse, ML with
experiment tracking, a RAG assistant with evals and guardrails, APIs, a real-time frontend, security, observability, cloud
infrastructure as code, containers, Kubernetes and GitOps — all wired together around one plant, all running on your machine. **Part 2** adds a second plant:
forward-deployed engineering against a legacy system, a fine-tuned small LLM served at the edge, and a rollout you can prove worked.

![License: MIT](https://img.shields.io/badge/license-MIT-green)
![Python 3.12](https://img.shields.io/badge/python-3.12-blue)
![Time: 130-159 h](https://img.shields.io/badge/time-130--159%20h-orange)
![Runs locally](https://img.shields.io/badge/runs-100%25%20local-lightgrey)

> **Nothing is done here.** The “company” hands you a base platform (databases, Kafka, storage, Keycloak… started with one
> command), a plant simulator and data. **You write** everything on top: the ingestion, the lakehouse, the model, the AI,
> the APIs, the frontend, the infrastructure as code, the deployment and the observability.
> Each module has a guide with the **what, why and what-for**, automatic checks that verify your work against real services
> (`make check-N`) and an optional mentor (Claude Code) that asks you questions instead of giving you the answer.

**Stack:** Python · SQL · TypeScript · PostgreSQL · Redis (Valkey) · pgvector · Kafka (Redpanda) · Spark · Iceberg · Delta Lake · DuckDB · dbt ·
Polars · Dagster · pandas · scikit-learn · PyTorch · LightGBM · MLflow · Ollama · RAG · LangGraph · MCP · evals · guardrails · FastAPI · Node.js ·
React/Next.js · Keycloak (OIDC) · OpenBao · OpenTelemetry · Prometheus · Grafana · Loki · Tempo · OpenTofu · AWS (emulated) · Docker ·
Kubernetes (kind) · GitHub Actions · Trivy · Syft · cosign · Semgrep · Gitleaks · Kyverno · Argo CD · Argo Rollouts · Backstage ·
LoRA (mlx-lm / PEFT) · llama.cpp (GGUF) · difference-in-differences

---

## The case

You are an engineer at the company that runs **pumping plant PLT01**: 12 centrifugal pumps. Marta, the head of maintenance,
asks: *“Every day tell me which pumps are most at risk of failing in the next week, warn me in real time when one crosses the
threshold, and make it secure, observable and deployable without surprises.”*

You get: 90 days of history (777,600 readings, 16 failures), a simulator that emits readings **live** (with defective and
repeated messages, like real life), the pump master data, work orders and 12 maintenance manuals.

```
 sensors ─► Kafka ─► validate/dedupe ─► Spark ─► Iceberg ─► dbt+DuckDB ─► ML (sklearn+PyTorch, MLflow) ─► Postgres
 (simulator)  (M2)       (M2)           (M3)     (M3)         (M3)              (M4)                       (M1)
                                                                                                            │
   AI assistant: RAG(pgvector)+LangGraph+MCP+evals (M6)      Dagster orchestrates it all (M5)               ▼
                                                              FastAPI API (M7) ──► alerts ─► Kafka ─► SSE gateway (M7)
   Keycloak(OIDC) + OpenBao + threats (M8)                          │                              │         │
   Next.js/React (M9) ◄────────────────────────────────────────────┘                              ▼         ▼
   OTel→Prometheus/Tempo/Loki→Grafana (M10)      notifier → SNS/SQS on local AWS (M11)           browser   Docker/K8s (M12) · CI/CD+GitOps (M13)
```

## Choose an area

Pick two or three areas for the job you want. The [role paths](guide/role_paths.md) show which modules to build, which supporting code you can borrow, and what each path prepares you to discuss in an interview.

### Foundation

| # | Module | What you build | Tools | Hours |
|---|---|---|---|---|
| 0 | [Engineering foundations](guide/00_foundations.md) | Professional Git, hooks, `uv`/`ruff`/`pytest`, shell, SQL | Python, uv, ruff, pytest, SQL, Git, Linux | 3–4 |
| 1 | [Databases](guide/01_databases.md) | Schema with constraints, migrations, indexes, a view; cache and rate limiting | PostgreSQL, Redis (Valkey) | 4–5 |

### Data

| # | Module | What you build | Tools | Hours |
|---|---|---|---|---|
| 2 | [Streaming](guide/02_streaming.md) | A consumer that validates, deduplicates and sets the bad aside (DLQ) | Kafka (Redpanda), Pydantic, Redis | 4–5 |
| 3 | [Lakehouse](guide/03_lakehouse.md) | Spark batch and streaming → Iceberg; dbt on DuckDB | Spark, Iceberg, local S3, DuckDB, dbt | 8–10 |
| 5 | [Orchestration](guide/05_orchestration.md) | The pipeline as an asset graph, checks, scheduling and a retrain → compare → promote loop | Dagster (Airflow as a bonus), MLflow | 5–7 |

### Models

| # | Module | What you build | Tools | Hours |
|---|---|---|---|---|
| 4 | [ML](guide/04_ml.md) | Two models, experiments, champion registration, scoring | pandas, scikit-learn, PyTorch, MLflow | 5–6 |
| 16 | [Fine-tune a small LLM](guide/16_llm_finetuning.md) | A rules baseline, a few-shot base model and a LoRA fine-tune that turn a technician's note into JSON, compared honestly on hidden notes (macro-F1, JSON validity), logged to MLflow | Ollama, mlx-lm / PEFT, Qwen3-0.6B, MLflow | 6–8 |
| R12 | [Teach preferences, then prove it](guide/challenges/R12_preferences.md) | Audit technician choices, run DPO, and evaluate release gates with paired uncertainty | PyTorch, TRL, PEFT | 5–7 |
| 18 | [Experiments](guide/18_experiments.md) | A randomized staggered rollout of the new alert policy across the fleet: power plan, staggered-adoption DiD, event study with placebo leads, bootstrap interval, naive-TWFE bias, a decision memo | NumPy/pandas, the rollout simulator | 5–6 |

### Applications and agents

| # | Module | What you build | Tools | Hours |
|---|---|---|---|---|
| 6 | [Generative AI](guide/06_generative_ai.md) | Evaluated RAG (retrieval and answer faithfulness), guardrails mapped to OWASP, an agent, an MCP server | LLMs, embeddings, pgvector, LangGraph, MCP, evals, LLM-as-judge, guardrails (Qdrant as a bonus) | 13–15 |
| R11 | [One gateway for every model](guide/challenges/R11_model_gateway.md) | Team keys, budgets, a small-first route, fallback, isolated caching and streaming | LiteLLM, PostgreSQL, Valkey | 5–7 |
| 7 | [Backend](guide/07_backend.md) | A validated REST API, cache, real time | FastAPI, Pydantic, Node.js, TypeScript | 6–8 |
| 9 | [Frontend](guide/09_frontend.md) | A dashboard with SSR, login and live alerts | React, Next.js, TypeScript | 6–8 |
| 15 | [A second plant (forward-deployed engineer)](guide/15_second_plant_fde.md) | A client interview (role-play), a connector from a legacy CMMS (watermark, DST, retries, corrections), a read-only MCP server, an offline site box and its runbook | Claude role-play, HTTP/XML, Postgres upserts, zoneinfo, MCP, Docker internal networks | 8–10 |
| 21 | [Durable agents](guide/21_durable_agents.md) | A reviewed maintenance draft that survives worker crashes and deployments | Temporal, Ollama chat API, idempotent CMMS, OpenTelemetry | 7–9 |

### Platform and security

| # | Module | What you build | Tools | Hours |
|---|---|---|---|---|
| 8 | [Security](guide/08_security.md) | JWT/roles, secrets, a threat model | OAuth 2.0, OIDC, Keycloak, OpenBao, STRIDE | 6–8 |
| 10 | [Observability](guide/10_observability.md) | Correlated traces, metrics and logs, traces of the AI agent, a dashboard, SLOs with burn-rate alerts | OpenTelemetry (with the GenAI conventions), Prometheus, Grafana, Loki, Tempo | 9–11 |
| 11 | [Cloud](guide/11_cloud.md) | Infrastructure as code for AWS (local) | AWS (S3, IAM, SNS/SQS, VPC), OpenTofu | 6–8 |
| 12 | [Containers and K8s](guide/12_containers_k8s.md) | Secure images and deployment to a cluster | Docker, Kubernetes (kind) | 6–8 |
| 13 | [CI/CD and GitOps](guide/13_cicd_gitops.md) | A CI pipeline that scans the code, scans, inventories (SBOM) and signs the image; a cluster that only admits signed images; canary releases with automatic rollback; a service catalog | GitHub Actions (act), Semgrep, Gitleaks, Trivy, Syft, cosign, Kyverno, Argo CD, Argo Rollouts, Backstage | 12–13 |
| R13 | [Serve many, train across processes](guide/challenges/R13_many_processes.md) | An SLO capacity plan from load tests and a CPU distributed job that resumes after worker loss | llama.cpp, PyTorch DDP, Gloo | 6–8 |

### Industrial and edge

| # | Module | What you build | Tools | Hours |
|---|---|---|---|---|
| 17 | [Serve it at the edge](guide/17_edge_inference.md) | The fine-tune as a GGUF (Q8_0 and Q4_K_M) behind llama-server with JSON-schema constrained output, a 20-technician load test (TTFT, p95, tokens/s), a decision record against an SLO; bonus: a confidence-based escalation gateway | llama.cpp, GGUF, JSON Schema/GBNF, httpx/asyncio | 5–7 |
| 19 | [Plant floor: OT data](guide/19_plant_floor.md) | Read-only PLC subscription, a versioned tag map, store and forward, an event-time historian, and OT/DMZ/IT separation | OPC UA, Mosquitto, Sparkplug B, TimescaleDB | 9–12 |
| 20 | [Control: from PID to MPC](guide/20_process_control.md) | Identify a two-pump tank, tune PID, shift pumping by tariff with constrained MPC, and test operator takeover and fallback | python-control, CasADi, hydraulic simulator | 8–10 |
| R14 | [See the defect at the edge](guide/challenges/R14_seal_vision.md) | A CPU seal inspector, FP32/INT8 comparison, review on unusable frames, and verified offline rollback | PyTorch, ONNX Runtime, Docker Compose | 5–7 |

### Full-platform integration

| # | Module | What you build | Tools | Hours |
|---|---|---|---|---|
| 14 | [Integration](guide/14_integration.md) | A runbook, ADRs and an end-to-end alert flow | everything | 3–4 |
| R15 | [The architecture on one table](guide/challenges/R15_architecture.md) | A client decision dossier, C4 views, traceable requirements, a rerunnable cost model, and a pilot with an exit | Mermaid, Python, Node.js | 5–7 |

**Part 2 — the second plant (PLT02), modules 15–18.** PLT01 works, so the company buys a second plant. It brings three problems the first one never had: its maintenance
records live in a **legacy CMMS** (a 15-year-old system nobody has documented properly), its **internet is flaky and its data must stay on
site**, and 20 technicians write the failure notes **as free text**. You go there as a forward-deployed engineer: you interview the client and connect the legacy system (15), teach a small
language model to read the technicians' notes (16) and run it on a box with no cloud and no GPU (17); then you prove, with a staggered rollout and difference-in-differences, that the new
alert policy actually reduced downtime across the company's fleet (18). Module 15 uses the database work from module 1, and module 17 uses the fine-tune from module 16. Module 18 runs independently on a simulated fleet of the company's lines.


**Total ≈ 138–169 hours.**

### Pick a depth and a path

- **Complete** means doing the full module. **Expert** adds its optional industry challenges where available.
- **Mode** controls how you work through that depth. Pick solo, guided or walkthrough per module.
- Run `make path` to list jobs. For example, `make path ROLE=data-engineer` saves the role and `make next` follows its order. Progress shows how many modules you have mastered for that role.
- For the whole platform, choose `make path ROLE=all`. The recommended order is **0, 1 → 2, R1, 3, R2, R3, R4 → 4, R5, R6, 5 → 6, R7, R10, R11 → 7, 8, 9 → 10, 11, 12, 13 → 14, R8, R15 → 15, 21 → 16, R12, 17, R13, 18 → 19, 20, R14 → R9**.

### Work the way you would on the job

Each module opens with **the request** as it arrives from a colleague, includes an optional incident in an inherited system
(`make incident N=3`, then `make incident-check N=3`) and ends with a short handoff. When you finish an area, its
[capstone](guide/capstones/README.md) turns the work into something you can demo in ten minutes (`make capstone AREA=data`).

## Industry challenges (optional)

Optional challenges extend the modules with what you see most on a real job: a vendor that changes the schema and the units, stopped at the door by a data contract in a schema registry (R1), **Delta Lake** next to
Iceberg (R2), **Polars** at 5× scale with a benchmark done with method (R3), dimension history with **SCD2** in dbt (R4), **LightGBM** with the business metric
and the why of each alert, compared with the default policy through a block bootstrap (R5), **drift** that catches a silent unit change without alert fatigue (R6), safe **text-to-SQL** (R7), **legacy code** with
bugs, regression tests, a postmortem and a coding agent you supervise (R8), a map onto **Databricks** (R9), a **local LLM gateway** with per-team limits (R11), **preference tuning** (R12), **serving capacity and distributed training** (R13), **edge vision** (R14) and an **architecture decision dossier** (R15). Guides in [`guide/challenges/`](guide/challenges/README.md); `make challenge-N` checks one, `make challenges` all of them.

## What your machine needs

- **Docker** (Docker Desktop on macOS/Windows, Docker Engine on Linux), with **≥ 12 GB of memory** for Docker. With 8 GB it works if you run one module at a time
  (each module says which services it needs; `make down` between modules).
- [`uv`](https://docs.astral.sh/uv/), **Node.js ≥ 20**, `make`, and [**Ollama**](https://ollama.com) running on the host with `mxbai-embed-large` (embeddings) and a chat model (`qwen3:4b-instruct`).
- For modules 11–13: OpenTofu, kind, act, kubectl, Helm, Trivy, Syft, cosign, Semgrep and Gitleaks (`brew install opentofu kind act kubectl helm trivy syft cosign semgrep gitleaks` on macOS; see each project's docs on Linux).
- **Modules 16–17 (Part 2):** Apple Silicon with 16 GB is the recommended machine (LoRA training in minutes, GPU inference). Linux, Windows (WSL2) and Intel Macs work through a documented
  free CPU path (PEFT and, if needed, a smaller model): 30–90 minutes of training instead of minutes. The extra installs are `uv sync --group llm` and `make edge-setup` (a pinned
  llama.cpp release; nothing to `brew install`) plus `ollama pull qwen3:0.6b`. Module 15 only needs Docker able to build images.
- ~25 GB of free disk (Docker images, models and OpenTofu providers); ~35 GB if you also do modules 16–17 (model weights and GGUF files).
- You will check all of it with your own `scripts/doctor.sh` in module 0.

It was built and tested on macOS (Apple Silicon). The host ports are chosen to avoid the usual clashes (Postgres on 5433, Redis on 6380, MLflow on 5001); if one is busy on your machine, change it in `compose.yaml` and `platform.env`.

## Get started

```bash
git clone https://github.com/100FOUNTS/build-your-own-ai-data-platform.git
cd build-your-own-ai-data-platform
make work-branch NAME=my-work    # your branch starts from main
make setup                       # installs the Python dependencies with uv
ollama pull mxbai-embed-large    # embeddings for module 6
ollama pull qwen3:4b-instruct    # chat model for module 6 and challenge R7
ollama pull qwen3:0.6b           # few-shot baseline of module 16 (Part 2)
make check-0                     # everything fails with a clear message: that is your starting point
```

Then open [`guide/00_foundations.md`](guide/00_foundations.md). The plant's 90-day history is already in `data/history/`
(`make history` regenerates it, identical, if you ever need to).

## How you work

1. Read the module guide in [`guide/`](guide/). Start with *The request* in modules 0 and 1, or *Why this module exists* elsewhere.
2. Start the services the module asks for (`make up-db`, `make up-stream`…).
3. Build. If you get stuck: `/hint N`. To understand a concept: `/why <topic>`.
4. Check: `make check-N` (the error message tells you what fails and why it matters; it doesn't give you the solution).
5. Review: `/review N` (Claude Code as a senior teammate). Then answer 2–3 comprehension questions in your own words.
6. Write down your decisions in `notes/`. In modules 0 and 1, try the optional incident and use *Deliver it* to practice the handoff.

`make progress` shows which module you are on. `make check` runs them all. The challenges run separately: `make challenge-N`.

It also works **without Claude Code**: the guides and the checks are self-sufficient. With [Claude Code](https://claude.com/claude-code) the repo
turns on a mentor mode (`CLAUDE.md` and `.claude/commands/`): `/module N`, `/hint N`, `/why <topic>`, `/review N` (N can also be a challenge, e.g. `R5`).
See [using other agents](guide/other_agents.md) for OpenCode, Codex CLI, and free local models with Ollama.

### Three ways to do each module

Choose per module or challenge: **solo** (you build alone; Claude gives a small hint when asked),
**guided** (the default: you build with mentoring), or **walkthrough** (Claude builds in small pieces; you run them and make the key decisions).
Set it with `/mode 5 solo` or `make mode N=5 MODE=solo` (challenges: `/mode R3 walkthrough`); `make modes` shows your choices.
Every mode ends with a green check and 2–3 comprehension answers in your own words; walkthrough also includes **Your turn**, done alone.
Your decision notes stay yours in every mode. You can switch at any time; walkthrough uses more of your Claude usage.
See [learning modes](guide/modes.md) for the full workflow and time estimates.

## Rules of the game

1. **`data/history` and `platform/` are not edited**: they are “the plant” and “the platform team”.
2. **Don't open `checks/_heldout.jsonl`** until you finish module 6, nor `checks/_plt02_heldout.jsonl` until you finish module 16: they hold hidden test cases. Opening them takes away exactly the learning.
3. **No credentials in the code** (module 8 watches for it). Paths and URLs come from environment variables (`platform.env`, local development values only).
4. **There is no single solution.** The checks verify behavior and properties (does it duplicate when repeated? is there time leakage? is the
   forged token rejected?), not your style.

## What it covers and what it doesn't

The area map lists the work the automatic checks cover. **Bonus exercises** (`make bonus`): comparing with Qdrant (module 6) and expressing the pipeline
as an Airflow DAG (module 5; written only, not run). R5 has an optional XGBoost and Optuna comparison (`make challenge-5-bonus`). **Industry challenges** (`make challenges`): Polars, Delta Lake, LightGBM, dbt snapshots (SCD2), PSI, text-to-SQL,
legacy code, a Databricks design document, edge vision and an architecture review. Trying the design on Databricks Free Edition is optional.

**Not covered** (on purpose): React Native, Pulumi, Flink, Spring Boot, Pinecone/Milvus, CloudWatch, and running Backstage (you only write
its catalog). They are in `guide/role_paths.md` with how to study them separately. The OT module models zones and conduits on local Docker bridges. Real cloud accounts, production certificate operations,
plant network enforcement and real costs need a real environment.

## Repository map

```
README.md  CLAUDE.md  Makefile  compose.yaml  platform.env
guide/      the guides (00_foundations … 21_durable_agents), glossary, role paths and challenges/ (see the index)
notes/      YOUR decision notebook
platform/   what the platform team gives you (simulator, configs, manuals corpus, Keycloak realm…) — not edited
data/       the plant's history (Parquet) — read only
checks/     the checks for every module and every challenge
legacy/     the previous team's code (challenge R8): here you DO fix it
db/ scripts/ sql/ services/ pipelines/ ml/ genai/ connectors/ experiments/ observability/ infra/ deploy/ docs/ tests/   ← this is where YOU build
.claude/    optional mentor mode for Claude Code
```

## Save and borrow verified work

The repository does not ship finished modules today: the tags below are created by whoever completes a module and runs `make save`.

- Keep your work on the branch set by `make work-branch NAME=my-work`. Run `make check-7`, commit your work, and run `make save N=7` from a clean tree. This creates a local `solution-m07` tag and updates the local `solution` branch when it is free to update. Your checkout stays in place. For private or ignored paths, the snapshot keeps the version tracked on `main` and leaves out files you added there.
- Save a challenge the same way after `make challenge-5` with `make save N=R5`, which tags `solution-r05`. The local `solution` branch keeps its reference files and takes your changes relative to `main`, while preserving the solutions for challenges you have yet to pass. Open those references after finishing the challenges. Use `FORCE=1` to replace a tag you previously saved.
- If a supporting module has a local tag, run `make borrow N=7` to copy only that module's files. Borrowing lists any differing files and copies nothing until every target is absent or identical. The 📦 marker records borrowed code. If you lack the tag, you can build the module in `/mode 7 walkthrough`. Keep your own decision notes for modules and challenges that ask for them.

Save each module as soon as it passes. Later work edits earlier files in place, for example module 10 instruments the agent and API from modules 6 and 7. A module tag captures the files at that point in the exercise. If two tags contain different versions of a shared file, review the changes and integrate them as you would changes from a teammate.

## License

[MIT](LICENSE).
