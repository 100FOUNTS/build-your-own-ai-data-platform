# Module 19 — Plant floor: OT data

⏱ 9–12 h (estimate) · Services: `make up-ot` · Check: `make check-19`  
**Tools:** OPC UA, asyncua, MQTT, Mosquitto, Sparkplug B, TimescaleDB, Docker Compose.  
**Mode:** solo, guided or walkthrough — see [modes](modes.md) · set it with `/mode 19 <mode>`  
**Area:** Industrial and edge. This module has its own database and needs no earlier learner code.

## The request

> Voice note from Leon Varga, the pumping station's shift electrician. “The vibration alarm flashed once
> during rounds. By the time I wrote it down, it was gone. Can maintenance see which pump it was on
> and what the pressure was doing? The stations can keep running while the link to the office drops.
> I have twenty minutes with you on Thursday before the next crew takes over.”

1. What does Leon need to see after the link comes back, and whose clock should it use?
2. Who approves the PLC identity and what can that identity do?
3. How will Leon know that “Pump 09” on the screen is the pump he is standing beside?

<details><summary>What Leon confirms in the change window</summary>

Maintenance needs the original sample time and quality, including a one-scan alarm and readings that
arrived late. The controls owner approves the gateway certificate for read access. During the window,
the electrician can witness a checked value against each pump plate and confirm the PLC's engineering
units. Agree how to roll back the tag map before accepting the new trends.

</details>

## What you will build

- A gateway in `services/ot/` that subscribes to the station PLC and turns vendor tags into named pumps
  and metrics using a versioned map.
- A durable queue at the edge, a Sparkplug B message profile on MQTT, and a historian in `services/ot/`
  that records source readings, connection state and one-minute rollups.
- A Compose overlay at `deploy/ot/compose.yaml` that joins the learner services to the three zones.
  The platform gives you the PLC, broker, database, lab certificates and wire bindings in `platform/ot/`
  and the root `compose.yaml`.

## Why

A pressure of 420 looks reasonable on more than one pump. A timestamp from the office can also look
reasonable while moving an entire outage into the wrong minute. Both mistakes change the operator's
story. Keep the source time and status together with the measurement and make the mapping a change
an electrician can review.

The controls network has a different job from the reporting network. Its clients run equipment.
The office needs enough access to observe the system, and the controls owner keeps authority over
every setpoint. A broker cut should delay the office's history while acquisition continues at the edge.

## Concepts

- **Modbus, OPC UA and MQTT.** Modbus is useful when the device offers registers. The register map tells
  you how to decode them, and you usually poll. OPC UA gives a browsable typed address space,
  engineering units, source timestamps, status codes and monitored items. Use OPC UA on the PLC side.
  MQTT lets multiple consumers receive a publication through a broker. Use it on the DMZ side.
- **OPC UA data changes.** A monitored item reports changes, including status changes. The callback's
  DataValue carries the source timestamp and status. Set the sampling, publish interval and queue so
  a short change can be delivered. The alarm in this lab is a Boolean tag, the same shape as a change.
- **Quality.** Good, Uncertain and Bad are severities in the leading two bits of a 32-bit status code.
  Keep the full code. A genuine Bad DataValue can have a null value. A numeric Uncertain value still
  belongs in raw history, and the rollup excludes it.
- **Unified namespace and Sparkplug.** Enterprise, site and area names help consumers find data without
  learning PLC addresses. Sparkplug B adds a typed wire payload and edge session state to MQTT.
  The birth describes the metrics, the death is the broker's Last Will, and the sequence describes
  order within that session. A sequence can wrap and starts over at the next birth.
- **Store and forward.** Acquisition can keep running while delivery waits. Power loss can erase an
  in-memory queue. QoS 1 can deliver a packet twice. Use a durable edge queue and a stable source
  key so replay is harmless to both raw history and aggregates.
