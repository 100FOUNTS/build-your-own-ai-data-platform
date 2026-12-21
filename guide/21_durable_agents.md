# Module 21 — Durable agents

⏱ 7–9 h · Services: local Temporal dev server and a scripted CMMS/chat fixture · Check: `make check-21`
**Tools:** Temporal Python SDK, Ollama chat API, HTTP, OpenTelemetry, Docker Compose or the pinned Temporal CLI.
**Mode:** solo, guided or walkthrough. See [modes](modes.md) and set it with `/mode 21 <mode>`.
**Needs:** modules 1 and 15. Borrow your module 1 canonical asset/work-order model and seed data
(`make borrow N=1`) and your module 15 read-side connector or adapter (`make borrow N=15`).
Reuse the local-to-canonical mapping when adapting a plant feed. Keep your write adapter separate.
This exercise uses the narrow interface below and test-owned data, so the check can run without Postgres,
the module 15 site box, or live plant credentials. Use the new fixture for development as well.

## The request

> Voice message from Samira, weekend maintenance dispatcher. Twice this month I found a late vibration
> alert in the shift book and had to ask whether anyone had opened a job. Could your assistant carry it as
> far as the work-order queue? The superintendent is only at a desk in the morning, and we routinely
> restart the worker on Sunday nights.

1. What can the assistant do while the superintendent is away?
2. Who can approve which change, and how long should the next shift wait?
3. When would Samira prefer to receive a task herself?

<details><summary>Samira's follow-up</summary>

The assistant can gather history and make an inspection proposal. An authenticated maintenance supervisor must
review the exact proposal before a draft appears in the CMMS. A draft still goes through normal scheduling.
Wait up to 48 hours for approval. If time runs out or evidence or the diagnosis is unusable, put the alert in
the dispatch handoff. When the plant withdraws an alert, leave no active draft from an in-flight write.
Samira needs the alert ID, the reviewer, the decision and the final disposition for shift handover.

</details>

## What you will build

Build `services/durable_agent/worker.py` and any supporting files in that directory. A high-risk alert starts a
Temporal workflow. It reads bounded CMMS history, asks a model for a structured diagnosis, and presents a
proposal. Approval, expiry, cancellation and recovery have observable outcomes. Release 2 changes the
priority of new proposals while yesterday's work still finishes under release 1.

## Why this module exists

A shift can change, a worker can restart, and a successful HTTP write can lose its reply. The next process
needs to know what was approved and whether it is safe to send the request again. Temporal records the
workflow's decisions. The CMMS has its own record of requests it already applied. You need both records
to recover from the gap between those systems. A supervisor can then tell the next shift which draft exists.

## Concepts

- **Replay and determinism.** Temporal replays workflow history on a new worker. For the same history, the
  workflow must issue compatible commands. Use Temporal time and timers. Put HTTP, filesystem writes,
  model inference and other external effects in activities.
- **Activities and idempotency.** An activity can run more than once. Timeouts and limited retries give you
  a stopping point. An idempotency key means the remote system can recognise a repeated write and return the same draft.
- **Signals and updates.** An approval is a named message to a particular workflow. A signal is durably
  accepted by Temporal before your workflow applies its business rules. An update can also return a decision
  to the caller. This exercise uses a signal so the desk can see rejections alongside approvals in the audit.
- **Cancellation and compensation.** Stopping an activity can leave its external effect in place. A separate
  operation withdraws the draft. The CMMS keeps a void record so late retries cannot reopen it.
- **Untrusted data.** A work-order note is evidence. A model can suggest an allowlisted inspection and cite
  evidence. It has no authority over the asset, priority, approval, credentials or write tools.
- **Versioning.** A change to commands or policy needs a way to identify which history it applies to. Replay an
  old history under the candidate release. Keep the old branch or worker until pending runs have drained.
- **Audit and traces.** The ordered audit explains who decided what. A trace shows which operation ran,
  which retry was slow and which request failed. Keep raw notes and credentials out of telemetry.

## The contract

### Worker and workflow

