# Models capstone — Keep or replace the triage model

**Estimate** 4–6 hours after setup.

## The brief

> From Priya Shah, reliability analytics lead, before the monthly review. “We have time to review three
> flags per shift. The candidate looks better in the experiment tracker, but the maintenance lead remembers
> two important misses. Before Thursday, tell me if you'd replace what we run today. I need the comparison
> at the workload the team can actually handle, plus what would make you change your mind.”

## Scope and constraints

- In scope. Compare one incumbent and one candidate using the same examples. Choose one task you already
  know from this area. For pump risk, compare alerts against later failures on a time split with a gap
  covering the label window. For note triage, compare which notes go to review on a visible development
  split and check that no evaluated note was used in training or prompting. Define what warrants a review
  and show how you count misses and false alarms at three reviews per shift.
- Reuse a model or scores from module 4 or 16 if available. A rule or simple ranker can stand in for the
  incumbent in your simulation. Use your own feature extract or the repository's visible labelled notes
  and a small local candidate if no model artifact is available. Write down which system is playing which
  role and freeze the split and selection rule before you score. Where shift labels are unavailable, define
  simulated shift windows and say how ties and fewer than three candidates are handled.
- Out of scope. Switching the live champion, retraining a large model or claiming reduced downtime.
  Use local data and compute. Keep the same review budget for both systems and report the sample sizes.

## Deliverables

- A reproducible comparison with the model or rule versions, split and input snapshot, two sets of
  predictions and a results table. Include a ranking or quality metric, review load and misses under the
  shift budget, and a slice where an aggregate score could hide a problem.
- A one-page decision memo in `DECISION.md`. Recommend keep, replace or collect more evidence. Explain the
  trade-off at the actual review budget, what evidence would reverse the decision, and how you would
  monitor and roll back any eventual change.
- A handoff, a demo script and an evidence index pointing to the comparison, a replay command and
  examples behind the decision.

## Demo it in 10 minutes

| Time | Show |
|---|---|
| 0–2 min | Describe the review queue, the two systems and how you kept evaluation data separate. |
| 2–5 min | Rerun the comparison on saved predictions. Point out how each system uses the three slots. |
| 5–8 min | Open a missed case and show a shift or slice where the candidate does worse. Explain how you would handle it. |
| 8–10 min | Read the recommendation and the evidence that could change it. |

## Interview questions

1. How did you prevent clues from future work orders or near-duplicate notes leaking into evaluation?
2. What happens to the decision if the work budget drops to two reviews? Which numbers would you recompute?
3. How much would one extra miss change your result, and how would you learn whether it was an outlier?

## Scoring rubric

| Level | Evidence |
|---|---|
| 1 · Comparable | Both systems have predictions for the same evaluation examples, with versions, split and sample size recorded. |
| 2 · Decision supported | The results reproduce, show review load, misses and one slice at the same budget. The memo makes a recommendation traceable to the results. |
| 3 · Decision ready | The handoff also shows how sensitive the call is to a change in budget or a small number of cases. It names a trigger for revisiting the call and gives a concrete monitoring and rollback plan. |

Use the highest level whose evidence you can show along with the previous levels.

## On your CV

> Compared a candidate model with a triage baseline on simulated maintenance data. Measured performance
> under a fixed review budget and wrote a keep-or-replace recommendation with a rollback plan.

If you report a result, give the data split, count and metric. The recommendation is for the simulation.
