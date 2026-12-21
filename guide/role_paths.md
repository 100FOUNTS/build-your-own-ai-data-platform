# Paths by role

Pick a job, then pick the two or three areas you want to know best. `make path` lists the available roles.
For example, `make path ROLE=industrial-ai` saves the role locally. `make next` suggests one step in the selected
order and `make progress` counts the modules you have mastered for that role. Use `make gaps ROLE=industrial-ai`
to review one role's remaining work and gaps. `make gaps` gives a short summary for each role.

**Build** lists the full modules you do for that role. **Borrow** lists earlier code those checks or challenges
use. Run `make borrow N=...` before the first exercise that needs the supporting code. If the tag is missing,
you can do that module in walkthrough. Challenges are optional practice for Expert depth. The role path
includes its listed challenges in the suggested order. See the [area map](../README.md#choose-an-area)
and [challenge guides](challenges/README.md).

| Role and slug | Build in order | Borrow if needed | Challenges | What you can show in an interview | What the exercise leaves out |
|---|---|---|---|---|---|
| **Data engineer** `data-engineer` | 0 · 1 · 2 · 3 · 5 · 10 · 11 · 12 · 14 | 4 · 6 · 7 · 8 · 9 | R1 · R2 · R3 · R4 · R8 · R9 | Idempotent ingestion, data contracts, Iceberg and Delta, SCD2, Polars, orchestration, and a Databricks migration plan. | Managed multi-tenant streaming, petabyte operations, and Databricks administration. |
| **Applied ML / AI** `applied-ai` | 0 · 4 · 5 · 6 · 10 · 16 | 1 · 3 · 7 | R5 · R6 · R7 · R8 · R11 · R12 | Honest evaluation, MLflow, business metrics, evaluated RAG, guardrails, traced agents, and a small fine-tune with preference evaluation. | Online experimentation with real users, production feedback loops, and large-scale serving. |
| **Backend / Full-stack** `full-stack` | 0 · 1 · 7 · 8 · 9 · 10 · 12 · 14 | 2 · 6 · 11 | R1 · R7 · R8 · R11 | A validated REST API, OIDC, real-time events, a Next.js dashboard, containers, and a legacy code review. | Mobile clients, payments, or production-scale frontend and database operations. |
| **Platform / DevOps / SRE** `platform-sre` | 0 · 8 · 10 · 11 · 12 · 13 · 14 | 1 · 6 · 7 · 9 | R8 · R9 | IaC, Kubernetes, signed images, admission policies, GitOps, canaries, SLOs, and a postmortem. | Operating a real multi-zone estate, capacity on call, or live cloud billing. |
| **Forward-deployed / solutions engineer** `forward-deployed` | 0 · 1 · 6 · 8 · 12 · 14 · 15 | 2 · 7 · 9 · 11 | R1 · R8 | A discovery interview, an idempotent legacy connector, a read-only MCP service, and an offline site handoff. | Travel, customer procurement, field hardware installs, and operating a real cutover. |
| **ML Engineer (LLMs)** `llm-engineer` | 0 · 4 · 5 · 6 · 10 · 16 | 1 · 3 · 7 | R5 · R6 · R7 · R11 · R12 | Rules, prompting and LoRA compared on hidden notes, per-field macro-F1, JSON validity, leakage checks, MLflow, and a DPO release decision. | Large-model training, distributed accelerators, and long-term model operations. |
| **Edge AI / inference engineer (LLM serving)** `edge-ai` | 0 · 10 · 16 · 17 | 1 · 6 · 7 | R7 · R13 · R14 | GGUF quantization, schema-constrained output, 20-user load tests, measured TTFT, p95 latency, throughput and capacity, and offline vision releases with CPU accuracy and p95 latency evidence. | Embedded firmware, power profiling, accelerator fleets, and hardware qualification. |
| **Data scientist** `data-scientist` | 0 · 4 · 5 · 10 · 18 | 1 · 3 · 6 · 7 | R5 · R6 · R7 | Power, a randomized staggered rollout, DiD, event studies and placebo checks, pump-level bootstrap, and a decision memo. | Working with live stakeholders and the real data collection or governance that shapes a study. |
| **AI engineer (applications)** `ai-applications` | 0 · 6 · 7 · 10 · 15 · 17 · 21 | 1 · 16 | R7 · R8 · R11 | Evaluated RAG, guardrails, MCP, trace evidence, schema-constrained edge inference, and reviewed drafts that survive restarts. | Consumer-scale serving, product analytics, and managing long-running production feedback. |
| **Industrial AI** `industrial-ai` | 0 · 1 · 2 · 4 · 14 · 15 · 18 · 19 · 20 | 7 · 8 · 11 | R1 · R6 · R14 | Plant data quality, predictive maintenance, legacy maintenance systems, rollout decisions, simulated OT integration, PID and MPC control with fallback, and a synthetic visual inspection trial. | Wiring real controllers, operating a production OT network, safety certification, and real field data. |
| **Agentic AI** `agentic-ai` | 0 · 6 · 10 · 15 · 21 | 1 · 7 | R7 · R10 | Bounded tool use, an evaluated RAG agent, MCP permissions, traced tool calls, and durable approval with a crash drill. | Browser and computer use, distributed agent operations at scale. |
| **AI Solutions Architect** `ai-solutions-architect` | 0 · 6 · 8 · 11 · 14 · 15 · 18 · 21 | 1 · 7 | R8 · R9 · R15 | Architecture decisions with alternatives, C4 views, a cost model, an authenticated demo, rollout and exit evidence, and durable approval across releases. | Vendor procurement, enterprise-scale cost modelling, and production governance across teams. |
| **AI Platform** `ai-platform` | 0 · 5 · 10 · 11 · 12 · 13 · 14 | 1 · 3 · 4 · 6 · 7 · 8 · 9 | R6 · R8 · R11 | A data and training workflow operated with SLOs, signed releases, GitOps, and a platform runbook. | A multi-tenant GPU platform, managed feature stores, and developer self-service at scale. |
| **ML Engineer** `ml-engineer` | 0 · 3 · 4 · 5 · 18 | 1 | R5 · R6 | Time-aware feature computation and evaluation, reproducible training, champion promotion, drift and rollout analysis. | Online features at high throughput, multi-node training, and live A/B infrastructure. |
| **AI Security Engineer** `ai-security` | 0 · 6 · 8 · 10 · 13 · 15 | 1 · 7 · 9 · 12 | R7 · R10 | A threat model, OIDC and scoped secrets, RAG guardrails, a signed supply chain, an offline least-privilege service, and a measured red team of the assistant. | Formal assurance, adversarial model research, and production security response. |
| **Foundation Model / Post-Training** `post-training` | 0 · 16 · 17 | — | R12 · R13 | A reproducible LoRA fine-tune, prompt and rules baselines, held-out evaluation, DPO release gates, edge export trade-offs, and a CPU DDP restart. | Pretraining, alignment research, and distributed accelerator training. |
| **AI Infrastructure** `ai-infrastructure` | 0 · 10 · 11 · 12 · 13 · 17 | 1 · 6 · 7 · 9 · 16 | R9 · R11 · R13 · R14 | Repeatable IaC, container scheduling, signed releases, tracing, performance evidence from local inference, a serving capacity plan, and a distributed job restart. | GPU schedulers, accelerator networking, multi-zone capacity, and production cost tuning. |
| **Everything** `all` | 0–20 in the [complete order](../README.md#pick-a-depth-and-a-path) | — | R1 · R2 · R3 · R4 · R5 · R6 · R7 · R8 · R9 · R10 · R11 · R12 · R13 · R14 · R15 | A complete local industrial AI platform, from ingestion through an authenticated alert and a measured rollout. | Production operations, field deployment, and deep specialization in any single stack component. |

## Suggested learning modes

Try solo for the modules at the heart of your role, guided for modules where feedback will help, and walkthrough
for supporting pieces when you need to build them. Where a supporting tag is available, follow the Borrow column
above. The [mode guide](modes.md) explains how to switch.

| Role you are aiming for | Solo | Guided | Walkthrough |
|---|---|---|---|
| **Data engineer** | 1 · 2 · 3 | 0 · 5 · 10 · 14 | 4 · 11 · 12 |
| **Applied ML / AI** | 4 | 0 · 5 · 6 · 16 (optional) | 1 · 3 · 7 · 10 |
| **Backend / Full-stack** | 7 · 9 | 0 · 1 · 8 · 10 · 14 | 12 |
| **Platform / DevOps / SRE** | 12 · 13 | 0 · 10 · 11 · 8 · 14 | 1 · 7 |
| **Forward-deployed / solutions engineer** | 15 | 0 · 1 · 6 · 8 · 14 | 7 · 12 |
| **ML Engineer (LLMs)** | 4 · 16 | 0 · 5 · 6 | 1 · 3 · 10 |
| **Edge AI / inference engineer (LLM serving)** | 17 | 0 · 16 · 10 | 4 · 6 |
| **Data scientist** | 4 · 18 | 0 · 5 | 1 · 3 · 10 |
| **AI engineer (applications)** | 6 | 0 · 7 · 15 · 17 · 21 | 1 · 10 |
| **Industrial AI** | 2 · 15 · 18 · 19 · 20 | 0 · 1 · 4 · 14 | 7 · 8 · 11 |
| **Agentic AI** | 6 | 0 · 10 · 15 · 21 | 1 · 7 |
| **AI Solutions Architect** | 14 · 15 | 0 · 6 · 8 · 11 · 18 · 21 | 1 · 7 |
| **AI Platform** | 5 · 13 | 0 · 10 · 11 · 12 · 14 | 1 · 3 · 4 · 6 · 7 · 8 · 9 |
| **ML Engineer** | 4 · 5 | 0 · 3 · 18 | 1 |
| **AI Security Engineer** | 8 · 13 | 0 · 6 · 10 · 15 | 1 · 7 · 9 · 12 |
| **Foundation Model / Post-Training** | 16 | 0 · 17 | — |
| **AI Infrastructure** | 11 · 12 · 13 | 0 · 10 · 17 | 1 · 6 · 7 · 9 · 16 |
| **Everything** | 2–3 modules you want to master | 0 and the remaining modules | Supporting pieces you want to understand first |

For **Everything**, start in guided and pick two or three modules you want to master in solo. The module 15 interview
and all decision notes are yours in every mode.

## Roles outside this exercise

**Physical AI** requires sensors and actuators in a real control loop, hardware integration and safety testing.
Here the pumps and plant signals are simulated. **AI Research** calls for original hypotheses, new methods and
experiments against research baselines. This exercise applies established methods and evaluates them on a bounded case.

## What is not here (and how to study it separately)

| Tool | Why it is not here | How to practice it |
|---|---|---|
| React Native | It needs emulators/devices and a separate ecosystem | Expo + the same API; start with the official guide |
| Pulumi | It is an alternative to OpenTofu (same concept, another language) | Rewrite `infra/aws` in Python with Pulumi and compare |
| Flink | It overlaps with Spark Structured Streaming in this case | Flink SQL on the `plant.readings.clean` topic (1 h windows) |
| Airflow (running it) | Dagster covers orchestration; Airflow stays a static bonus | Start `apache/airflow` in Docker and mount `deploy/airflow/dags` |
| Backstage (running it) | Setting up the portal is a project of its own; here you write its catalog | `npx @backstage/create-app` and import your `catalog-info.yaml` |
| CloudWatch, Pinecone, Milvus, Spring Boot | Paid services, or outside this case | Official documentation; Floci emulates CloudWatch Logs/Metrics |

## Courses that complement it

Each module says at the end which free course reinforces it (Data Engineering Zoomcamp, MLOps Zoomcamp, LLM Zoomcamp,
Grafana Learning Hub, Full Stack Open, Uplimit's DevOps course…). Use them in parallel: the course teaches the topic; this exercise forces
you to **integrate** it with everything else, which is the hard part on a real job.