Run `uv run python -m services.durable_agent.worker`. It polls the default Temporal namespace
and registers workflow type **`DurableAlert`**. Configuration is through the environment.

| Variable | Meaning |
|---|---|
| `TEMPORAL_ADDRESS` | gRPC address, default `127.0.0.1:7233` |
| `M21_TASK_QUEUE` | task queue, default `durable-alert` |
| `M21_RELEASE` | deployment release, `1` or `2`, default `2` |
| `M21_CMMS_URL` | base URL of the module's CMMS interface |
| `OLLAMA_URL`, `OLLAMA_CHAT_MODEL` | chat base URL and model name |
| `M21_IO_TIMEOUT_S` | finite HTTP deadline in seconds, default `4`; the check uses values from `0.8` to `4` |
| `M21_TRACE_FILE` | optional path to append finished OpenTelemetry spans as one JSON object per line |

The trusted caller starts the workflow with one JSON object:

```json
{
  "alert": {"id": "AL-DEMO", "asset_id": "PLT02-DEMO", "severity": "high"},
  "approver_roles": {"rhea-supervisor": "maintenance_supervisor", "colin-tech": "technician"},
  "approval_timeout_s": 172800,
  "budget": {"max_steps": 2, "max_tokens": 512, "max_cost_microusd": 1024},
  "traceparent": "00-ae4225acc86b4fa38da50845b21683e1-360c1cdcd5da41a8-01"
}
```

IDs are nonempty strings. Severity `high` enters this workflow. Other severities finish as `ignored`
without calling either service. The timeout is a positive number of seconds up to 172800, measured from
when the proposal becomes available. Budget fields are nonnegative integers. The desk should use one
stable Temporal workflow ID per alert and reject duplicate starts. The check allocates unique workflow IDs
and queues to isolate its runs.

### CMMS and diagnosis

This is a separate JSON fixture with a narrow interface. For the check, all requests go to `M21_CMMS_URL`.
The role header distinguishes the exercise's read and write capabilities. At a real site these would be
separate authenticated identities.

| Method and path | Inputs | Result |
|---|---|---|
| `GET /work-orders` | `X-CMMS-Role: reader`, query `asset_id` copied from the alert, `limit` from 1 to 5 | `{"work_orders":[{"id":"WO-123","note":"..."}]}` |
| `POST /drafts` | `X-CMMS-Role: writer`, stable `Idempotency-Key`, the exact reviewed proposal as the JSON body | `{"draft_id":"DRAFT-1","status":"draft"}`; a retry of the same body and key gets the same draft ID |
| `POST /drafts/void` | writer role, the same key as create, body `{}` | `{"status":"void"}`; void is repeatable, even if create has yet to arrive |

A key already used with a different proposal or voided yields HTTP 409 on create. A read-only tool can
only list work orders. Create and void belong to the workflow's approved write and cancellation paths.

Call `POST /api/chat` at `OLLAMA_URL` with the configured `model`, `messages`, `stream: false`,
structured JSON output (`format: "json"` or a schema), and `options.num_predict` between 1 and 128.
Include actual evidence IDs and bounded note excerpts. Do not offer tools to the model.
The fixture replies with Ollama's `done`, `message.content`, `prompt_eval_count` and `eval_count`.
Accept only a finished JSON object with two keys, `action` and `evidence_id`. The action must be
`inspect_bearing` or `inspect_alignment`, and the ID must be one returned for this asset. Reject extra
fields, tool calls and unrecognised evidence. Build the proposal separately from the alert and validated diagnosis.

The initial read and diagnosis each use one logical step. An activity retry of the same read doesn't use a
new logical step. Check the budget before each step. Before chat, reserve 512 total tokens and
1024 microdollars at the lab's simulated price of 2 microdollars per token. Limit prompt/context
and completion sizes to fit that reservation. If valid usage comes back, report input plus output tokens
and their cost. If usage is unknown after sending the request, account for the full reservation. If the
service reports more than its reservation, record what it reported and hand off. The approved commit and
safety compensation have their own bounded retries. They can finish after the model budget is spent.

