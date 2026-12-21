# Module 14 — Final integration: operating what you built

⏱ 3–4 h · Services: `make up-db up-stream up-auth up-cloud` · Check: `make check-14`
**Mode:** solo, guided or walkthrough — see [modes](modes.md) · set it with `/mode 14 <mode>`

## The request

> On-call handover ticket from Jenna, reliability lead. I need the weekend rota to take this over on Friday.
> The alert screen worked in yesterday's demo, but Chris says the cloud consumer saw nothing. We have one dry run
> before the handover and the people who built the services are back on feature work. Leave the next engineer
> enough evidence to decide whether the platform has recovered when something breaks.

1. What should we prove about an alert before we hand over?
2. Who can create an alert, and who needs to see it?
3. What should the next person have when the platform starts cold?

<details><summary>Jenna's ticket replies</summary>

Follow one alert from the API and Postgres through Kafka to the live gateway and through the notifier to SNS and
SQS. An engineer can create it. The operator can receive it but cannot create one. Test requests without a token
too. Write the startup, operating checks and recovery steps in the runbook. Put the reasons for the big design
choices in ADRs so the rota can find them after the handover.

</details>

## What you will build
What turns a set of services into a platform that **other people can operate**:
1. **`docs/runbook.md`**: the document for whoever is on call.
2. **`docs/adr/`**: ≥ 4 *Architecture Decision Records* that explain **why** you made the big decisions.
3. An **end-to-end test**: an alert is born in the API, goes through Kafka and arrives live in the browser and in the cloud (SNS → SQS).

## Why this module exists
The code is not the product: the product is the **system working and operable**. At 3 a.m. nobody remembers why you picked Iceberg; the ADR does. Nobody knows what to do when the Kafka lag grows; the
runbook does. And the services can each pass their tests separately and still **not work together** (a different topic name, a token with another audience): that is what the integration test is for.

## Concepts
- **Runbook**: a concrete operational guide: how to start, how to know it is healthy, **what to do for each common incident** (symptom → step-by-step diagnosis → fix), how to restore.
- **SLO**: a measurable reliability target (“99.5% of requests without a 5xx over 30 days”); without a number it can neither be missed nor measured.
- **ADR**: a short, immutable document: context, decision, consequences, alternatives. When the decision changes, another ADR is written that supersedes the previous one.
- **Integration / smoke test**: a real user scenario that crosses several services.

## The contract
- **`docs/runbook.md`** with sections *Overview* (with a **mermaid** diagram), *Startup*, *SLOs* (≥ 3 with a numeric target), *Incidents* (≥ 5 cases `### title`, each with “Symptom:” and concrete steps), *Restore*; it mentions the API, gateway, Kafka and Postgres.
- **`docs/adr/NNNN-title.md`** (≥ 4), each with *Context*, *Decision*, *Consequences* and *Alternatives*, longer than a few lines.
- The end-to-end test (the check runs it with your services): an **operator** can't create an alert (403); an **engineer** can (201) → it is stored in Postgres → it reaches the **SSE gateway** through Kafka (a client connected with the operator's token) in < 20 s → the **notifier** publishes it to SNS and it reaches SQS;
  and without a token, both the API and the gateway answer 401.

## Your task
1. Go through the whole platform **from cold**: `make down`, start what is needed, run the pipeline and the API. Write down every step that failed or wasn't documented — that is your startup runbook.
2. For each incident: **cause it** (stop Keycloak, fill the DLQ, stop the consumer) and write down what you see in Grafana, what you do and how long it takes you to recover. Write only what you checked.
3. Define 3–4 realistic SLOs with the exact metric that measures them (you already have `http_server_duration_milliseconds` in Prometheus).
4. Write 4 ADRs about the decisions a new teammate would question most (table format, event bus, the database for the gold layer, vector search, authentication…). Include the **real** alternatives you ruled out and why.
5. Run the full demo and follow the trace of one alert from start to finish in Grafana/Tempo.

## How you will know you are done
`make check-14` reviews the structure and quality of your documentation, and then **starts your API and your gateway with real authentication**, creates a queue and a topic in local AWS, runs your notifier and walks through the alert scenario end to end, including the denial cases.

## When it breaks

