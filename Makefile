# Exercise shortcuts. Requires uv and Docker Desktop (recommended: 12 GB of memory in Settings → Resources).
UV ?= uv
include platform.env
export
export PYTHONPATH := $(CURDIR)
DC = docker compose
LLM_DC = $(DC) -f compose.yaml $(if $(wildcard gateway/compose.gateway.yaml),-f gateway/compose.gateway.yaml) --profile llm-gateway

LOCAL_ML_RUN = $(DC) --profile local-ml run --rm --user "$$(id -u):$$(id -g)" local-ml
NOTIFY_AFTER = platform/tools/notify_after.sh
LEARNING = $(UV) run python platform/tools/learning.py
GIT_WORK = $(UV) run python platform/tools/git_work.py
CHECK_RUN = $(UV) run python platform/tools/check_run.py
DEPTH ?= complete
INCIDENT = $(UV) run python platform/tools/incident.py
shell_quote = '$(subst ','"'"',$(1))'
.PHONY: help setup fix-venv up-db up-vector up-stream up-lake up-auth up-obs up-cloud up-git down ps kind-up kind-down gitops-up gitops-push history topics sim spark progress progress-all mode modes next status learned note tokens check bonus challenges challenge-% sim-v2 contract kyverno-up rollouts-up doctor migrate consumer dbt train dagster ingest evals api gateway web up-plt02 plt02-cmms plt02-sync plt02-mcp site-up site-down llm-data llm-train llm-eval edge-setup edge-export edge-serve edge-loadtest rollout

help:  ## Show this help
	@grep -E '^[a-zA-Z0-9_%-]+:.*?## ' Makefile | awk 'BEGIN {FS = ":.*?## "}; {printf "  \033[36m%-14s\033[0m %s\n", $$1, $$2}'

setup:  ## Install Python dependencies (uv)
	$(UV) sync
	-chflags -R nohidden .venv

fix-venv:  ## macOS: fixes "No module named ..." after a uv sync
	chflags -R nohidden .venv

# ------------------------------------------------------------------ platform (by profile)
up-db:  ## Postgres+pgvector and Valkey (Redis)
	$(DC) --profile db up -d --wait postgres valkey
up-vector:  ## Qdrant (vector store comparison, module 6)
	$(DC) --profile vector up -d --wait qdrant
up-stream:  ## Redpanda (Kafka) + web console on :8088
	$(DC) --profile stream up -d --wait redpanda redpanda-console
up-lake:  ## SeaweedFS (S3), Iceberg catalog and MLflow on :5001
	$(DC) --profile lake up -d --wait postgres seaweedfs iceberg-rest
	$(DC) --profile lake up s3-init
	$(DC) --profile lake up -d --build --wait mlflow
up-auth:  ## Keycloak (:8089) and OpenBao (:8200)
	$(DC) --profile auth up -d --wait keycloak openbao
up-obs:  ## OpenTelemetry Collector, Prometheus :9090, Grafana :3030, Loki, Tempo
	$(DC) --profile obs up -d --wait
up-cloud:  ## Floci: local AWS on :4566
	$(DC) --profile cloud up -d --wait floci
kind-up:  ## Local Kubernetes cluster (kind) named “plant”
	kind create cluster --config platform/kind-config.yaml || true
kind-down:  ## Delete the kind cluster
	kind delete cluster --name plant
gitops-up:  ## Argo CD (core) on kind + plant-deploy repo on Forgejo (requires kind-up and up-git)
	bash platform/tools/gitops_up.sh
gitops-push:  ## Publish deploy/k8s to the GitOps repo
	bash platform/tools/gitops_push.sh
kyverno-up:  ## Module 13: Kyverno (admission policies) on the kind cluster
	bash checks/m13_fixtures/kyverno_up.sh kind-plant
rollouts-up:  ## Module 13: Argo Rollouts (canary releases) on the kind cluster
	bash checks/m13_fixtures/rollouts_up.sh kind-plant
up-plt02:  ## Module 15: the mock legacy CMMS of PLT02 in Docker on :8702 (or `make plt02-cmms` without Docker)
	$(DC) --profile plt02 up -d --build --wait plt02-cmms