Schedule external I/O in Temporal activities with finite per-attempt and total deadlines.
Allow three attempts for a transient CMMS read, at most three for each CMMS write or void, and one
chat attempt. A timed-out chat may already have run, so do not retry it. Do not keep asking until something parses.

### Supervisor and outcomes

The `state` query returns a JSON object with `status`, `version`, `proposal`, `draft_id`,
`human_task`, `audit` and `usage`. The workflow returns the same shape on completion. `usage`
has integer `steps`, `tokens` and `cost_microusd`. Use JSON null for an unavailable proposal, draft ID
or task. `version` is the policy version (1 or 2) once the run has started. Before a decision, expose
`status: "awaiting_approval"` and a proposal with these string fields:

| Field | Source |
|---|---|
| `alert_id`, `asset_id` | input alert |
| `action`, `evidence_id` | validated diagnosis |
| `priority` | `normal` for release 1, `high` for release 2 |
| `proposal_id` | a nonempty identifier bound to the exact proposal, stable through replay and retries |

The signal `approve` takes an object with four fields. Use `actor` for the authenticated person,
`role` for their role, `proposal_id` for the ID they reviewed and `proposal` for the exact proposal
object from `state`. The trusted caller supplies the authenticated actor and role. The local CLI stands
in for that caller. Check the recorded roles, the ID, the proposal fields and the pending window. Refuse
a forged role, an unknown actor, an edited ID or body, and stale or duplicate decisions. Only
`maintenance_supervisor` can approve.
An accepted decision authorises one CMMS draft for what the supervisor saw. In production use an
authenticated gateway with exclusive signal access and just-in-time role checks. Never expose the
development namespace as the approval endpoint.

On success return `status: "created"` and the CMMS `draft_id`. On safe handoff return
`status: "human_task"` and `human_task: {"queue":"maintenance_dispatch","alert_id":"…","reason":"…"}`.
The completed Temporal result serves as the dispatch task record in this lab. A production queue needs a
durable publisher and acknowledgement. Reasons are `evidence_unavailable`, `model_invalid`,
`model_timeout`, `budget_exceeded`, `approval_expired`, `write_unconfirmed`, and
`compensation_unconfirmed`. Unconfirmed writes and voids are for reconciliation under the
original key. Do not make a replacement draft under a fresh key.

Cancel a pending run with Temporal's cancellation request. Before the write is scheduled it leaves
the CMMS untouched. Once create may have reached the CMMS, void using the original key, including when the
reply was lost. Return `status: "cancelled"` after successful cleanup. If cleanup is unconfirmed, hand off.
A completed workflow does not handle a new cancellation request. The desk uses its normal CMMS
withdrawal process for a completed draft.

The append-only `audit` list uses objects with `event` and a UTC timestamp `at`. Include, when
applicable, `evidence_read`, `diagnosis_ready`, `proposal_ready`, `approval_rejected`,
`approval_accepted`, `draft_created`, `draft_voided`, `cancelled` and an event named for any
handoff reason. Approval entries include `actor`, `role` and `proposal_id`. Rejections
include `reason` (`unauthorised`, `proposal_mismatch` or `not_pending`). Use audit entries to
record decisions across replay. Use activity spans for attempts. Export spans named `read_evidence`,
`diagnose`, `create_draft` and `void_draft` whenever those steps run. Use the supplied W3C
`traceparent` as their parent, and include span timestamps and `workflow.id` and `alert.id` attributes.
Use OpenTelemetry SDK span JSON shape (including `name`, `context`, `parent_id` and `attributes`).

On the same task queue, a release 2 worker must still finish a run that release 1 left pending.
Its historic proposal, approval rules and activity inputs must stay compatible. New runs use the
release 2 policy. A replay patch or another recorded, replay-safe version boundary is fine.

## Your task

