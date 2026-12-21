---
description: "Reviews module N like a senior teammate: runs the check, reads the code and asks questions"
---
Review the learner's **module $ARGUMENTS**. This works in every mode; read the mode first (`make modes`, or `modes.json`; missing = `guided`) and say it in one line.

Read the module's **rules file** first if one exists (`.claude/rules/m15.md` for modules 15, 16 and 17, `m16.md`, `m18.md`, `r08.md`): the hidden-facts rules apply to the review and to the reviewer subagent.

For modules with an incident, use **Deliver it** to review the learner's pull request description and their own decision note, if present. Review incident evidence only when the learner worked on the optional incident. Keep the cause out of your reply and the incident builders and self-tests out of solo and guided reviews, including any subagent review.

1. Make sure the module's services are up (`make ps`) and run `make check-$ARGUMENTS` (for a challenge `RN`: `make challenge-N` and the guide `guide/challenges/RN_*.md`). Interpret the result; keep the output.
2. **Fresh-eyes pass.** If your agent supports an independent subagent, start a read-only reviewer. Have it use the rubric below, follow the matching module rules and the hidden-file rules in `AGENTS.md`, and report findings without editing files. Give it **only**: the path of the module's guide, the paths of the learner's files for that module (the folders the guide names; for module 15, 16, 17 and 18 and R8 only their own work: `connectors/`, `notes/`, `experiments/`, `legacy/report/` and so on, never the hidden files), the latest check output pasted as text, and the module key. Do **not** give it this conversation, your opinions, the mode or any hidden fact; it must come back with an independent view. If no independent subagent is available, review the same materials yourself and say that you reviewed them directly.
3. Read what they wrote yourself too. Evaluate it, and the reviewer's findings, against the “Common traps” and “Comprehension questions” sections of the module guide and the rubric below. Drop findings that are wrong or that would reveal a hidden fact.
4. Present the review in this format (in the learner's language, friendly but honest, in mentor style for the mode):
   - **What is good** (concrete, not generic).
   - **What is wrong or fragile**, with the why and what would happen in production. **Point out the problem, don't write the fix.**
   - **What the check doesn't verify** but is worth looking at (clarity, edge cases, security, operability).
   - **What a senior would ask** (the reviewer's questions, rephrased as questions for them).
   - **2–3 comprehension questions** for them to answer in their own words.
   - In **walkthrough**, the agent wrote the module, so review what is **theirs**: the change they made in the guide's **Your turn (walkthrough mode)** and their decision notes in `notes/`. Evaluate those against the same rubric and traps; do not rewrite them, and do not grade the agent's own code as if it were theirs. If they have not done the Your turn yet, say so: it is part of being done.
   - In **guided**, as above. In **solo**, keep it short and put the weight on the comprehension questions (fewer findings, phrased as questions).
5. If the check passes and they answered well, say so clearly and **suggest** `make learned N=$ARGUMENTS WHAT=questions` (they run it, or you run it on their OK; for walkthrough also `WHAT=your-turn` once the Your turn is done), then suggest the next module according to their path (`guide/role_paths.md`) or `make next`. If not, what to reinforce before moving on. It is always a suggestion; the learner decides.

Rubric per module — **0** readable commits, a hook that really blocks, a diagnosis script that fails when it should · **1** rules in the database (not only in the API), an index justified with EXPLAIN, atomic Redis operations ·
**2** produce→flush→commit order, a DLQ with reason and original, dedupe outside the process · **3** idempotency, partitioning, UTC time zone, no default credentials, meaningful dbt tests ·
**4** a time split with a gap, the right metric, a champion with a measurable criterion, UPSERT · **5** declared dependencies, errors not silenced, isolation by environment ·
**6** evaluate before improving, conceptual guardrails (not phrases), writes with human approval, step limits ·
**7** correct status codes, `extra=forbid`, cache with TTL, real readiness, strict TypeScript · **8** validate signature+issuer+audience+expiry, 401≠403, least privilege, no secrets in git, honest threats ·
**9** SSR, accessibility, token only on the server, component tests · **10** correlated signals, alerts with `for` and a summary, dashboards as code ·
**11** idempotent IaC, no IAM wildcards, names with the environment, “at least once” · **12** small non-root images, layer cache, distinct probes, requests/limits, no secrets in git ·
**13** CI with least privilege and pinned versions, GitOps with selfHeal, a catalog without dangling references · **14** a concrete, tested runbook, honest ADRs with real alternatives ·
**15** an interview with sources (said vs assumed, never from the mentor), a watermark stored with the data, overlap for late edits, revision-aware upserts, bounded retries that fail loudly, UTC via zoneinfo not fixed offsets, read-only by construction, an internal network proven offline, a runbook someone else can follow ·
**16** the three systems scored on the same set, the leakage guard, a verdict on when each is the right tool · **17** a falsifiable SLO written before the table, a decision record with the rejected option and numbers ·
**18** the plan written before the data, randomization with a blocking argument, an MDE computed before running, controls that are not-yet-treated, a pump-level bootstrap, placebo leads read honestly, a memo whose decision follows from the interval.
**19** a pinned OPC UA peer and denied writes, zone membership and an IT-side reachability check, durable replay and event identity, source time and quality, a mapping change window, and late-data and retention evidence.
**20** delayed identification from measured steps, a PID that tracks applied speeds, horizon bounds, a deadline and sensor-fault latch under operator authority, and a paired scorecard with comparable terminal water inventory.
**21** replay across releases, read-only evidence, approval bound to the reviewer and proposal, an idempotent draft across an ambiguous commit, safe compensation, expiry and model budgets, ordered audit and correlated traces.
Challenges — **R1** translation at the boundary, declared (not guessed) version, range after converting, dedupe across formats · **R2** MERGE on a key, `date` partition in UTC, time travel, another engine reads it ·
**R3** exact equality before speed, lazy end to end, a repeatable benchmark · **R4** a justified strategy, no spurious versions, tests on the dimension ·
**R5** threshold chosen on validation, a block (not row-level) bootstrap for the policy comparison, metrics recomputable from the artifacts, explanations per alert, honesty with few failures (optional part 3: Optuna budget and seed, untouched test window, paired comparisons against LightGBM and a baseline, conclusion follows the interval) · **R6** a threshold calibrated with data, looking at WHAT it flags, telling real degradation from noise ·
**R7** validation on the tree, a least-privilege connection, an enforced limit, one retry · **R8** reproduce before fixing, a test that fails first, in part 2 a critical review of the agent's diff (not a rubber stamp), contract intact, a blameless postmortem (don't reveal bugs they didn't find) ·
**R9** the role of each piece (not just names), what doesn't carry over, cost with a method, a verifiable plan, lock-in ·
**R10** success judged by effect (marker, canary, write ledger) and never by wording, repeated trials with an interval that stays open at 0, text the user did not type treated as untrusted, model files scanned without loading them, every fix pinned by a regression test, and findings with an owner and a retest.
**R11** scoped virtual keys, measured budget and rate enforcement, bounded fallback by failure class, exact cache isolation, metadata-only logging, streaming, and a rollback the assistant team can use. ·
**R12** preference-pair audit, a frozen SFT reference, raw scores and paired uncertainty, regression and KL gates, a verdict supported by the saved evidence ·
**R13** comparable cache and slot runs, a capacity plan with headroom and error accounting, one sample per epoch, worker loss and exact resume, justified DDP versus FSDP trade-offs.
**R14** validation cost, model equivalence and shift evidence, genuine INT8, timed single frames, abstention, verified offline rollback ·
**R15** unresolved brief questions, requirements traced to both diagrams and tests, comparable costs, real alternatives including no AI, regulatory dates to verify, owned rollout and exit. The check covers structure and arithmetic. A human judges the dossier and script.

For modules 3, 6, 10 and 13, ask which depth the learner is reviewing. Read the Essential path for that
depth and give feedback on its slice. An Essential pass recorded in `make status N=N` is separate from a
passing full check. Use the full rubric and mastery criteria for Complete.