- **Zones and conduits.** IEC 62443 uses zones to group assets and conduits to control communications
  between them. Here the dual-homed gateway and historian are application conduits. Neither routes
  IP packets across its networks.
- **Hypertable and rollup.** TimescaleDB divides tables into time chunks. The historian groups Good
  samples into materialized event-time minutes. Late data changes an earlier minute even when
  the newest raw timestamp has already moved forward.

## The contract

### Local services and zones

Run this module on its own on an 8 GB Docker host. The platform starts with
`make up-ot`. Use Docker Compose V2 on macOS (arm64 or x86), Linux, or inside WSL2 with Docker
integration and a checkout on the Linux filesystem. For just the module's Python tools use
`uv sync --only-group ot --only-group dev`.

| Service | Zone networks | Endpoint within the lab |
|---|---|---|
| `ot-plc` | `ot-floor` | `opc.tcp://ot-plc:4840/plc` |
| **`ot-gateway`** | `ot-floor`, `ot-dmz` | OPC UA client and MQTT publisher |
| `ot-broker` | `ot-dmz` | `ot-broker:1883` |
| **`ot-historian`** | `ot-dmz`, `ot-it` | MQTT subscriber and DB writer |
| `ot-db` | `ot-it` | `ot-db:5432`, database and user `historian` |

Add the two bold services to your overlay under profile `ot`. The base already declares the three
internal bridges and the runtime image. To run your Python on it, set the services'
`image` to `${OT_RUNTIME_IMAGE:-plant-ot-runtime:module19}`. It includes `sparkplug_b_pb2`.
Compose resolves paths from the root `compose.yaml`. Use no
host networking, published ports, privileged containers, Docker socket, or IP forwarding. Keep the
gateway spool on a project-scoped persistent volume. Never connect an IT service to the OT bridge.
Keep the historian off the OT bridge and connect to the broker over the DMZ.

`make up-ot` provisions the lab trust directories under `.ot/pki` (overridable with `OT_PKI_DIR`).
Mount only `${OT_PKI_DIR:-./.ot/pki}/gateway` read-only at `/pki` on your gateway.
Use its `cert.pem`, `key.pem` and pinned server certificate `plc.pem`. Set the application URI to
`urn:plt01:station-a:gateway`, use `Basic256Sha256` with `SignAndEncrypt`, and authenticate as
`gateway` with `${OT_UA_PASSWORD:-plc-lab}`. The PLC denies this identity every write, even to
`SpeedSetpoint`. Your process never sends a Write request.

Use MQTT user `edge` with `${OT_EDGE_PASSWORD:-edge-lab}` for the gateway, and `historian` with
`${OT_READER_PASSWORD:-reader-lab}` for the reader. Use the stable MQTT client ID
`station-historian` with a persistent subscriber session. The database password is
`${OT_DB_PASSWORD:-historian-lab}`. These defaults are local lab values. Support the environment
overrides in your Compose overlay; the check supplies its own values. Auto-start the database schema
and workers with `make ot-up`. Retain volumes across `make ot-down` and container recreation.

### The controller and the asset map

Under `Objects/PumpStation/Pump_01` through `Pump_12`, browse variables in namespace
`urn:plt01:station-a:plc`. Resolve the namespace index at runtime. String NodeIds use
`Pump_01.Vibration` and the equivalent pattern for each tag. Analog tags expose
`EngineeringUnits` with the unit string in `EUInformation.Description.Text`.
Subscribe to all the telemetry variables and rediscover the telemetry address space at least every
5 seconds. Initial subscription values with a source timestamp are samples. The lab emits source
timestamps in UTC to millisecond precision. A change that repeats a numeric value with a new
quality still matters. There is at most one reading per source tag and source timestamp.

