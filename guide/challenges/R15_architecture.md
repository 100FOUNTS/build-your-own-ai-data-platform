# Challenge R15 — The architecture on one table

⏱ 5–7 h · Extends **module 14** · Services: none · Check: `make challenge-15`
**Tools** — Mermaid C4, JSON, Python, Node.js 22+. **What you practice** — discovery, architecture decisions, cost sensitivity, risk and handoff.
**Mode** — solo, guided or walkthrough. See [modes](../modes.md) and set it with `/mode R15 <mode>`.

## The request

**Amina Duarte, engineering director at Northline Cold Storage**, has ten minutes at an investment meeting for a proposal that covers two depots. A vendor wants her to buy an assistant for procedure lookup. She wants to know what the shift leads actually need, what a pilot would cost, and how they can keep working if it is withdrawn. Read her [brief](../../platform/architecture/client_brief.md). The workbook, the budget slide and the depot notes disagree in places.

Write down the first three things you would ask Amina before taking a position. Which answer would change the architecture or rule out an option?

<details><summary>What is available before the meeting</summary>

The brief is all Amina could send. Ask who owns each open question, make your provisional numbers visible and give the committee a way to replace them. Where a decision depends on approval, put that approval in the rollout gate.

</details>

## What you will build

A decision dossier under `docs/architecture/` for a read-only pilot. Compare three options, show the selected system at two C4 levels and tie its numeric requirements to acceptance tests. Give Finance a cost model they can rerun and give Operations a way to stop and exit. Prepare a ten-minute script.

## Why this challenge exists

In module 14 you handed over a working system. Here the meeting is before a build. A team can agree on a demo and still disagree about volumes, authority to use the data or what the night shift should do when the WAN is down. State the disagreement, price the choices on a shared basis and identify the evidence that would change your recommendation.

## Concepts

- **Requirement and acceptance test** — a target has a unit and a measurement procedure. “Fast search” gives a reviewer nothing to time.
- **C4 context and containers** — context shows the people, system and external dependencies. Containers show deployable applications, stores and jobs inside that system boundary.
- **Cost sensitivity** — separate setup, fixed operating, per-site and per-lookup costs. Use a shared workload, including the range of plausible volumes and the value of staff time.
- **Classification and governance** — record where each dataset can go, who can see it and what evidence the accountable owner must verify. A management-system standard and a risk framework can inform the process. Legal applicability needs a jurisdiction and intended use.

## The contract

Create these files directly inside `docs/architecture/`:

- `context.mmd` and `containers.mmd` are raw Mermaid source beginning with `C4Context` and `C4Container`. Show at least one person connected to the subject system on the context view. Show the external systems needed to understand the design. Expand that one system with the same alias in a `System_Boundary` in the container view. Include at least two internal `Container`, `ContainerDb` or `ContainerQueue` elements, each participating in a relationship. Give objects and boundaries distinct aliases and use defined aliases at both ends of each relationship.
- `design.json` is a JSON object with the sections and fields below. Text fields are nonempty strings. IDs are unique within each list that has an `id`. You choose the IDs. Trace every requirement to the alias of at least one internal container and to the ID of at least one acceptance test.
- `cost_inputs.json` and `costs.py` implement the cost contract below.
- `presentation.md` is what you will say. Use at least four level-two headings such as `## 00:00–01:30 The decision` (an ASCII hyphen also works). Time ranges are contiguous from 00:00 through 10:00 with at least 20 words of spoken text per segment. Cover the uncertainty, options, diagrams, cost range, risks and the approval you need. Rehearse it and leave room for questions.

| `design.json` key | Required entries and fields |
|---|---|
| `requirements` | At least 6 objects with `id`, `dimension`, `metric`, `unit`, `operator`, numeric `target` (finite, nonnegative), `owner`, `source`, and nonempty string lists `component_ids`, `test_ids`. Include dimensions `latency`, `capacity`, `availability`, `privacy`, `access` and `budget`. Operator is one of `<`, `<=`, `=`, `>=`, `>`. In `source`, say whether the number is supplied, proposed or needs verification. |
| `acceptance_tests` | At least 6 objects with `id`, `procedure`, `pass_condition`. Include what you would run or observe and what would count as a pass. |
| `options` | Exactly 3 objects with `id`, `kind`, `approach`, `benefit`, `tradeoff`. Use one each of `no_ai`, `local_ai`, `hosted_ai`. Compare feasible approaches. Where approval is open, state what would make an option feasible. |
| `decision` | One object with `option_id` from the options list, `reason`, `tradeoff`, `revisit_when`. |
| `open_questions` | At least 3 objects with `question`, `assumption`, `owner`, `impact`. Address conflicting evidence as well as missing information. |
| `data_classes` | At least 3 objects with `dataset`, `class`, `location`, `retention`, `access`. Cover the sources in scope, the excluded data and operational records such as logs. |
| `governance` | Objects with `framework`, `scope`, `owner`, `evidence`, `date`. Include `EU AI Act`, `ISO/IEC 42001`, `NIST AI RMF` and `GDPR`. Mark each date `to-verify` and say what the owner needs to confirm. Include applicable local law and contracts for both sites in your review. |
| `risks` | At least 3 objects with `risk`, `likelihood`, `impact`, `mitigation`, `owner`, `trigger`. |
| `rollout` | At least 2 objects with `stage`, `owner`, `gate`, `stop_condition`. |
| `exit` | One object with `trigger`, `owner`, `fallback`, `export`, `deletion`, `verification`. Show how the shift keeps access to approved procedures. |

