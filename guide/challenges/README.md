# Industry challenges

Optional challenges that extend the modules with what you see most on a real job and the modules don't cover: data that changes without warning,
**Delta Lake** next to Iceberg, **Polars**, dimension history (**SCD2**), **LightGBM** with business metrics, **drift** without alert fatigue,
safe **text-to-SQL**, **legacy code** with bugs, **Databricks** migration, a shared **LLM gateway**, **preference tuning**, **serving capacity and distributed training**, **offline visual inspection** and an **architecture decision dossier**.

Just like the modules, **nothing is done for you** here: each guide gives you the what, the why and the what-for, the contract and hints; you write the code.
Only R8 hands you code, because the challenge is precisely inheriting it.

| Challenge | Extends | What you build | Tools | Hours | Services | Check |
|---|---|---|---|---|---|---|
| [R1](R1_new_vendor.md) New vendor | M2 | The consumer accepts a v2 schema with other units, rejects unknown versions, deduplicates across formats; then registers and enforces a data contract with compatibility rules | Kafka, Pydantic, Redis, Schema Registry | 4–5.5 | `up-db up-stream` | `make challenge-1` |
| [R2](R2_delta_iceberg.md) Delta and Iceberg | M3 | Publish bronze (Iceberg) as an idempotent Delta table, with time travel and read by another engine | Delta Lake (delta-rs), PyIceberg, DuckDB | 3–4 | `up-lake` | `make challenge-2` |
| [R3](R3_polars_scale.md) Scale 5× with Polars | M3 | The gold layer with Polars (lazy) on 60 pumps, plus a performance report with method | Polars, DuckDB, `EXPLAIN` | 4–5 | none | `make challenge-3` |
| [R4](R4_scd2.md) Master data history | M3 | A dbt snapshot (SCD type 2) and the current dimension | dbt snapshots, DuckDB, Postgres | 2–3 | `up-db up-lake` | `make challenge-4` |
| [R5](R5_lgbm_business.md) LightGBM and the business | M4 | A threshold chosen on validation, false alerts per 100 healthy days, warning ≥ 3 days ahead and the why of each alert; two policies compared with a block-bootstrap confidence interval | LightGBM, SHAP (`pred_contrib`), MLflow | 5–6 | `up-lake` | `make challenge-5` |
| [R6](R6_drift.md) Drift without fatigue | M4 | PSI per asset that catches a silent unit change without alerting on everything | NumPy, pandas | 3–4 | none | `make challenge-6` |
| [R7](R7_text2sql.md) Safe text-to-SQL | M6 | Natural-language questions → SQL validated with the query tree, a read-only database, a retry with the error | DuckDB, Ollama, guardrails | 4–5 | Ollama | `make challenge-7` |
| [R8](R8_legacy_code.md) Legacy code | M14 | Find the bugs in a report that “always worked”, regression tests, a postmortem and a coding agent you supervise | pandas, pytest | 4–5 | none | `make challenge-8` |
| [R9](R9_databricks.md) Take it to Databricks | M3, M14 | A mapping table, what doesn't carry over, costs, a migration plan and a recommendation | Databricks (Free Edition optional) | 3–4 | none | `make challenge-9` |
| [R11](R11_model_gateway.md) One gateway for every model | M6 | Small-first routing, per-team budgets and rate limits, fallback, isolated exact caching and streaming | LiteLLM, Postgres, Valkey | 5–7 | Docker Compose | `make challenge-11` |
| [R14](R14_seal_vision.md) See the defect at the edge | M17 | Train and quantize a seal inspector, measure shifts and review, verify packages and roll back offline | PyTorch, ONNX Runtime, Docker Compose | 5–7 | none (one-shot container) | `make challenge-14` |
| [R15](R15_architecture.md) The architecture on one table | M14 | Requirements linked to C4 and tests, three options, a cost model and a decision meeting | Python, Mermaid, Node.js | 5–7 | none | `make challenge-15` |

`make challenges` runs all challenge checks. They are optional and separate from `make check` and `make progress`.
`make challenges` runs the main challenge checks. R5 part 3 is optional and runs separately with `make challenge-5-bonus`. The challenges are not part of `make check` or `make progress`: they are optional.

For additional independent practice in industrial control, use this module.

| Module | What you build | Services | Check |
|---|---|---|---|
| [M20](../20_process_control.md) Control: from PID to MPC | System identification, PID, constrained MPC and supervisor fallback | none | `make check-20` |

## In what order
- Each challenge comes **after** its module (R1 after 2, R2–R4 after 3, R5–R6 after 4, R7 after 6, R8 whenever you like, R9 at the end).
- The R2, R3, R5, R6 and R7 checks build their own input data (like the module 4 check): they don't depend on your earlier modules being perfect.
  R1 uses your module 2 consumer and R4 your module 3 dbt project, because they extend them.
- Do R12 after 16 and R13 after 17. Both checks use their own inputs and run without any model weights.
- By role (see [`../role_paths.md`](../role_paths.md)): **data** R1 · R2 · R3 · R4 · R8 · R9 · **ML/AI** R5 · R6 · R7 · R8 · **backend/platform** R1 · R7 · R8.
- Each challenge comes **after** its module (R1 after 2, R2–R4 after 3, R5–R6 after 4, R7 and R11 after 6, R8 and R15 after 14, R14 after 17, R9 at the end).
- The R2, R3, R5, R6, R7 and R14 checks build their own input data (like the module 4 check): they don't depend on your earlier modules being perfect.
  R1 uses your module 2 consumer, R4 your module 3 dbt project, and R11 your module 6 RAG entry point.
- By role (see [`../role_paths.md`](../role_paths.md)): **data** R1 · R2 · R3 · R4 · R8 · R9 · **ML/AI** R5 · R6 · R7 · R11 · R8 · **backend/platform** R1 · R7 · R11 · R8 · **edge** R14 · **solutions architecture** R15.

For PLC data, MQTT replay and a historian, see [module 19](../19_plant_floor.md) in the main path.

## Related module

| Module | After | What you practice |
|---|---|---|
| [21 — Durable agents](../21_durable_agents.md) | M1 and M15 | Continue from R7's bounded model calls to a draft that waits for human approval and survives worker restarts. |
| [R12](R12_preferences.md) Teach preferences, then prove it | M16 | Audit preferences, compare base, SFT and DPO, and make a release call with paired uncertainty and regression checks | PyTorch, TRL, PEFT | 5–7 | none | `make challenge-12` |
| [R13](R13_many_processes.md) Serve many, train across processes | M17 | Measure batching, slots and prefix reuse against an SLO, then resume a CPU DDP job after losing a rank | llama.cpp, httpx, PyTorch, Gloo | 6–8 | llama-server for measurements | `make challenge-13` |

## How to work
Challenges use the same three modes as modules: **solo**, **guided** (default) and **walkthrough**.
See [learning modes](../modes.md); set a challenge with `/mode R3 walkthrough`.

Same as the modules: read *Why this challenge exists*, build, `make challenge-N`, `/review` with Claude Code and answer the comprehension questions in your own words.
`/hint` and `/why` also work with the challenges (for example `/hint R5`).
The `solution` branch has a reference solution for each challenge; open it only after you finish.