| PLC tag | PLC type / unit | Metric | Canonical unit and conversion |
|---|---|---|---|
| `Vibration` | Double, mm/s | `vibration` | mm/s |
| `BearingTemp` | Double, degC | `bearing_temp` | degC |
| `DischargePressure` | Double, bar | `discharge_pressure` | kPa, multiply by 100 |
| `MotorCurrent` | Double, A | `motor_current` | A |
| `Running` | Boolean | `running` | `bool` |
| `HighVibrationAlarm` | Boolean | `high_vibration_alarm` | `bool` |
| `SpeedSetpoint` | Double, % | — | Exclude from telemetry. The lab has no IT control path. |

Write `services/ot/mapping.json` with a nonempty string `version` and an object `tags` keyed
by `Pump_01/Vibration`-style source names. Each of the 72 entries has `asset_id`, `metric`,
`source_unit`, `unit`, numeric `scale`, and optional numeric `offset` (default zero). Use
`PLT01-P101` through `PLT01-P112` for pumps 01–12. Convert numeric values as
`raw × scale + offset`. Boolean values stay Boolean on the wire. Set the source unit to
`bool` for Boolean tags. If a tag lacks a mapping or its reported unit conflicts with the map,
quarantine the raw observation. A mapping revision takes effect after restarting or recreating
only the gateway. The Compose file mount must accept `${OT_MAP_FILE:-./services/ot/mapping.json}`.
Queued readings keep the version, asset and unit decided when they were acquired.

### MQTT wire contract

