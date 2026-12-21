# Industrial capstone — Keep note triage working offline

**Estimate** 4–6 hours after setup and local model staging.

## The brief

> Voice note from Luis Ortega, PLT02 maintenance shift lead. “We're putting a small computer by the pump
> station. At handoff I want it to suggest how to file a technician's note. The uplink can be off all shift.
> If the box is busy or the model gives up, someone still has to file the note before they leave. We get
> half an hour at the next handoff to try it. Show me how to start it and how to get back to the paper form.”

## Scope and constraints

- In scope. Run a local model next to a simulated pump station. Accept one technician note and return a
  structured draft for human review. The simulated box has four CPU cores, 16 GB RAM and no GPU or
  internet. Exercise a short burst of requests and a server failure. The operator needs a bounded wait,
  an explicit unavailable state and a way to finish the task manually.
- Reuse the GGUF, `llama-server` and the note schema from module 17. With a saved module 17 snapshot,
  `make borrow N=17` restores code. Stage the binary and weights separately. If you lack the fine-tune,
  stage a small local instruction GGUF you are allowed to use before disconnecting. Use the same local
  test format with visible dev notes or a handful of synthetic notes you label yourself. Report any loss
  of quality with the fallback model. You can do the capstone without training an adapter or running a CMMS.
- Use CPU-only inference and document the host, thread count and any hardware limits you emulated. On
  macOS, Linux or WSL2, run the service and the client on the same host (inside WSL2 for Windows). Stage
  the runtime, weights and dependencies while connected, then cold start with internet disconnected and
  record how you verified the offline condition. Keep requests on loopback. Out of scope are writes to a
  maintenance system, control signals or physical hardware validation.

## Deliverables

- A local launch recipe and a manifest of the runtime, model, schema, CPU settings and files needed to
  restore the previous package. Describe the note input, draft output and unavailable response a client sees.
- A small evidence report with an offline cold start, one reviewed draft, latency and failures under a
  stated request burst, and one invalid or unavailable result. Include sample sizes and the quality you
  actually observed. State a bound on waiting time before you start the rehearsal.
- An operator runbook with the manual filing path, how to preserve the original note, when to restart or
  restore the previous version, and how to verify recovery before accepting drafts again. Index the runbook,
  measurements and a smoke-check command. Record the launch settings or timeout trade-off in `DECISION.md`.

## Demo it in 10 minutes

| Time | Show |
|---|---|
| 0–2 min | Show the staged files and bring up the service while offline. |
| 2–5 min | Submit a note, review the draft and show the measured burst on the CPU profile. |
| 5–8 min | Stop the model service during a request, show the bounded failure and follow the manual filing steps. |
| 8–10 min | Restart or restore the saved package and replay the smoke check. |

## Interview questions

1. Which files and dependencies did you need for an offline cold start? How did you rule out a cached answer?
2. What does a valid draft prove about the diagnosis? What still needs a technician's judgement?
3. What would the operator see if a queue exceeds the wait bound, and how do they find their original note?

## Scoring rubric

| Level | Evidence |
|---|---|
| 1 · Local | A named model and runtime produce a structured draft. The launch recipe records model and CPU settings. |
| 2 · Offline and measured | A disconnected cold start works, and a short burst has recorded latency, failures and sample size under the stated profile. Example drafts have been reviewed for correctness. |
| 3 · Ready for a shift handoff | A failure rehearsal shows a bounded wait, the original note available for manual filing, and verified service recovery from the runbook. The evidence distinguishes measured behaviour from assumptions about the target box. |

Use the highest level whose evidence you can show along with the previous levels.

## On your CV

> Ran a CPU-only note triage model offline in a local plant simulation. Measured response time under a
> simulated burst and rehearsed manual fallback and service recovery.

Name the machine you measured on. Reserve claims about field deployment for work you actually ran at a site.