up-git:  ## Forgejo (local Git for GitOps) on :3002
	$(DC) --profile git up -d --wait forgejo
.PHONY: up-llm-gateway down-llm-gateway
up-llm-gateway:  ## R11: start the LiteLLM proxy on :4040 and its private database and cache
	@test -f gateway/config.yaml || { echo 'Write gateway/config.yaml first (see guide/challenges/R11_model_gateway.md).' >&2; exit 2; }
	@test -n "$$LITELLM_MASTER_KEY" && test -n "$$LITELLM_SALT_KEY" && test -n "$$R11_DB_PASSWORD" || { echo 'Set LITELLM_MASTER_KEY, LITELLM_SALT_KEY and R11_DB_PASSWORD first.' >&2; exit 2; }
	$(LLM_DC) up -d --wait llm-proxy
down-llm-gateway:  ## R11: remove the gateway containers (keeps the keys and spend data)
	$(LLM_DC) rm --stop --force llm-proxy llm-db llm-cache

.PHONY: up-ot ot-up ot-down check-19
OT_PKI_DIR ?= ./.ot/pki
OT_UV = $(UV) run --only-group ot --only-group dev
OT_COMPOSE = $(DC) --profile ot -f compose.yaml -f deploy/ot/compose.yaml

up-ot:  ## Module 19: provision the lab certificates and start the PLC, broker and TimescaleDB
	$(OT_UV) python platform/ot/pki.py init "$(OT_PKI_DIR)"
	$(DC) --profile ot up -d --build --wait ot-plc ot-broker ot-db

ot-up: up-ot  ## Module 19: also start your gateway and historian
	$(OT_COMPOSE) up -d --build --wait ot-gateway ot-historian

ot-down:  ## Module 19: stop the OT lab, preserving databases and queues
	$(if $(wildcard deploy/ot/compose.yaml),$(OT_COMPOSE),$(DC) --profile ot) stop ot-plc ot-broker ot-db $(if $(wildcard deploy/ot/compose.yaml),ot-gateway ot-historian)

.PHONY: up-temporal temporal-setup temporal-fixture
up-temporal:  ## Module 21: Temporal development server on :7233 and UI on :8233
	$(DC) --profile temporal up -d --wait temporal
temporal-setup:  ## Module 21: install the pinned Temporal CLI for offline checks
	$(UV) run python platform/temporal/setup.py
temporal-fixture:  ## Module 21: local demo CMMS and scripted chat on :8721
	$(UV) run python platform/temporal/fixtures.py
down:  ## Stop everything (keeps the data in the volumes)
	$(DC) --profile all --profile tools --profile llm-gateway --profile temporal down --remove-orphans
ps:  ## What is running
	$(DC) --profile all --profile llm-gateway --profile temporal ps

# ------------------------------------------------------------------ starting data
history:  ## Generate 90 days of history (Parquet) in data/history
	$(UV) run python platform/tools/make_history.py
topics:  ## Create the raw topic plant.readings.raw
	$(DC) --profile stream exec redpanda rpk topic create plant.readings.raw -p 3 || true
sim:  ## Live simulator (accelerated): publishes readings to Kafka. Ctrl+C to stop
	$(DC) --profile tools run --rm --build sim live
spark:  ## Run a Spark job:  make spark JOB=pipelines/spark/my_job.py
	$(NOTIFY_AFTER) spark -- $(DC) --profile tools run --rm --build spark /jobs/$(notdir $(JOB))

# ------------------------------------------------------------------ checks
progress:  ## Summary of green modules (make progress-all includes the slow ones)
	$(UV) run python platform/tools/progress.py
mode:  ## Set a learning mode: make mode N=5 MODE=solo (N=all sets the default)
	@test -n "$(N)" && test -n "$(MODE)" || { echo "Error: N and MODE are required. Use make mode N=5 MODE=solo" >&2; exit 2; }
	$(UV) run python platform/tools/modes.py set "$(N)" "$(MODE)"
modes:  ## Show the learning mode for every module and challenge
	$(UV) run python platform/tools/modes.py show
.PHONY: agents-md preflight gaps clear-failures path work-branch save borrow selftest incident incident-check incident-reset capstone capstone-check