Use `spBv1.0/PLT01.Pumping.StationA/<kind>/station-edge`. The group locates the node in the
plant's ISA-95-style hierarchy in a single Sparkplug topic level. Use the vendored Eclipse Tahu
protobuf schema and generated bindings to keep the wire format explicit. Paho handles MQTT.
A Sparkplug wrapper would also make choices about lifecycle, buffering or host state that this lab
asks you to make and verify. This is a **lab profile** of Sparkplug B. All packets use QoS 1
and are non-retained. The published [Sparkplug 3.0 specification](https://sparkplug.eclipse.org/specification/version/3.0/)
specifies QoS 0 for ordinary birth and data packets and includes device, host and command behaviors
outside this exercise. The lab also uses named quarantine metrics introduced after birth
when discovery finds an unregistered tag.

- Before connecting, register a Last Will on `NDEATH` with a single `bdSeq` metric
  (UInt64, datatype 8, field `long_value`, range 0–255). On each successful connection, send
  `NBIRTH` with `seq=0`, that same `bdSeq` and the 72 named metrics (declared type and null value
  allowed in the catalog). Advance `bdSeq` for new sessions, including after a process restart.
  An abrupt edge death while the broker remains up must emit the Will. During a broker outage
  the broker cannot deliver a death notification.
- Send one observation per `NDATA` packet in this lab. Use a payload send timestamp and a metric
  `timestamp` with the PLC source time, both epoch milliseconds. Increment `seq` modulo 256
  since the last birth. A mapped metric uses `<asset_id>/<metric>`; a quarantined metric uses
  `quarantine/<source_tag>`. Use Double (10, `double_value`) or Boolean (11, `boolean_value`);
  use `is_null=true` when the PLC value is null. Mark readings from the broker cut with
  `is_historical=true` when replaying them.
- Each data metric carries these Sparkplug `properties` (parallel keys and typed values):
  `source_tag`, `unit`, `map_version` as String (12, `string_value`) and `quality` as
  UInt32 (7, `int_value`). For quarantine also use String `reason` with `unknown_tag` or
  `unit_mismatch` and preserve the raw unit and value.
- Keep the subscription running when the broker is unavailable. Save before publishing and
  remove from the queue only after acknowledgement. Replay after the next birth, including
  when the container was replaced during the cut. This lab tests a short cut with the PLC and
  its subscription reachable. Plan a finite backlog and state what should happen on disk exhaustion.
  Keep the source key stable across sessions. Packet ID, arrival time and sequence have different jobs.

### Historian

Use the Apache 2 edition of TimescaleDB. Its hypertables and chunk removal are open source.
The [edition comparison](https://www.tigerdata.com/docs/get-started/choose-your-path/timescaledb-editions)
lists native continuous aggregates and retention jobs under the source-available Community edition.
Here you maintain a materialized rollup continuously as points arrive and run your own scheduled raw
retention. This keeps the lab on open-source software and gives you the same late-data behavior to test.

Create these queryable relations in the `public` schema:

| Relation | Required columns and meaning |
|---|---|
| `readings` | Hypertable on `source_ts` (`timestamptz`). `source_tag`, `asset_id`, `metric`, `unit`, `map_version` (text), `quality` (integer type that can store UInt32), `value` (nullable number; Boolean becomes 0 or 1). Store every sample exactly once per `(source_tag, source_ts)`, including non-Good samples. |
| `quarantine` | `source_tag`, `source_ts`, `quality`, `value`, `unit`, `map_version`, `reason` using the same source identity. Quarantined readings stay out of `readings` and aggregates. |
| `readings_minute` | `bucket` (`timestamptz`, start of UTC minute), `asset_id`, `metric`, `unit`, `n_good`, `avg_value`. Present stored aggregates by source time for Good non-null values. Update the earlier bucket when late Good data arrives and prevent replay from changing the result. |
| `gateway_state` | `node` (text), `online` (Boolean), `bd_seq` (integer). Birth marks the node online and the death for its current bdSeq marks it offline. A stale Will from another session leaves the current state alone. |

Commit before acknowledging MQTT input. Keep raw readings for 30 days by source time, allowing
chunk alignment (use chunks no larger than one day). Schedule retention at least every 30 seconds
in this lab so it can be observed. Retention removes complete old chunks and leaves the existing
minute rollups intact. Late data within the retained horizon can update historical minutes.

## Your task

1. Start the base lab. Inspect the pinned certificate with
   `uv run --only-group ot python platform/ot/pki.py show .ot/pki/gateway/plc.pem`.
   Run your first OPC UA client from a container on `ot-floor`, using the gateway certificate.
   Browse one pump and compare its pressure tag's units with the canonical units before mapping it.
2. Build the subscription and map. Check the asset plate convention, status transitions and alarm
   delivery. Keep the acquisition callback independent of MQTT availability.
3. Build the two-zone gateway and spool. Watch a birth, several changes and a Will. Cut the broker
   link, keep sampling, and reconcile the backlog after reconnect.
4. Build the historian and the IT conduit. Compare counts and source timestamps end to end. Test a
   deliberately late Good pressure reading in a minute with an Uncertain or Bad reading.
5. Run the check. During a manual lab run, use `docker compose --profile ot exec ot-db psql -U historian -d historian`
   to inspect the history. Rehearse a mapping change and rollback in a change window. Stop the lab with `make ot-down`.

## How you will know you are done

`make check-19` builds its own isolated Compose project and drops its resources afterward.
It reconciles PLC telemetry, broker messages and database rows across a broker outage and gateway
replacement. It verifies quality, timestamps, quarantined tags, sequence rollover, a matching Last
Will, a file-only mapping change, source-time aggregates and scheduled retention. It exercises the
actual MQTT permissions, the PLC's read-only secure identity, and TCP reachability from IT to the
PLC's actual address. It should work with the rest of the platform stopped.

## When it breaks

A controller swap is complete, the numbers look sensible, and a field observation disagrees with
the historian. Run `make incident N=19`. In `.incidents/m19`, read the ticket and run
`uv run python replay.py captured.json`. Use the commissioning evidence to find which trends the shift
team can use. Repair the map in this sandbox. Record the impact, timeline, root cause, fix and
prevention in `notes/incident_m19.md`. Name the affected assets and cite field evidence. Run
`make incident-check N=19`; `make incident-reset N=19` rebuilds the sandbox and preserves your
note. This exercise is optional for the module check and mastery.

## Deliver it

Write a short pull request description with the change, why Leon needed it, checks, risks and a
rollback. Attach a count reconciliation over the cut and an IT-side reachability result. Write
`notes/ot_change_window.md` with your decisions on identity, spool limits, clock and map verification.
Include the owner who signs off on a new map, what they verify at the gauge and which file they
restore if the verification fails. A reviewer will ask which timestamp and mapping revision
identify a sample queued before the map changed.

## Local versus real

| In this lab | In a plant |
|---|---|
| A Python OPC UA server with pump physics | Real PLCs have vendor-specific namespace behavior, firmware limits, scan cycles, maintenance tools and physical access rules. Confirm server load and test with the controls owner. |
| Local certificates, passwords and a plaintext MQTT listener on an internal bridge | Provision and revoke certificates through site controls. Use separately managed identities, encrypted broker connections and logged firewall rules. Verify allowed conduits from each zone. |
| A broker cut, a Boolean alarm and a simulated setpoint | Alarm and safety systems have their own engineering, testing and approval. The historian never owns an interlock or writes a setpoint. A real outage can also take away PLC access, power or clocks. |
| Compose bridges on one machine | Use separate network infrastructure and enforce the conduits outside application hosts. Docker administrators have access to the lab's networks and containers. |
| Apache TimescaleDB plus a continuously maintained rollup and scheduled chunk removal | Teams may use TimescaleDB Community's continuous aggregate and retention APIs where licensed, or a dedicated process historian with buffered collectors and shift reporting. |

## Your turn (walkthrough mode)

On your own, in a new test, feed two source changes with the same numeric value and different status
codes. Replay one of them. Show the raw records, the Good-only count and the average. Then explain
which observability signal would let Leon distinguish delayed delivery from bad instrumentation.
The mentor reviews your test and evidence.

## Comprehension questions

1. Why does QoS 1 still need a stable reading key? What happens if a gateway publishes a record and
   dies before it records the acknowledgement?
2. How would you explain the difference between no value, Bad quality, and a gateway death to Leon?
3. Why can a plausible pressure after a controller swap still be unusable? What will you verify
   before the change window closes?
4. What must still be true for an IT process to be unable to write, even if it obtains a gateway login?

## Hints

<details><summary>The pressure looks right but landed in the wrong minute</summary>

Trace one observation from the OPC UA monitored item's DataValue through the metric to the SQL
partition key. Note each distinct time the layers expose.

</details>

<details><summary>The queue drains but a cut still loses samples</summary>

Where is the first durable record? Which work stops if the MQTT client blocks? Reconcile the
PLC's changes from the beginning of the outage instead of looking only at the most recent reading.

</details>

<details><summary>The broker shows a birth but the historian does not know the edge died</summary>

Compare a graceful disconnect with abruptly killing the edge process while the broker stays up.
Look for the session number on both lifecycle packets.

</details>

<details><summary>A new tag never reached quarantine</summary>

A subscription to a hard-coded list cannot discover changes to the PLC program. Browse the
telemetry branch again and compare the discovered variables against your current selection.

</details>

## Common traps

- Using MQTT arrival time or the database clock as the sample time.
- Treating Bad as zero or counting Uncertain values in an average.
- Using MQTT sequence numbers as reading IDs, or sending a replay before birth.
- Relying on a memory-only queue or expecting MQTT QoS to deduplicate database writes.
- Checking that the PLC name fails to resolve while leaving its address reachable.
- Trusting a certificate retrieved from the network on first contact.
- Leaving the old map in code or discovering a setpoint as just another telemetry tag.

## On a real job

Walk the point list with a controls technician, verify the plant clock, and record maps in the
change ticket. Size the spool for a specific outage duration and make backlog age, disk use,
quarantine and data freshness observable. Schedule the connection in a change window, check
controller load with the owner, and leave the operator a way to see when data stopped being current.
