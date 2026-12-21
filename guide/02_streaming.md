# Module 2 — Streaming with Kafka: validate, deduplicate and lose nothing

⏱ 4–5 h · Services: `make up-db up-stream` · Check: `make check-2`
**Tools:** Kafka (here **Redpanda**, compatible with the Kafka API and without a JVM), Python, Pydantic, Redis.
**Mode:** solo, guided or walkthrough — see [modes](modes.md) · set it with `/mode 2 <mode>`

## The request

> Imani, controls technician, in the shift chat. Can you keep the bad readings out of the trends?
> I was going to ask you to drop them, but when a vendor calls back I need to show them what their relay sent.
> I can give you a simulator burst before handover. Controls has the real gateways booked for a firmware test.

1. How do we tell a bad reading from a good reading sent twice?
2. What should we keep when we reject a reading?
3. What should happen to the output when we restart the consumer or replay the input?

<details><summary>Imani's replies in the thread</summary>

Use the v1 message rules and the asset list. Keep one clean copy per message ID. Send rejected messages to a separate
topic with the original payload and a reason that tells us what failed. Restarting or replaying with another group
should leave the clean readings intact, with one copy of each valid reading.

</details>

## What you will build
A consumer (`python -m pipelines.stream.consumer`) that reads sensor readings from `plant.readings.raw`, **validates** every message,
**drops repeats**, sends the good ones to `plant.readings.clean` and the defective ones to a **dead-letter queue (DLQ)** `plant.readings.dlq`
with the reason — without losing or duplicating anything even if you restart it.

## Why this module exists
In the real plant data **doesn't arrive clean**: a sensor sends garbage, the connector repeats messages after a network outage, someone
changes a format. The simulator reproduces that. A naive consumer does one of two bad things: it crashes (and stops the whole plant because of one
broken message) or it silently swallows it (and poisons the data lake). The professional design is: **isolate the bad with its reason**, so it can be
diagnosed and reprocessed later, and let the good through.

## Concepts
- **Topic, partition, offset, consumer group**: Kafka's ordered log. The *offset* says “where I am”; committing = saving my progress.
- **Delivery guarantees**: *at most once* (may lose), *at least once* (may repeat) and *exactly once* (hard). The usual
  practice is **at least once + an idempotent consumer**.