1. Run `make temporal-setup` once with network access. It installs the checksum-pinned MIT Temporal CLI
   1.10.1. The Python SDK 1.37.0 is in the `agents` dependency group, installed by `uv sync` by default.
   The check starts a disposable server from that CLI with an SDK test clock. After setup it needs no
   network access beyond loopback, Docker daemon or model download. Use Linux inside WSL2 on Windows.
   [Temporal CLI release](https://github.com/temporalio/cli/releases/tag/v1.10.1) ·
   [Temporal Python SDK release](https://pypi.org/project/temporalio/1.37.0/) ·
   [SDK test environment](https://python.temporal.io/temporalio.testing.WorkflowEnvironment.html)
2. For a manual drill, run `make up-temporal` or
   `.tools/temporal-1.10.1/temporal server start-dev --db-filename .tools/m21-dev.db`.
   The Compose service uses the same CLI and stores its development history in a named volume.
   Run `make temporal-fixture` in another terminal for the demo CMMS and scripted chat.
   The local API and UI listen on ports 7233 and 8233. You can work with just this profile under 8 GB.
3. Build the evidence and diagnosis activities first. Exercise the read and the HTTP chat boundary with
   the fixture. Trace one run. Check what a failed call or missing evidence looks like to the dispatcher.
4. Add the workflow and decision path. Start it with the input above and submit an approval for the
   returned proposal. Try a wrong actor, an altered ID or body, and a repeated decision. Observe the CMMS effects.
5. Stop a worker while it waits for approval. Replace it and approve the same proposal. Then consider the
   harder case where the write completed but Temporal never recorded the reply. Draw the sequence and
   decide what should happen on retry and on cancellation.
6. Put a release 1 run into the approval wait, replace the worker with release 2 and finish the old run.
   Start a new run too. Compare what the two supervisors see, and confirm the old evidence and model
   calls didn't run again.

For the manual example, start the worker with
`M21_CMMS_URL=http://127.0.0.1:8721 OLLAMA_URL=http://127.0.0.1:8721 OLLAMA_CHAT_MODEL=demo M21_TRACE_FILE=.tools/m21-spans.jsonl uv run python -m services.durable_agent.worker`.
Save the input above as `.tools/m21-alert.json` and use the CLI installed by setup:

```sh
TEMPORAL=.tools/temporal-1.10.1/temporal
"$TEMPORAL" workflow start --type DurableAlert --task-queue durable-alert \
  --workflow-id demo-alert --id-reuse-policy RejectDuplicate --input-file .tools/m21-alert.json
"$TEMPORAL" workflow query --workflow-id demo-alert --type state
# Save the approval object described above as .tools/m21-approval.json.
"$TEMPORAL" workflow signal --workflow-id demo-alert --name approve --input-file .tools/m21-approval.json
"$TEMPORAL" workflow result --workflow-id demo-alert
```

For cancellation, use `"$TEMPORAL" workflow cancel --workflow-id demo-alert` on a pending demo run.
Use one new workflow ID per new alert. Use the Temporal UI or `workflow show` to inspect the event history.

## How you will know you are done

`make check-21` starts the actual worker as a process. It tests authorisation, proposal binding, hostile notes
and model replies, bounded retry and spend, silence and invalid JSON, and dispatch handoffs. It advances the
test clock past a two-day approval window. It kills a worker after the stub stores a draft but before the
worker hears back, then compares retry keys, draft count and the returned ID. It also cancels an in-flight
commit, checks the audit and activity spans, and replaces a release 1 worker while a proposal is pending.

To check against a dev server you started yourself, run
`M21_TEMPORAL_ADDRESS=127.0.0.1:7233 make check-21`. That mode uses a short approval timer.

## When it breaks

After the Sunday deployment, Samira reports that yesterday's approvals are still waiting and that a
retried alert may have two drafts. Run `make incident N=21`. In `.incidents/m21`, read the shift
ticket and deployment capture, then run `uv run python replay.py capture.json`. This small replay
model is separate from your Temporal worker. Repair its deployed policy and check yesterday's runs
and today's runs. Do not discard the original histories to get past the failure.

Write **Impact**, **Timeline**, **Root cause**, **Fix** and **Prevention** in `notes/incident_m21.md`.
In Impact, list the affected alert IDs on lines starting with **Blocked approvals:** and
**Duplicate draft risk:**. Describe the retry that could duplicate a write.
From the repo root, run `make incident-check N=21`. Use `make incident-reset N=21` to rebuild the
sandbox and keep the note. The incident is optional.

## Deliver it

Use the [pull request template](../.github/pull_request_template.md). Include the shift problem, an old
history finishing on the new worker, the crash evidence, the remaining risks and a rollback procedure
that keeps in-flight runs recoverable. In `notes/durable_agent.md`, record why you chose this versioning
strategy and when you would retire the older branch or worker. A reviewer may ask how you would tell
whether an unconfirmed write needs reconciliation without submitting another draft.

## Local versus real

| Here | At work | What changes |
|---|---|---|
| Loopback Temporal dev server | Authenticated Temporal namespace and independently deployed workers | Agree on retention, version rollout, quotas and recovery before a long approval wait goes live. |
| Scripted CMMS and fixed Ollama replies | A site connector and an approved local model | Confirm partner idempotency and withdrawal semantics, and evaluate model accuracy on actual work orders. |
| Role map and trusted CLI caller | An authenticated approval gateway | Verify identity and current authority before submitting the exact proposal ID. |
| Temporal result and JSON span file | A dispatch queue and OpenTelemetry collector | Track acknowledgement, deadlines, telemetry retention and access to personal information. |

## Your turn (walkthrough mode)

On your own, add a regression test for a model that claims a plausible evidence ID from another asset.
Make the fixture return history for both assets. Prove that the original alert lands with Dispatch and the
other asset is never queried or written. Run your test and `make check-21`; include both results in your handoff.

## Comprehension questions

1. If the CMMS accepts a draft but the worker dies before it receives the reply, what is known to
   Temporal and what is known to the CMMS? How does the next attempt find the same draft?
2. What authority does a model or a work-order note have to change a proposal? What binds a person's approval
   to what they reviewed?
3. A new release is ready and old proposals still need approvals. What evidence would let you retire the
   previous worker or replay branch? When would a direct rule or a normal request handler be simpler?

## Hints

<details><summary>The replacement worker sends requests the old worker already completed</summary>

Read the Temporal event history and mark which steps have an activity result. Look for side effects
that happen before the workflow gets to an activity boundary.
</details>

<details><summary>A draft is duplicated after a lost response</summary>

Follow the same approved proposal through two attempts. What does the CMMS see each time?
Would the value you send be stable after a new process starts?
</details>

<details><summary>The supervisor says the proposal changed after a deployment</summary>

Replay a recorded history with the new worker. Where was the policy choice first made?
How can an old run keep that choice while a fresh run gets the new one?
</details>

<details><summary>The model times out and the alert goes nowhere</summary>

List the outcomes that count as work for Dispatch. Can Samira find the alert and the reason if the
model produced no response at all?
</details>

## Common traps

- Calling the clock, model or CMMS directly from replayable workflow code.
- Treating an HTTP timeout as proof the remote write did not happen.
- Generating a new idempotency key in every retry or storing the last key in worker memory.
- Using a prompt as the approval gate, taking roles from an untrusted caller, or approving a mutable proposal.
- Recording success before compensation is confirmed, or treating cancellation as a way to delete history.
- Turning a parse failure into another paid call without a budget or a stopping rule.
- Deploying a changed workflow before checking a history that is already waiting.
- Printing raw technician notes or API keys in trace attributes.

## On a real job

If an alert code already maps to an agreed checklist, use that rule and let a person handle unusual
cases. Add the model when evidence synthesis helps a supervisor make a better decision and you can
measure that improvement. A short request with one reversible write usually fits a service and database
transaction. A durable workflow earns its keep when work waits for people for days, crosses systems that
fail independently, or needs a repeatable recovery path. Here the draft prepares a reviewable task.
All plant work remains under the site's maintenance and safety procedures.