.PHONY: redteam-target redteam-models
redteam-target:  ## R10: serve a target over HTTP on 127.0.0.1:8765 (TARGET=practice_target, or your genai.redteam.assistant)
	$(UV) run python platform/redteam/target_shell.py --target $(or $(TARGET),practice_target) --port $(or $(PORT),8765)
redteam-models:  ## R10: write harmless trap model files to /tmp/r10-models (never load them)
	$(UV) run python platform/redteam/trap_model_files.py /tmp/r10-models /tmp/r10-models.marker
.PHONY: agents-md path work-branch save borrow selftest incident incident-check incident-reset capstone capstone-check
agents-md:  ## Regenerate AGENTS.md and the OpenCode mentor commands
	$(UV) run python platform/tools/agents_md.py
preflight:  ## Check this machine (make preflight N=7 limits it to one module)
	python3 platform/tools/preflight.py -- $(call shell_quote,$(N))
gaps:  ## See what is left for a role: make gaps ROLE=industrial-ai
	$(UV) run python platform/tools/gaps.py -- $(call shell_quote,$(ROLE))
clear-failures:  ## Clear local failed-test counts (N=6 for one module, default all)
	$(LEARNING) clear-failures -- $(call shell_quote,$(or $(N),all))
path:  ## List roles or choose a path: make path ROLE=data-engineer
	$(LEARNING) path -- $(call shell_quote,$(ROLE))
work-branch:  ## Use a personal work branch: make work-branch NAME=my-work
	$(GIT_WORK) work-branch -- $(call shell_quote,$(NAME))
save:  ## Save verified work to a local tag: make save N=7
	$(GIT_WORK) save --force=$(call shell_quote,$(FORCE)) -- $(call shell_quote,$(N))
borrow:  ## Borrow files from a saved module: make borrow N=7
	$(GIT_WORK) borrow -- $(call shell_quote,$(N))
selftest:  ## Run the repository tools' self-tests (incident spoilers in source)
	$(UV) run pytest platform/tools/tests
incident:  ## Start an optional incident: make incident N=0
	$(INCIDENT) start -- $(call shell_quote,$(N))
incident-check:  ## Check an incident repair and note: make incident-check N=0
	$(INCIDENT) check -- $(call shell_quote,$(N))
incident-reset:  ## Reset the sandbox: make incident-reset N=0
	$(INCIDENT) reset -- $(call shell_quote,$(N))
capstone:  ## Area capstone: make capstone AREA=data (no AREA lists them)
	$(UV) run python platform/tools/capstone.py $(if $(AREA),start $(call shell_quote,$(AREA)),list)
capstone-check:  ## Check a capstone handoff: make capstone-check AREA=data (RUN=1 also runs its evidence commands)
	$(UV) run python platform/tools/capstone.py check $(call shell_quote,$(AREA)) $(if $(RUN),--run)
next:  ## Suggest the next learning step
	$(LEARNING) next
status:  ## Show progress for an exercise (make status N=5)
	$(LEARNING) show -- $(call shell_quote,$(N))
learned:  ## Mark questions or Your turn complete (make learned N=5 WHAT=questions)
	$(LEARNING) done -- $(call shell_quote,$(N)) $(call shell_quote,$(WHAT))
note:  ## Add a note to an exercise (make note N=5 TEXT="...")
	$(LEARNING) note -- $(call shell_quote,$(N)) $(call shell_quote,$(value TEXT))
tokens:  ## Show Claude Code token usage per exercise
	$(LEARNING) tokens
progress-all:
	$(NOTIFY_AFTER) progress-all -- $(UV) run --group ot python platform/tools/progress.py --all
check-19:  ## Module 19: check an isolated copy of your OT lab
	$(NOTIFY_AFTER) check-19 -- $(OT_UV) pytest checks/test_m19_plant_floor.py; \
	rc=$$?; $(OT_UV) python platform/tools/learning.py record-check 19 $$( [ $$rc -eq 0 ] && echo pass || echo fail ) >/dev/null 2>&1; exit $$rc

check-%:  ## Check one module: make check-3 (DEPTH=essential where offered)
	$(NOTIFY_AFTER) $(call shell_quote,check-$*) -- $(UV) run $(if $(filter 20,$*),--group control) python platform/tools/check_run.py --depth=$(call shell_quote,$(DEPTH)) -- $(call shell_quote,$*)