### Cost model

`cost_inputs.json` has two objects, `scenarios` and `options`. In `scenarios`, keys are scenario IDs. Include `low`, `base` and `high` with strictly increasing lookup volume. Each scenario has integer `sites` and `lookups_per_month` (zero or more). Price every `design.json` option by its ID under `options`. Each price has finite, nonnegative `setup_usd`, `fixed_monthly_usd`, `per_site_monthly_usd` and `per_lookup_usd`, and a nonempty `basis` explaining the rates, including support and any exclusions. Assign zero where a rate does not apply. Treat the input prices as estimates unless the brief gives you evidence.

`python -m docs.architecture.costs --inputs <path>` reads that file and prints one JSON object to stdout. At `result[scenario_id][option_id]`, return numeric `monthly_usd` and `first_year_usd`. Monthly is fixed monthly + sites × per-site monthly + lookups per month × per lookup. First year is 12 × unrounded monthly + setup. Round final values to cents if you round. Accept extra scenarios and changes to any rate or workload value. Keep the calculator local and deterministic using Python's standard library.

## Your task

1. Stay on the shift lead's job for the first draft. Turn the brief into measurable requirements and put competing interpretations in `open_questions`. Mark the assumptions that could block the pilot.
2. Sketch the no-AI path and two AI alternatives. Decide what the pilot reads, where it runs and how someone keeps using approved procedures during a disconnect or an exit.
3. Draw both C4 views for the option you pick. Walk one lookup and one update through them. Link each requirement to the element that supports it and the test that would establish it.
4. Run the cost calculator locally, then edit a copy of the inputs and change one driver at a time. Which rate or workload could reverse your decision? Include that answer in the script.
5. Put data location, rights, retention, owner and evidence in the checklist. Check applicability across both sites with the right owners. Use primary references for the [EU AI Act](https://eur-lex.europa.eu/eli/reg/2024/1689/oj), [GDPR](https://eur-lex.europa.eu/eli/reg/2016/679/oj), [ISO/IEC 42001](https://www.iso.org/standard/42001) and [NIST AI RMF](https://www.nist.gov/itl/ai-risk-management-framework). Treat dates and applicable obligations as items to verify.
6. Rehearse the decision meeting. Ask for a specific gate and an owner. End with the exit drill and who runs it.

## How you will know you are done

Run `make architecture-tools` once to install the locked Mermaid parser with Node.js 22+, then `make challenge-15`. It parses both diagrams locally, follows requirement links, checks the dossier structure and recomputes your costs with different rates and workloads. **A human reviewer must judge quality**, including feasibility, sufficiency of the tests, plausible costs, policy and legal applicability, and whether the presentation earns a decision. Review with someone playing a shift lead or Finance.

## Deliver it

Send Amina the dossier, the calculator command and the short deck script. Add a PR description with the decision requested, the risks and open questions, what the check covered and how the pilot can be withdrawn. The reviewer asks, “If a procedure is withdrawn while Halifax is offline, what does the shift lead see and who owns the next action?”

## Local versus real

| Here | On a real job | What changes |
|---|---|---|
| Brief and provisional numbers | Interview records and approved requirements | Reconcile evidence with operations, procurement, privacy and the people on the shift. Keep a record of who agreed to each target. |
| Portable C4 source and a small cost script | Architecture reviews and budget planning | Obtain dated quotes, measure a sample of actual usage and review operating support, contracts and expiry. |
| Readiness and exit gates on paper | A shadow pilot and an exercised fallback | Have the people who will carry the pager and use the terminal run the drills and sign the evidence. |

## Your turn (walkthrough mode)

On your own (about 25 minutes), hold site count constant and vary lookups per month. Find the first workload at which your preferred option either exceeds its budget or costs more than the next feasible one. If there is no positive crossing, explain why with the rates. Add the evidence you would ask Finance to validate. Your mentor reviews your decision.

## Comprehension questions

1. Which assumption could rule out an option outright? Who owns the answer?
2. What did you put in one C4 view but leave for the other, and why?
3. How do you trace the offline requirement to a component and a test that could actually fail?
4. Where does your preferred option stop paying off? What would you monitor before that point?

## Hints

<details><summary>The price and the volume keep moving together</summary>

Make two copies of the base case. Change volume in one and sites in the other. Compare the differences in monthly and first-year cost.

</details>

<details><summary>A test that can fail</summary>

Follow one requirement to the place the evidence comes from. A lookup timing that stops before the correct edition opens misses part of the job.

</details>

<details><summary>Planning for exit</summary>

Imagine both depots still work tomorrow but your pilot contract ends tonight. What must already be in their hands? What do they need you to remove?

</details>

## Common traps

- Writing the vendor's proposal as a requirement before confirming what staff need.
- Copying the same diagram at both levels.
- Treating setup as monthly spend or comparing prices at different volumes.
- Calling a filled-in checklist a compliance determination.
- Drawing a fallback with no owner, copy of the approved procedures, or way to check it.

## On a real job

Review options with the people who pay, operate and use the service. Keep the assumptions and sign-offs with the decision. Revisit it once real lookup, support and outage evidence arrives. A small pilot can be worth funding even when the expansion decision remains open.

→ Back to the [challenges index](README.md)