Run `make incident N=14`. In `.incidents/m14`, read `ticket.txt`, look through `captured/`, and run
`uv run python replay.py alerts.json`. Trace AL-4817 across the API, broker, router and inbox. The four clocks disagree,
so find a way to match records before making a timeline. Work out which other high alerts went missing in the
same capture. Repair the replay so the engineer receives each high alert once, with its original fields.

In `notes/incident_m14.md`, use **Impact**, **Timeline**, **Root cause**, **Fix**, and **Prevention**. In **Impact**,
include a line `Missing alerts: <total>` and a line `Missing IDs: <comma-separated IDs>`. Count AL-4817 in that
total. Name the failing hop and cite the handoff evidence in **Root cause**. From the repo root, run
`make incident-check N=14`. `make incident-reset N=14` rebuilds the sandbox and keeps your note.
The incident is optional and independent of module mastery.

## Deliver it

Use the [pull request template](../.github/pull_request_template.md) to explain what changed, why, the end-to-end
evidence, the rollout risk, and how the on-call engineer would roll back. In one of your ADRs, record the trade-off
behind an integration decision. A reviewer may ask which observation proves that the browser and the cloud consumer
saw the same alert.

## Local versus real

| Here | At work | What changes |
|---|---|---|
| Redpanda and Floci on one machine | A managed Kafka cluster and AWS SNS/SQS | Topic permissions and queue policies are deployed separately. A test must cross those boundaries. |
| Local tokens from Keycloak | A shared identity provider across environments | Test accounts need explicit role grants and token audiences for each environment. |
| An isolated test topic and queue | A staging path with separate consumers | A replay should keep its test traffic out of customer queues. |

## Your turn (walkthrough mode)
On your own, add a verification step to one incident in `docs/runbook.md` that proves recovery through both the API and the SSE gateway.
Run `curl -i http://localhost:8000/health` and `curl -i http://localhost:8010/healthz`, then rehearse your documented authenticated alert request with `curl -N` connected to `/events`.
Record the actual command and expected alert identifier in the incident: healthy processes alone do not prove delivery recovered.
Then re-run `make check-14`.

## Comprehension questions
1. Pick an incident from your runbook: in which Grafana panel do you see it first? Which alert warns you?
2. Which ADR would you rewrite if the data volume grew 100×? What is the first symptom that would warn you?
3. Of everything you built, what is the most fragile? How do you know (evidence, not intuition)?
4. If you could add **one** more automatic test, which one would prevent the most likely incident?
5. Which platform data should you not leave in a log, a trace or a panel? Where did you check?

## Hints
<details><summary>A good incident</summary>

“**Symptom:** alert `ApiHighErrorRate`. **Diagnosis:** 1) the “5xx errors” panel → which route? 2) the trace of a failed request in Tempo → which span fails? 3) if it is SQL: `pg_isready`. **Fix:** … **Verification:** the 5xx rate drops to 0 within 5 minutes.” Concrete, ordered, checkable.
</details>
<details><summary>A good ADR</summary>

It ends with “**This gets worse…**”. An ADR without costs isn't honest. And it links to the measurement that would show the decision stopped being a good one.
</details>

## Common traps
- A runbook that says “check the logs”.
- ADRs written months later, from memory, that justify instead of deciding.
- SLOs without a time window, or that can't be measured with what you have.
- Testing only isolated services.

## On a real job
Incident drills (*game days*), blameless *post-mortems*, error budgets that hold back deployments, on-call rotations and a service catalog (module 13) that every alert points to.

**Part 2 — the second plant.** The platform you just handed over is PLT01's. When you finish, the company buys **PLT02**: a legacy maintenance system, flaky internet and free-text
technician notes. Modules [15](15_second_plant_fde.md) (forward-deployed engineering), [16](16_llm_finetuning.md) (LoRA fine-tune), [17](17_edge_inference.md) (edge serving) and
[18](18_experiments.md) (prove a rollout worked) continue from here; your runbook and ADRs are the starting point for module 15's site runbook.

**When you finish**: write your retrospective in `notes/` and move on to the [industry challenges](challenges/README.md) on your path
(**R8**, legacy code, is the practice closest to your first month on a job).
