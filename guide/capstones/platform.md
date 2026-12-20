# Platform capstone — Make an inherited API safe to hand over

**Estimate** 4–6 hours after setup.

## The brief

> Handoff note from Owen Bell, the PLT01 on-call lead. “The API team says the deployment is healthy.
> Dispatch says requests sometimes fail after a release. The person who wrote the service is working on
> another site this week. I have one maintenance window. Give me a release I can check from the user's
> side and a rollback I can do without editing application code.”

## Scope and constraints

- In scope. Package or deploy one inherited service, put a security boundary around it, measure one
  user-facing success signal, and demonstrate a failed release and recovery. Define the signal, threshold
  and time window before the rehearsal. Document who can reach the service and who can change a release.
- Use a local container or kind. Start from your area work in modules 8, 10, 12 or 13. If you have no
  service from another area, use the existing `checks/m13_fixtures/stub_api/` as the handed-over API.
  Its image builds with `MODE=good` or `MODE=bad`. Both answer `/health`. Use `/openapi.json` as the
  consumer request when rehearsing a release. Keep the inherited source intact and work on the packaging,
  deployment, access and monitoring around it.
- Keep the endpoint local and limit runtime privileges. Show a control with observable evidence, such as
  a non-root process or a write denied by a read-only filesystem, and show how you limited endpoint access.
  Out of scope. Cloud provisioning, a full observability stack and changes to business logic.

## Deliverables

- Versioned container or deployment configuration, working and failing release identifiers, and a short
  note on access and runtime privileges with proof of the control you exercised.
- A check or alert driven by a consumer request, with captured output for normal, failing and recovered
  service. Include the window and the timestamps that show how long detection and recovery took locally.
- A runbook with a start, alert triage, rollback and recovery check. Add a demo script and a decision
  record explaining which release gate you picked. Index the runbook, release evidence and check command.

## Demo it in 10 minutes

| Time | Show |
|---|---|
| 0–2 min | Identify the inherited service, previous release and boundary around it. |
| 2–5 min | Show a normal consumer request and verify the runtime control. Introduce the failing release. |
| 5–8 min | Compare `/health` with the consumer check, observe the alert and follow the runbook to roll back. |
| 8–10 min | Show the restored requests and explain what the local rehearsal leaves to verify on call. |

## Interview questions

1. What can pass a readiness probe and still break the user's request?
2. Which privilege or access rule did you remove, and how did you prove the service still worked?
3. How would you decide that rollback is riskier than fixing forward if the release also changed a database?

## Scoring rubric

| Level | Evidence |
|---|---|
| 1 · Deployable | Another person can start the inherited service from versioned configuration and repeat a consumer request. |
| 2 · Operable and bounded | Evidence shows the security control in effect and a consumer check distinguishes healthy from faulty releases even while readiness passes. |
| 3 · Ready for handoff | The runbook names the rollback version and leads to a successful recovery check. Timestamps show detection and recovery, and the handoff explains which service failures the signal would miss. |

Use the highest level whose evidence you can show along with the previous levels.

## On your CV

> Operated an inherited API in a local plant simulation using containers. Restricted its runtime privileges,
> added a user-facing release check and verified rollback during a failed release rehearsal.

Use the actual runtime and control from your demo. If you report recovery time, call it a local rehearsal measurement.