check:  ## All checks (modules you haven't built yet fail with a clear message)
	$(UV) run --group ot --group control python platform/tools/check_run.py all --depth=$(call shell_quote,$(DEPTH))
bonus:  ## Optional extra exercises
	$(UV) run pytest checks -m bonus
.PHONY: challenge-5-bonus challenge-14 challenge-14-native architecture-tools challenge-15
challenge-5-bonus:  ## Challenge R5 part 3: compare XGBoost, LightGBM and a baseline (optional)
	$(UV) run --frozen --isolated --only-group dev --only-group boost pytest checks/test_r05_boost_bonus.py -m bonus -s
challenge-14:  ## Challenge R14: run the offline CPU vision check in Docker
	$(DC) --profile vision run --rm --build -T seal-vision; \
	rc=$$?; $(UV) run --no-project python platform/tools/learning.py record-check R14 $$( [ $$rc -eq 0 ] && echo pass || echo fail ) >/dev/null 2>&1; exit $$rc
challenge-14-native:  ## Challenge R14: run with host PyTorch and ONNX Runtime wheels
	$(UV) run --frozen --group vision pytest checks/test_r14_seal_vision.py -m challenge -s
architecture-tools:  ## Challenge R15: install the pinned Mermaid parser (Node.js 22+)
	npm ci --prefix platform/architecture --ignore-scripts --no-audit --no-fund
challenge-15:  ## Challenge R15: check the architecture dossier locally
	$(UV) run --frozen --isolated --only-group dev pytest checks/test_r15_architecture.py -m challenge -s; \
	rc=$$?; $(UV) run --no-project python platform/tools/learning.py record-check R15 $$( [ $$rc -eq 0 ] && echo pass || echo fail ) >/dev/null 2>&1; exit $$rc
challenge-%:  ## Check one industry challenge: make challenge-3  (guide/challenges/)
	$(NOTIFY_AFTER) $(call shell_quote,challenge-$*) -- $(CHECK_RUN) -- $(call shell_quote,R$*)
challenges:  ## All industry challenges
	rc=0; $(UV) run pytest $(filter-out checks/test_r14_seal_vision.py checks/test_r15_architecture.py,$(wildcard checks/test_r*.py)) -m challenge || rc=1; \
	$(MAKE) challenge-14 || rc=1; $(MAKE) challenge-15 || rc=1; exit $$rc
.PHONY: local-ml-build challenge-12-cpu challenge-13-cpu
local-ml-build:  ## Build the CPU fallback for challenges R12 and R13
	$(DC) --profile local-ml build local-ml
challenge-12-cpu:  ## Check R12 in the CPU fallback container
	$(LOCAL_ML_RUN) python -m pytest checks/test_r12_preferences.py -m challenge -s
challenge-13-cpu:  ## Check R13 in the CPU fallback container
	$(LOCAL_ML_RUN) python -m pytest checks/test_r13_many_processes.py -m challenge -s

	$(CHECK_RUN) challenges
sim-v2:  ## Challenge 1: burst from the new gateway (v1+v2 mixed) on plant.readings.raw
	$(UV) run python checks/vendor_v2.py --n 3000
contract:  ## Challenge 1: register the raw topic's data contract (idempotent; the registry is empty after every `make down`)
	$(UV) run python -m pipelines.stream.contract

# ------------------------------------------------------------------ shortcuts for your services and pipelines
doctor:  ## Environment diagnosis (module 0)
	bash scripts/doctor.sh
migrate:  ## Apply your migrations and seeds to the local database
	$(UV) run python scripts/migrate.py && $(UV) run python scripts/seed.py
consumer:  ## Module 2: your Kafka consumer
	$(UV) run python -m pipelines.stream.consumer
dbt:  ## Module 3: dbt build (silver + gold)
	$(NOTIFY_AFTER) dbt -- $(UV) run dbt build --project-dir pipelines/dbt --profiles-dir pipelines/dbt
train:  ## Module 4: train and publish the risk
	$(NOTIFY_AFTER) train -- $(UV) run python -m ml.train
dagster:  ## Module 5: Dagster UI on http://localhost:3400
	$(UV) run dagster dev -m pipelines.dagster.definitions -p 3400
