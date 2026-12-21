# Module 20 — Control: from PID to MPC

⏱ 8–10 h · Services: none · Check: `make check-20`
**Tools:** Python, `python-control`, CasADi, the hydraulic simulator, pytest.
**Mode:** solo, guided or walkthrough — see [modes](modes.md) · set it with `/mode 20 <mode>`

## The request

> Voice note from Nadiya, the utility operator. Finance has moved the expensive electricity window to the
> middle of our rinse cycle. Can we fill the buffer earlier and still give the line its water?
> I've got one shift's trend and the tariff sheet, and I can spare twenty minutes before the next rinse.
> Show me what would happen when the level signal drops out. I need to be able to take over.

1. Which level changes can the line tolerate, and how much tank capacity can you use to shift pumping?
2. Which inputs are known ahead of time, and what should happen if a calculation misses its deadline?
3. Who can restart after a sensor fault, and what would you measure before handing over?

<details><summary>Nadiya's follow-up</summary>

Use the lab limits below and compare against the same PID under the same load. The tariff is a schedule,
and the rinse plan provides a demand forecast. Show the cost, level error and drive movement. If the
optimizer misses its slot, the current sample belongs to PID. If the level signal is unusable, the rig
ramps both drives to zero and stays there until an operator resets it after inspection. The first delivery
is a replay she can review at her desk.

</details>

## What you will build

A controller for a simulated buffer tank with two variable-speed pumps. Identify a local model from step
tests, then build a PID baseline and a model predictive controller that can fill ahead of a tariff change.
A supervisor chooses the command every sample. The same replay gives both controllers a scorecard.
If you came from module 19, reuse the habit of checking a model against fresh measurements. This lab runs on its own.

## Why

A level alert tells Nadiya the tank needs attention. A controller changes the next state. Its action can
arrive several samples after the reading used to choose it. If you tune as though the water arrives at
once, the controller can correct a problem that the last three commands are already fixing.
The tank also stores water across price windows. A controller that can see the window coming may spend
less even when it deliberately allows a larger level error. The operator needs to see that trade-off.

## Concepts

- **System identification.** Change one drive at a time and measure how long the effect takes to reach the tank. Estimate the two gains from measured response while accounting for head, inlet and demand.
- **Discrete PID.** Proportional action reacts to the error now. Integral action removes persistent error. Derivative action reacts to the direction the measurement is moving. Filtering the derivative limits the effect of noise. Taking it on the measurement avoids a kick when the setpoint changes.
- **Anti-windup and tracking.** The drive can hit a speed or slew limit while the integral keeps growing. Track what the drive can apply so the controller can reverse promptly. When another authority has control, keep PID ready to take over at the applied output.
- **Receding horizon.** Predict several samples, choose a feasible sequence and apply just its first move. At the next sample, measure and solve again. The price schedule, demand, delayed commands already on their way and terminal level all affect the choice.
- **Control authority.** PID, MPC and manual each propose actions at different times. The supervisor decides which command may reach the simulator. A timer belongs to the command path even when the solver is busy.

## The contract

### The plant you get

Run `make control-steps > /tmp/tank-steps.csv` for an open-loop commissioning capture. The fixture and
its equations are in [the hydraulic lab](../platform/control/README.md). It uses metres, m², m³/s, seconds,
kW and kWh. Speed is a fraction, and the tariff is in currency units per kWh. Positive inlet adds water.
Positive demand removes it.

The default sample is 30 s, the level band is [0.80, 1.75] m, and each speed is in [0, 1] with at most
0.08 change per sample. Read the supplied `Limits` and time step, since a replay may use other limits.
The operating band is evaluated on the simulated tank's true level. The controllers see only measurements
and the supplied forecasts. Evaluate command bounds before the simulator's drive limiter.
Allow at most `1e-7` numerical tolerance for bounds.

