# Data capstone — Take over the morning work-order feed

**Estimate** 4–6 hours after setup.

## The brief

> Forwarded email from Elena Ruiz, maintenance planning lead at PLT01. “The night shift sends a CSV by
> 06:00. Twice last week we printed the morning list from yesterday's file and only found out on the floor.
> The vendor also resends a file when they correct it. I can't get a change into their export this quarter.
> At 06:30 I need one dataset I can use for planning and a clear answer if today's figures aren't ready.”

## Scope and constraints

- In scope. Take over one daily work-order export and publish one queryable snapshot for Elena. State
  what a row means, the key, required fields, types, units, timestamp convention and how replays and
  corrections are handled. Agree in writing what “today's data” means for a file delivered at 06:00.
- For this SLA, a usable snapshot is due at 06:30 local plant time. Show how Elena can tell fresh from
  stale and who gets the notice if the deadline is missed. Exercise the deadline with a replay clock so
  you can demonstrate it any time of day. Record what happens when a late valid file arrives.
- Out of scope. Changing the upstream exporter, building a dashboard or replacing the lakehouse.
  Use `platform/seeds/work_orders.csv` as the source for small simulated deliveries. Make one clean
  delivery, one resend or correction and one malformed delivery. A local CSV or DuckDB snapshot is
  enough. You can finish with just the Data area and reuse your work from modules 2, 3 or 5 if it helps.

## Deliverables

- A rerunnable publisher, a query that Elena can use to inspect the snapshot, and a short dataset contract
  and SLA. Name who owns the source and who owns the published data.
- Small fixture files and a replay report showing the original publication, a replay, a correction, and
  what the consumer sees when a file is missing or malformed. Include the counts and publication time.
- A handoff and demo script. In `DECISION.md`, explain when you withhold a publication and how Elena
  can recover the last trusted snapshot. Index the contract, replay output and verification command.

## Demo it in 10 minutes

| Time | Show |
|---|---|
| 0–2 min | Read the deadline and show how Elena finds today's snapshot and its timestamp. |
| 2–5 min | Publish the first delivery, replay it and show the effect of the corrected delivery. |
| 5–8 min | Feed a bad delivery and advance the clock past 06:30. Show what stays visible and what gets flagged. |
| 8–10 min | Publish the late valid delivery and explain who gets notified and when. |

## Interview questions

1. How do you tell a corrected record from a duplicate, and what assumption about the vendor does that need?
2. What happens if the publisher stops halfway through a run while Elena is reading the snapshot?
3. Which signals distinguish an upstream delay from a publisher failure? Who acts on each?

## Scoring rubric

Pick the highest level for which you can show all the evidence, including the rows above it.

| Level | Evidence |
|---|---|
| 1 · Runs | One delivery produces a queryable snapshot. The contract defines the row, key and validity rules. |
| 2 · Trustworthy | Replay output shows stable results on duplicate delivery, the effect of a correction, and a bad delivery that leaves the last good snapshot intact. |
| 3 · Ready to hand over | A timed replay shows a missed deadline, a visible stale state and late recovery. The contract and SLA name the two owners and a second person can reproduce the evidence. |

## On your CV

> Built a work-order feed handoff in a local plant simulation. Wrote the dataset contract and delivery SLA,
> and verified replays, corrections and late-delivery recovery with seeded exports.

If you add a metric, describe the replay that produced it, including the simulated deadline and the
deliveries you tested.