ingest:  ## Module 6: index the manuals in pgvector
	$(UV) run python -m genai.rag ingest
evals:  ## Module 6: assistant evaluations
	$(UV) run python -m genai.evals.run --min-hit3 0.8 --min-faithfulness 0.6
api:  ## Module 7: API on http://localhost:8000/docs (AUTH_DISABLED=1 for development)
	AUTH_DISABLED=$${AUTH_DISABLED:-1} $(UV) run uvicorn services.api.app.main:app --reload --port 8000
gateway:  ## Module 7: Node.js gateway on :8010
	cd services/gateway && npm run build && AUTH_DISABLED=$${AUTH_DISABLED:-1} npm start
web:  ## Module 9: Next.js on http://localhost:3300
	cd services/web && AUTH_DISABLED=$${AUTH_DISABLED:-1} npm run dev

# ------------------------------------------------------------------ Part 2: the second plant (modules 15-18)
plt02-cmms:  ## Module 15: the mock legacy CMMS of PLT02 on http://localhost:8702 (Ctrl+C to stop)
	$(UV) run python platform/plt02/cmms/server.py --port 8702
plt02-sync:  ## Module 15: run your PLT02 connector once
	CMMS_URL=http://localhost:8702 CMMS_API_KEY=ro-demo-key $(UV) run python -m connectors.plt02.sync
plt02-mcp:  ## Module 15: your read-only MCP server over the CMMS (stdio)
	CMMS_URL=http://localhost:8702 CMMS_API_KEY=ro-demo-key $(UV) run python -m connectors.plt02.mcp_server
site-up:  ## Module 15: the offline PLT02 site box (internal network, no egress)
	docker compose -f deploy/site/compose.site.yaml up -d --build
site-down:  ## Module 15: stop the site box (keeps its data)
	docker compose -f deploy/site/compose.site.yaml down
llm-data:  ## Module 16: train/dev files from the 300 labelled notes
	$(UV) run python -m ml.notes_llm.data
llm-train:  ## Module 16: LoRA fine-tune (mlx-lm on Apple Silicon, PEFT elsewhere; needs `uv sync --group llm`)
	$(NOTIFY_AFTER) llm-train -- $(UV) run python -m ml.notes_llm.train
llm-eval:  ## Module 16: score rules / few-shot / LoRA on your dev notes and log them to MLflow
	$(NOTIFY_AFTER) llm-eval -- sh -c 'for s in rules fewshot lora; do "$$@" run python -m ml.notes_llm.evaluate --system "$$s" || exit 1; done' sh $(UV)
edge-setup:  ## Module 17: pinned llama.cpp into .tools/llama.cpp
	bash platform/tools/llama_cpp_setup.sh
edge-export:  ## Module 17: adapter -> fused model -> GGUF f16 -> Q8_0 + Q4_K_M
	$(NOTIFY_AFTER) edge-export -- $(UV) run python -m services.edge.export
edge-serve:  ## Module 17: llama-server on :8090 (QUANT=Q4_K_M by default)
	bash services/edge/serve.sh
edge-loadtest:  ## Module 17: 20 technicians against the server:  make edge-loadtest QUANT=Q4_K_M
	$(NOTIFY_AFTER) edge-loadtest -- $(UV) run python -m services.edge.loadtest --label $${QUANT:-Q4_K_M} --quality
rollout:  ## Module 18: generate the staggered-rollout panel from data/rollout/design.json:  make rollout SEED=18
	$(UV) run python platform/sim/rollout.py panel --design data/rollout/design.json --seed $${SEED:-18} --out data/rollout/panel.csv

# ------------------------------------------------------------------ Process control (module 20)
.PHONY: control-steps control-demo control-sim-docker
control-steps:  ## Module 20: print the commissioning step-test CSV
	@$(UV) run --no-project --python 3.12 python platform/control/hydraulic_lab.py step-test
control-demo:  ## Module 20: compare your PID and MPC on the same replay
	@PYTHONPATH="platform/control:$(CURDIR)" OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 $(UV) run --group control python -m process_control.compare
control-sim-docker:  ## Module 20: run just the offline hydraulic fixture in Docker
	@$(DC) --profile control run --rm -T control-sim