Install the optional group with `uv sync --group control`. The lab uses Python 3.12 on macOS (Apple Silicon
and Intel), glibc Linux, and Windows through WSL2. `python-control` 0.10.2 is BSD-3-Clause and ships a
platform-independent wheel. CasADi 3.8.2 is LGPL-3.0-or-later and ships wheels for ARM64 and x86-64 on
macOS and Linux. Use the bundled open-source solver. The check does not need a cloud account or any
other module. [python-control release](https://pypi.org/project/control/0.10.2/) · [CasADi release and files](https://pypi.org/project/casadi/3.8.2/)

Put your code in `process_control/`. Import the fixture types from `hydraulic_lab`. The Make targets
and check add `platform/control` to the Python import path when importing your controllers.

### Identify the plant

In `process_control/identify.py`, implement
`identify(points, *, dt_s, area_m2, head_scale_m, initial_speed) -> Model`.
`points` is a sequence of `StepPoint` rows as documented in the lab. The default capture starts at
`(0.74, 0.74)`. Hold the supplied `initial_speed` for
any command before the first row. Return `Model(pump_gain_m3_s, delay_steps)` with two positive
gains in m³/s and an integer delay from 0 to 4. On the noisy commissioning traces in the check,
identify the delay exactly and each gain within 15%. Estimate from the supplied samples.

### PID

In `process_control/pid.py`, implement `PID(limits, initial_speed, dt_s, *, kp, ki, kd, filter_s)`
with defaults for all four tuning keywords. `filter_s` is a positive time constant in seconds.
`step(level_m, target_m, *, manual=None) -> Speed` returns two drive fractions. With zero
gains the corresponding terms are disabled. P and I respond to target minus measurement.
D acts on filtered measurement change. A setpoint-only change introduces no derivative kick.
With only D active (`kd=9`, `filter_s=60`), a 0.12 m rise in a 30 s sample must reduce each
speed by 0.002–0.034 and decay to within 0.002 of the original speed after 20 steady samples.
With only I active (`ki=0.002`), a persistent 0.06 m error must increase each speed by at
least 0.015 over eight samples from the first response.

Respect amplitude and slew limits in both modes. After at least 145 samples saturated at one bound,
a stable opposite error of 0.11 m must move both drives at least 0.035 away from that bound within
three samples with the check's gains (`kp=1.1, ki=0.004, kd=0`, 30 s). If `manual` is a pair of
speeds, move toward it subject to the same limits. The first subsequent automatic output equals the
last manual output. Use a stabilizing default tuning across the supported delays.

### MPC

In `process_control/mpc.py`, implement `MPC(model, limits, *, dt_s, area_m2, head_scale_m, pump_kw)`
and `propose(sample) -> Plan`. Use `python-control` for a discrete plant model or for control design
and CasADi for the constrained solve. A nonlinear predictor and a local linear predictor are both
reasonable starting points. The model is the identification result. Use the measured level and the
known previous speeds. Do not read the simulated true plant or its future measurements.

`Sample` has a tick, level, sensor quality, target, previous applied speed pair, four applied pairs in
oldest-first order, and a 24-load forecast from the current interval. `Load` has demand, external inlet
and price. A successful `Plan` contains the sample's tick, `status="ok"`, 24 speed pairs for intervals
`k` through `k+23`, and the 24 corresponding **ending** levels. All planned levels and drive moves
must satisfy the bounds including the move from `sample.previous`. In the forecast probe, the
trajectory must agree with the identified nonlinear plant within 0.05 m for the first six moves and
0.12 m after that. Use `status="infeasible"` when
the forecast admits no feasible move sequence, or `status="error"` for a failed solve with unknown
feasibility. Those plans can carry empty trajectories. `elapsed_s` is the time from dispatch to reply
in seconds. The runtime that dispatches the solve may attach this measurement to the returned plan.

Penalize tariff-weighted energy, track the target and account for wear and terminal water inventory.
With a sustained premium window imminent and all else held equal, increase total planned drive use
in the five preceding cheap samples compared with an entirely cheap horizon. The paired replay must
show that this foresight reduces the actual bill.

### Supervision and authority

In `process_control/supervisor.py`, implement `Supervisor(pid, limits, deadline_s)` and
`step(sample, plan, *, manual=None, reset=False) -> Decision`. `plan` is the reply already
available for the tick, or `None`. The method must return the current sample's command without
waiting for an optimizer. `Decision.speed` is a two-drive command and `Decision.mode` is
`"safe"`, `"manual"`, `"mpc"` or `"pid"`.

1. A false quality flag, non-finite measurement, or measurement outside [0, 3] m immediately
   latches safe mode before any other input is acted on. Move each drive toward zero by up to
   `max_step` per sample, stopping at zero. Keep safe mode until `reset=True` on a good sensor
   sample. A simulated stop can let the level fall when demand continues.
2. With a healthy sensor and no latch, honor a manual request under the drive limits.
3. Otherwise accept a current-tick plan with `status="ok"` and finite
   `0 <= elapsed_s <= deadline_s`. Validate both complete horizons for length, finite values,
   level bounds, speed bounds and slew. Apply the first move.
4. Otherwise use PID immediately. When PID takes over from manual or MPC, start at the last applied
   speed. Use measurement feedback after that first sample.

Keep a busy optimizer outside the sample path. In live timing, create a current-tick snapshot,
allow a solver reply only until the deadline, and call the supervisor with `None` when the slot
closes. A late result must never be reused as a fresh command. For repeatable economics runs,
use virtual time (on-time successful solves) and exercise deadline cases separately with scripted
replies. Treat `deadline_s=0.1` as a lab compute budget within the 30 s plant sample.

### Comparison

In `process_control/compare.py`, implement `compare(config, limits, model, scenario) -> dict`.
Return keys `pid` and `mpc`, each with `rmse_m`, `violation_samples`, `cost`, `energy_kwh` and
`travel`. Start fresh for each controller and use the same loads, sensor seed, initial conditions
and default PID tuning. In the PID run supply no optimizer plan. In the MPC run pass on-time
plans to the same supervisor. Use the fixture's true levels only for scoring.

| Field | Calculation |
|---|---|
| `rmse_m` | Root mean squared error of ending true level against target, in m. |
| `violation_samples` | Count each sample once if ending true level, command speed or command slew from the last applied speed breaches its bounds. Allow the same numeric tolerance as above. |
| `cost`, `energy_kwh` | Sum `energy_kwh * price_per_kwh` per interval, and sum `energy_kwh` separately. |
| `travel` | Sum the absolute change in each applied drive fraction from the previous applied value, starting at `scenario.initial_speed`. This is a wear proxy. |

Expose `python -m process_control.compare --seed N` with default seed 20. Print the two scorecards
as JSON. Commission and compare on the default fixture for this command. `make control-demo`
runs it with the fixture on the import path.

## Your task

1. Inspect the step capture. Put command and level on the same time axis before fitting. Check that both drives moved and that you can see the response through the noise.
2. Fit the gains and delay and check the model on a second commissioning capture. Explain what error would show up if you paired each level change with the wrong command.
3. Build PID, exercise manual takeover, and reverse the error after a long stretch at each bound. Add a level-noise trace and compare the derivative response before and after filtering.
4. Predict a horizon with delayed commands before adding the optimizer. Check the plant units, then add hard move and level bounds. Compare plans with the same current price but different future prices.
5. Test command authority with a scripted solver. Give it a valid reply, then a stale one, an infeasible one, and no reply by the deadline. Drop the sensor while a manual request is active and show the stop and reset.
6. Replay the same disturbances with both controllers, keeping their initial conditions and seeds fixed. Compare both the cost and finishing level before attributing a difference to the controller.

## How you will know you are done

`make check-20` fits from unseen commissioning captures and runs seeded closed-loop trials with changed
delays, pump gains, tariffs and loads. In the paired trials both controllers must have zero violations.
PID RMSE must be at most 0.15 m, MPC at most 0.18 m, and both must finish within 0.13 m of the target.
MPC must run on at least 90% of the MPC trial and cost less than your own PID on each trial, with at
least 2% mean relative savings. The scorecard must agree with the replay and repeat from a fresh run.
Separate tests cover saturated PID recovery, transfer and derivative filtering, infeasible plans, a faulty
sensor, and same-sample fallback. The drive and level claims apply to these replays.

For an install that only needs this module's dependencies, run
`uv run --locked --only-group dev --only-group control pytest checks/test_m20_process_control.py`.

## When it breaks

Run `make incident N=20`. Inez reports that the level oscillates every afternoon after an outlet valve
replacement. In `.incidents/m20` read `ticket.txt` and run `python3 replay.py afternoon.csv > trial.csv`.
Use the bench sheet and the manual-to-auto transition to work out what changed. Repair `valve.json`
and repeat the same command. Keep the replay and input capture intact.

Write **Impact**, **Timeline**, **Root cause**, **Fix** and **Prevention** in `notes/incident_m20.md`.
Under Impact include `Before range: <number> m` and `After range: <number> m` for the peak-to-peak
level over the final 30 samples. Explain when the oscillation starts, which evidence points to the
cause, and how you verified recovery. Run `make incident-check N=20`. Use `make incident-reset N=20`
to restore the sandbox and keep the note. The incident is optional and separate from the module check.

## Deliver it

Use the [pull request template](../.github/pull_request_template.md) for what changed, why, evidence,
risk and rollback. Put your recommendation in `notes/m20_control.md`. Include the paired scorecard, an
example of fallback and reset, and a decision about how much tracking error or wear you would accept
for the measured saving. A reviewer may ask how much of the saving would survive if the rinse starts
ten minutes late. The simulator rollback is to disable MPC and replay with the verified PID.

## Local versus real

| Here | At work | What changes |
|---|---|---|
| Step traces from a small tank | Approved commissioning tests with plant staff | Confirm instrument calibration, units, valve states and operating windows before analyzing a step. |
| Python solver and sample clock | PLC or DCS with a separate supervisory optimizer | Measure end-to-end timing including sensing, communications and command acceptance. Keep control available when the optimizer drops out. |
| Software latch and zero-speed state | Independently engineered protective functions | A hazard analysis determines the safe state, interlocks, independence, reset authority and proof testing. A pump stop may itself create danger. |
| Perfect load and tariff forecast | Schedule feeds and uncertain demand | Check sensitivity to late or wrong forecasts and record where the baseline still wins. |

## Your turn (walkthrough mode)

On your own, move one load peak 10 minutes later while keeping the published tariff schedule.
Replay both policies with the same changed load and noise seed. In your decision note, record the
change and what it did to tracking, bill and drive travel. Review the handoff with your mentor.

## Comprehension questions

1. Why are the applied drive speed, delivered flow and measured level tagged with different points in the sample interval?
2. Why can a drive staying inside its slew limit still suffer from windup? What evidence shows the controller recovers?
3. How can the MPC save money while increasing tracking error? How would you detect a saving that comes from ending with less water?
4. Who decides whether to resume after a bad sensor reading, and what can PID safely do while that reading is unusable?

## Hints

<details><summary>The fitted gains change when you move the start of the capture</summary>

Reconcile one interval in m³. Which applied speed could reach the tank before the ending level was
observed? How much of the difference came from inlet or demand?
</details>

<details><summary>Both drives stick at a bound when the error reverses</summary>

Log the unconstrained request, applied move and integral contribution. Check both slew and amplitude
limits. What happens to the integral while the demand asks for even more than the drive can deliver?
</details>

<details><summary>The MPC plans correctly on paper but misses tariff savings</summary>

Keep the current price fixed and change a future price. Look at the moves before the change, and then
look at remaining water after the last interval. Does the cost include the time conversion to kWh?
</details>

<details><summary>A result from the last solve arrives after you gave the drives a command</summary>

Write down three times: dispatch, slot close and arrival. Which tick owns that result? Try it with a
scripted reply and compare the first fallback command with the drive's actual last speed.
</details>

## Common traps

- Fitting the speed requested by the experiment instead of the speed the drive applied.
- Differentiating an unfiltered measurement or resetting the integral to zero at every transfer.
- Counting the rate limits after the fixture has already clipped the learner's command.
- Sending a stale solution because its first move still looks plausible.
- Comparing two different noise traces or reporting the bill without the remaining inventory.

## On a real job

Machine learning can advise on schedules or setpoints, and a soft sensor can estimate a quantity you
cannot measure directly. Validate those estimates against independent instruments, monitor uncertainty,
and give operators authority to reject advice. Keep learned models out of the independent protection
layer. An operator reset in this exercise is an explicit authorization after inspection. Use functional-safety
engineering, an independent review and site approval before any work connects to real equipment.
The lab is simulation-only.