- **Order of operations**: produce → make sure it was written (`flush`) → **then** commit the offset. If you commit first and die, you lose data.
- **DLQ (dead-letter queue)**: a queue where the unrecoverable is set aside, with the reason.
- **Validation with Pydantic**: the schema as code (types, ranges, required fields).
- **Deduplication with external state**: the `msg_id` key is stored in Redis with a TTL; it survives restarts (an in-memory set doesn't).

## The contract
**v1 message** (JSON): `msg_id, asset_id, plant, ts, sensor, value, unit, quality`. Kafka key = `asset_id`.
Valid physical ranges: `VIB_MM_S` 0–30 · `TEMP_BEARING` −20–150 · `PRESS_DISCH` 0–1500 · `CURRENT_A` 0–300 · `RUN_STATE` 0–1.
An asset is valid if it exists in the Postgres `assets` table (module 1).
As in real life: not everything that arrives is usable. Find out which kinds of defect there are by looking at your DLQ.

**Running**: `python -m pipelines.stream.consumer`, configurable through the environment:
`KAFKA_BOOTSTRAP`, `KAFKA_TOPIC_RAW`, `KAFKA_TOPIC_CLEAN` (default `plant.readings.clean`), `KAFKA_TOPIC_DLQ` (`plant.readings.dlq`), `KAFKA_GROUP`,
`DATABASE_URL`, `REDIS_URL`, `DEDUPE_PREFIX` (prefix of the Redis keys), `IDLE_EXIT_SECONDS` (if set, exit with code 0 after that long without messages).

**DLQ**: each record is JSON with `reason` (it tells apart **≥ 4 kinds** of defect) and `raw` (the original message).
**Clean**: no repeats (unique `msg_id`).

## Your task
1. Create the raw topic (`make topics`) and look at the Redpanda console on http://localhost:8088.
2. Run the simulator in burst mode and **look** at the messages: `docker compose --profile tools run --rm sim burst --n 3000`. Classify the defects you see.
3. Model the message with Pydantic (`pipelines/stream/models.py`).
4. Write the consumer. Think about the order: read → validate → (duplicate?) → produce → `flush` → mark as seen → **commit**.
5. Test it: burst → consumer → count what is in clean and in the DLQ. Restart it: does anything change? Run it with **another group**: is everything repeated in clean?

## How you will know you are done
`make check-2` sends simulator bursts (with an exact manifest of what was sent) to new topics, runs your consumer and checks: `clean` = unique valid ones, `DLQ` = defective ones (each with a reason),
restarting with the same group doesn't repeat, reprocessing everything with **another group** doesn't duplicate either (persistent dedupe) and a second burst adds exactly what is new.

## When it breaks

With Redpanda up (`make up-stream`), run `make incident N=2`. Compare the counts in
`.incidents/m02/restart.log`. The inherited consumer writes a local export and uses a topic and group set aside for
this incident. From the repo root, run `uv run python .incidents/m02/reproduce.py` on a fresh sandbox.

Repair `worker.py` in the sandbox. Keep the consumer's command line and the export interface. Check what makes it
to the export when a write fails and the process starts again. Dispatch needs each reading once and needs a failed
run to show up as a failure.

Write **Impact**, **Timeline**, **Root cause**, **Fix**, and **Prevention** in `notes/incident_m02.md`.
Use counts and observations from your reproduction. Run `make incident-check N=2`.
`make incident-reset N=2` replaces the sandbox and its broker resources and keeps your note.
The incident is optional and independent of module mastery.

## Deliver it

Use the [pull request template](../.github/pull_request_template.md) to explain the consumer change, why the
shift team needs it, the restart and replay evidence, the rollout risk, and how you would roll back.
Record a decision about duplicate retention or batch size in `notes/m02_decisions.md`. A reviewer may ask how you
would reconcile readings already accepted before rolling back the consumer.

## Local versus real

| Here | At work | What changes |
|---|---|---|
| Simulator bursts | Gateways buffering during network outages | A burst can arrive hours late. The team measures how long the backlog takes to clear. |
| One Redpanda broker | A replicated Kafka or Redpanda cluster | Test where consumers resume after a broker restarts or a partition changes leaders. |
| Local Redis keys with a TTL | Shared Redis or Valkey with a memory budget | Size the duplicate window for the longest supported replay and account for expiry or eviction. |

## Your turn (walkthrough mode)
On your own, add a shutdown summary to `pipelines/stream/consumer.py` with counts of clean, duplicate and DLQ messages for that run.
Run `docker compose --profile tools run --rm sim burst --n 3000`, then `IDLE_EXIT_SECONDS=10 python -m pipelines.stream.consumer`.
Compare the summary with `plant.readings.clean` and `plant.readings.dlq` in the Redpanda console; restart the consumer and look for no new output records.
Keep the existing validation, deduplication and commit order. Then re-run `make check-2`.

## Comprehension questions
1. Your process dies right after `producer.flush()` and before the `commit`. What happens on restart? Is anything lost? Is anything repeated? Who detects it?
2. Why don't valid repeats go to the DLQ?
3. What happens to deduplication if the Redis TTL is 1 minute and the resend arrives 5 minutes later? How do you choose the TTL?
4. Why is `asset_id` used as the message key?
5. What would you do if the DLQ suddenly starts growing 100×? (hint: module 10)

## Hints
<details><summary>Telling error kinds apart</summary>

`json.loads` fails → broken JSON. `ValidationError.errors()[i]["type"]` gives you `missing`, `float_parsing`, `value_error`… An unknown asset passes Pydantic: it is a business rule you will check against the database.
</details>
<details><summary>Dedupe without losing messages</summary>

If you mark “seen” in Redis **before** producing and you die, the retry will think you already sent it. Mark it after the `flush` (accept that, after a crash, a batch may be repeated in `clean`: downstream —Spark with MERGE— deduplicates again).
</details>
<details><summary>Committing in batches</summary>

Committing every message is slow; commit every N messages or when idle, always after the `flush`.
</details>

## Common traps
- `enable.auto.commit=true`: Kafka commits on its own even if your code hasn't finished.
- Dedupe in a Python `set()`: it is lost on restart.
- Catching `Exception` and dropping the message without a DLQ: the data disappears and nobody knows.
- A DLQ without `raw`: impossible to reprocess.

## On a real job
You would see versioned schemas (Schema Registry/Avro), lag metrics, alerts on the DLQ size and *exactly-once* with Kafka transactions or idempotency at the destination.
**Courses:** *Data Engineering Zoomcamp* (Kafka); to go deeper, the Redpanda documentation.

**Industry challenges (optional, once this module is green):** [R1 · New vendor](challenges/R1_new_vendor.md). Index: [`challenges/README.md`](challenges/README.md).

→ Next: [`03_lakehouse.md`](03_lakehouse.md)
