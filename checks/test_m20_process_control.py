"""Module 20: process control on paired, deterministic hydraulic replays."""

from __future__ import annotations

import json
import math
import random
from dataclasses import replace
from importlib import import_module
from types import SimpleNamespace

import pytest
from conftest import ROOT, ok, py, tail

TOL = 1e-7
DEADLINE = 0.1


@pytest.fixture(scope="module")
def lab(tmp_path_factory):
    with pytest.MonkeyPatch.context() as env:
        env.syspath_prepend(str(ROOT / "platform/control"))
        # Small sparse solves are faster and more reproducible with one BLAS thread.
        env.setenv("OPENBLAS_NUM_THREADS", "1")
        env.setenv("OMP_NUM_THREADS", "1")
        env.setenv("MPLCONFIGDIR", str(tmp_path_factory.mktemp("m20-mpl")))
        yield import_module("hydraulic_lab")


def learner(file, symbol):
    ok((ROOT / f"process_control/{file}.py").is_file(),
       f"Missing process_control/{file}.py. The module 20 contract describes {symbol}.")
    try:
        module = import_module(f"process_control.{file}")
    except ModuleNotFoundError as exc:
        if exc.name in {"numpy", "control", "casadi", "do_mpc"}:
            ok(False, f"{exc.name} could not be imported. Install the module 20 dependencies (see the guide).")
        raise
    exported = getattr(module, symbol, None)
    ok(callable(exported), f"process_control/{file}.py must provide {symbol} so the fixture can call it.")
    return exported


@pytest.fixture(scope="module")
def identify(lab):
    return learner("identify", "identify")


@pytest.fixture(scope="module")
def pid_factory(lab):
    return learner("pid", "PID")


@pytest.fixture(scope="module")
def mpc_factory(lab):
    return learner("mpc", "MPC")


@pytest.fixture(scope="module")
def supervisor_factory(lab):
    return learner("supervisor", "Supervisor")


@pytest.fixture(scope="module")
def work(identify, pid_factory, mpc_factory, supervisor_factory):
    return SimpleNamespace(
        identify=identify, PID=pid_factory, MPC=mpc_factory, Supervisor=supervisor_factory,
        compare=learner("compare", "compare"),
    )


def fit(lab, identify, config, limits, seed):
    initial = (0.74, 0.74)
    return identify(
        lab.step_test(config, limits, seed),
        dt_s=config.dt_s,
        area_m2=config.area_m2,
        head_scale_m=config.head_scale_m,
        initial_speed=initial,
    )


def optimizer(mpc_factory, model, limits, config):
    return mpc_factory(
        model, limits, dt_s=config.dt_s, area_m2=config.area_m2,
        head_scale_m=config.head_scale_m, pump_kw=config.pump_kw,
    )


def bounded(speed, previous, limits, context):
    ok(len(speed) == 2 and all(math.isfinite(u) for u in speed),
       f"{context}: return two finite pump speeds so each drive has a usable command.")
    ok(all(-TOL <= u <= limits.speed_max + TOL for u in speed),
       f"{context}: command outside the supplied speed bounds. The drive limiter cannot replace command validation.")
    ok(all(abs(u - old) <= limits.max_step + TOL for u, old in zip(speed, previous)),
       f"{context}: command exceeds the per-sample slew limit. Abrupt drive changes add mechanical stress.")


@pytest.mark.parametrize("delay,gains,seed", [
    (0, (0.054, 0.059), 9101),
    (3, (0.071, 0.046), 9102),
    (4, (0.059, 0.056), 9103),
])
def test_identify_from_measured_steps(lab, identify, delay, gains, seed):
    config = lab.PlantConfig(delay_steps=delay, pump_gain_m3_s=gains, noise_sd_m=0.0025)
    result = fit(lab, identify, config, lab.Limits(), seed)
    ok(isinstance(result, lab.Model) and result.delay_steps == delay,
       "The estimated transport delay did not match this commissioning trace. "
       "Wrong alignment tells the controller the pumps affect the level in the wrong interval.")
    ok(len(result.pump_gain_m3_s) == 2 and all(
        abs(got - real) <= 0.15 * real for got, real in zip(result.pump_gain_m3_s, gains)
    ), "The two identified pump gains must be within 15% on varied noisy step tests. "
       "Pump response differs between drives and changes with head.")


def test_pid_integrator_recovers_after_long_saturation(lab, pid_factory):
    limits = lab.Limits(speed_max=0.86, max_step=0.053)
    for direction in (1, -1):
        previous = (0.52, 0.64)
        pid = pid_factory(limits, previous, 30.0, kp=1.1, ki=0.004, kd=0.0, filter_s=60.0)
        for tick in range(145):
            speed = pid.step(1.2 - direction * 0.8, 1.2)
            bounded(speed, previous, limits, f"PID saturation sample {tick}")
            previous = speed
        end = limits.speed_max if direction > 0 else 0.0
        ok(all(abs(u - end) <= TOL for u in previous),
           "Persistent error must drive both pumps to the requested operating bound.")
        for tick in range(3):
            speed = pid.step(1.2 + direction * 0.11, 1.2)
            bounded(speed, previous, limits, f"PID recovery sample {tick}")
            previous = speed
        ok(all(direction * (end - u) >= 0.035 for u in previous),
           "Reversing the error after long saturation must move both drives at least 0.035 "
           "away from the old bound in three samples. A wound-up integrator delays recovery.")


def test_pid_integrates_and_filters_measured_derivative(lab, pid_factory):
    limits = lab.Limits()
    initial = (0.57, 0.63)
    integral = pid_factory(limits, initial, 30.0, kp=0.0, ki=0.002, kd=0.0, filter_s=60.0)
    first = integral.step(1.2, 1.26)
    last = first
    for _ in range(8):
        last = integral.step(1.2, 1.26)
    ok(all(u - old >= 0.015 for u, old in zip(last, first)),
       "A small persistent error must accumulate in integral-only control to remove steady offset.")

    derivative = pid_factory(limits, initial, 30.0, kp=0.0, ki=0.0, kd=9.0, filter_s=60.0)
    derivative.step(1.2, 1.2)
    target_change = derivative.step(1.2, 1.42)
    ok(tuple(target_change) == pytest.approx(initial, abs=TOL),
       "A setpoint-only change must not cause derivative kick while the measurement is still.")
    speed = derivative.step(1.32, 1.42)
    kick = [old - u for u, old in zip(speed, initial)]
    ok(all(0.002 < value < 0.034 for value in kick),
       "A rising measurement must produce a damped derivative response. "
       "Ignoring derivative or passing the raw difference fails for noisy sensors.")
    for _ in range(20):
        speed = derivative.step(1.32, 1.42)
    ok(tuple(speed) == pytest.approx(initial, abs=0.002),
       "The derivative contribution must decay once the measured level stops changing.")


def test_pid_manual_transfer(lab, pid_factory):
    limits = lab.Limits(speed_max=0.84, max_step=0.043)
    previous = (0.49, 0.63)
    pid = pid_factory(limits, previous, 30.0)
    for tick in range(12):
        speed = pid.step(1.24 - tick * 0.007, 1.4, manual=(0.71, 0.31))
        bounded(speed, previous, limits, "Manual command")
        previous = speed
    ok(tuple(previous) == pytest.approx((0.71, 0.31), abs=TOL),
       "Manual mode should reach the operator's requested speeds independently.")
    auto = pid.step(1.16, 1.4)
    ok(tuple(auto) == pytest.approx(previous, abs=TOL),
       "The first automatic command must match the last applied manual command. "
       "A rate-limited jump still changes the operator's output during transfer.")


@pytest.mark.parametrize("fault", [
    "missing", "stale", "late", "infeasible", "error", "nan_time",
    "short", "speed", "slew", "level", "nan_level",
])
def test_rejects_bad_plan_in_same_sample(lab, pid_factory, supervisor_factory, fault):
    limits = lab.Limits(max_step=0.055)
    tank = lab.Tank(lab.PlantConfig(), limits, lab.demo_scenario(seed=431))
    base = tank.sample()
    sample = replace(base, tick=13, level_m=1.29)
    pid = pid_factory(limits, sample.previous, 30.0)
    supervisor = supervisor_factory(pid, limits, deadline_s=DEADLINE)
    speeds = (sample.previous,) * lab.HORIZON
    levels = (sample.target_m,) * lab.HORIZON
    plan = lab.Plan(sample.tick, "ok", speeds, levels, DEADLINE / 2)
    # Put invalid future moves at the end. First moves alone cannot certify a horizon.
    changes = {
        "missing": None,
        "stale": replace(plan, tick=sample.tick - 1),
        "late": replace(plan, elapsed_s=DEADLINE + 0.001),
        "infeasible": replace(plan, status="infeasible"),
        "error": replace(plan, status="error"),
        "nan_time": replace(plan, elapsed_s=math.nan),
        "short": replace(plan, speeds=speeds[:-1]),
        "speed": replace(plan, speeds=speeds[:-1] + ((limits.speed_max + 0.01, 0.74),)),
        "slew": replace(plan, speeds=speeds[:-1] + ((0.50, 0.74),)),
        "level": replace(plan, levels_m=levels[:-1] + (limits.level_min_m - 0.01,)),
        "nan_level": replace(plan, levels_m=levels[:-1] + (math.nan,)),
    }
    decision = supervisor.step(sample, changes[fault])
    expected = pid_factory(limits, sample.previous, 30.0).step(sample.level_m, sample.target_m)
    ok(decision.mode == "pid" and tuple(decision.speed) == pytest.approx(expected, abs=TOL),
       f"With a {fault} optimizer reply and a healthy sensor, the PID must supply the current sample. "
       "Reusing the rejected move lets a solver failure escape to the drives.")
    bounded(decision.speed, sample.previous, limits, f"Fallback for {fault}")


@pytest.mark.parametrize("sensor_ok,level", [(False, 1.26), (True, math.nan), (True, 3.2)])
def test_sensor_loss_latches_safe_and_requires_human_reset(lab, pid_factory, supervisor_factory, sensor_ok, level):
    limits = lab.Limits(max_step=0.05)
    scenario = replace(lab.demo_scenario(seed=195), initial_speed=(0.49, 0.67))
    tank = lab.Tank(lab.PlantConfig(), limits, scenario)
    supervisor = supervisor_factory(pid_factory(limits, scenario.initial_speed, 30.0), limits, DEADLINE)
    sample = tank.sample()
    proposed = (0.46, 0.64)
    plan = lab.Plan(0, "ok", (proposed,) * lab.HORIZON, (1.25,) * lab.HORIZON)
    accepted = supervisor.step(sample, plan)
    ok(accepted.mode == "mpc" and tuple(accepted.speed) == pytest.approx(proposed, abs=TOL),
       "A healthy sensor and a valid on-time plan must allow MPC to command the first move.")
    tank.advance(accepted.speed)
    sample = replace(tank.sample(), sensor_ok=sensor_ok, level_m=level)
    expected = tuple(max(0, last - limits.max_step) for last in sample.previous)
    decision = supervisor.step(sample, replace(plan, tick=sample.tick), manual=(0.9, 0.9), reset=True)
    ok(decision.mode == "safe" and tuple(decision.speed) == pytest.approx(expected, abs=TOL),
       "A bad level sensor must start the rate-limited stop this sample, even with manual or reset requested.")
    tank.advance(decision.speed)
    for _ in range(15):
        sample = tank.sample()
        decision = supervisor.step(sample, None, manual=(0.8, 0.82))
        expected = tuple(max(0, last - limits.max_step) for last in sample.previous)
        ok(decision.mode == "safe" and tuple(decision.speed) == pytest.approx(expected, abs=TOL),
           "A good reading after a fault must not restart the pumps. Keep ramping to zero until an operator resets.")
        tank.advance(decision.speed)
    sample = replace(tank.sample(), level_m=1.05)  # The rig has been inspected and replenished.
    decision = supervisor.step(sample, None, manual=(0.26, 0.41), reset=True)
    ok(decision.mode == "manual" and tuple(decision.speed) == pytest.approx((0.05, 0.05), abs=TOL),
       "On a healthy sample, operator reset must release the latch and keep the manual moves within the slew limit.")


def test_operator_can_take_over_and_pid_tracks_accepted_mpc(lab, pid_factory, supervisor_factory):
    limits = lab.Limits()
    scenario = replace(lab.demo_scenario(seed=81), initial_speed=(0.63, 0.72))
    tank = lab.Tank(lab.PlantConfig(), limits, scenario)
    supervisor = supervisor_factory(pid_factory(limits, scenario.initial_speed, 30.0), limits, DEADLINE)
    sample = tank.sample()
    plan = lab.Plan(0, "ok", ((0.68, 0.76),) * lab.HORIZON, (1.25,) * lab.HORIZON, DEADLINE)
    decision = supervisor.step(sample, plan, manual=(0.59, 0.69))
    ok(decision.mode == "manual" and tuple(decision.speed) == pytest.approx((0.59, 0.69), abs=TOL),
       "A valid optimizer result must not take control away from a healthy manual operator.")
    tank.advance(decision.speed)
    sample = tank.sample()
    accepted = replace(plan, tick=sample.tick, speeds=((0.64, 0.75),) * lab.HORIZON)
    decision = supervisor.step(sample, accepted)
    ok(decision.mode == "mpc", "Accept a valid plan arriving exactly at the deadline after manual releases.")
    tank.advance(decision.speed)
    sample = tank.sample()
    decision = supervisor.step(sample, None)
    ok(decision.mode == "pid" and tuple(decision.speed) == pytest.approx(sample.previous, abs=TOL),
       "After MPC loses authority, PID must take over at the last applied speeds in the very next sample.")


@pytest.mark.timeout(30)
def test_mpc_forecast_affects_action_and_infeasible_is_reported(lab, identify, mpc_factory):
    limits = lab.Limits()
    config = lab.PlantConfig(delay_steps=3)
    model = fit(lab, identify, config, limits, 1299)
    cheap, dear = lab.Load(0.055, 0.003, 0.075), lab.Load(0.055, 0.003, 0.82)
    samples = []
    for loads in [(cheap,) * 5 + (dear,) * 19, (cheap,) * lab.HORIZON]:
        sample = lab.Tank(config, limits, lab.Scenario(loads, 630, initial_level_m=1.18)).sample()
        plan = optimizer(mpc_factory, model, limits, config).propose(sample)
        check_plan(lab, plan, sample, limits)
        actual = replace(config, delay_steps=model.delay_steps, pump_gain_m3_s=model.pump_gain_m3_s)
        prediction = lab.Tank(actual, limits, lab.Scenario(loads, 630, sample.level_m, sample.previous))
        for k, (speed, level) in enumerate(zip(plan.speeds, plan.levels_m)):
            simulated = prediction.advance(speed).level_m
            tolerance = 0.05 if k < 6 else 0.12
            ok(abs(level - simulated) <= tolerance,
               f"Predicted level at move {k + 1} does not match the response to the proposed speeds. "
               "A horizon with plausible numbers but no delayed tank dynamics cannot establish feasibility.")
        samples.append(sum(sum(pair) for pair in plan.speeds[:5]))
    ok(samples[0] > samples[1] + 0.06,
       "A future tariff increase should raise pump use before the expensive window, "
       "with identical current price, load, and measured level.")

    loads = (lab.Load(0.60, 0.0, 0.1),) * lab.HORIZON
    sample = lab.Tank(config, limits, lab.Scenario(loads, 17, initial_level_m=0.85)).sample()
    plan = optimizer(mpc_factory, model, limits, config).propose(sample)
    ok(plan.status == "infeasible" and plan.tick == sample.tick,
       "An impossible forecast must return an infeasible plan for this tick. "
       "The supervisor needs to distinguish an empty feasible set from a usable move.")


def check_plan(lab, plan, sample, limits):
    ok(isinstance(plan, lab.Plan) and plan.tick == sample.tick and plan.status == "ok",
       f"The feasible sample at tick {sample.tick} needs a successful, current plan.")
    ok(len(plan.speeds) == len(plan.levels_m) == lab.HORIZON,
       "Return the full speed and level horizons so the supervisor can check the proposed moves.")
    previous = sample.previous
    for k, (speed, level) in enumerate(zip(plan.speeds, plan.levels_m)):
        bounded(speed, previous, limits, f"MPC horizon move {k} at tick {sample.tick}")
        ok(limits.level_min_m - TOL <= level <= limits.level_max_m + TOL,
           "Predicted levels must stay within the supplied operating band across the horizon.")
        previous = speed


def scenario_for(lab, seed, n, start, windows):
    rng = random.Random(seed)
    loads = []
    for tick in range(n):
        demand = 0.054 + 0.006 * math.sin((tick + start) / 7) + rng.uniform(-0.0018, 0.0018)
        demand += 0.004 if start + 11 <= tick < start + 23 else 0.0
        inlet = 0.005 + 0.002 * math.sin((tick + start) / 19)
        tariff = 0.73 if any(lo <= tick < hi for lo, hi in windows) else 0.08
        loads.append(lab.Load(demand, inlet, tariff))
    return lab.Scenario(tuple(loads), seed, 1.27, (0.75, 0.73), 1.28)


def replay(lab, work, config, limits, model, scenario, *, use_mpc):
    tank = lab.Tank(config, limits, scenario)
    supervisor = work.Supervisor(work.PID(limits, scenario.initial_speed, config.dt_s), limits, DEADLINE)
    mpc = optimizer(work.MPC, model, limits, config) if use_mpc else None
    rows, modes = [], []
    for tick in range(len(scenario.loads)):
        sample = tank.sample()
        plan = mpc.propose(sample) if mpc is not None else None
        if plan is not None and plan.status == "ok":
            check_plan(lab, plan, sample, limits)
            # The fault tests exercise the deadline. All solves in this replay receive the same virtual clock.
            plan = replace(plan, elapsed_s=DEADLINE / 2)
        decision = supervisor.step(sample, plan)
        bounded(decision.speed, sample.previous, limits, f"{decision.mode} move at tick {tick}")
        row = tank.advance(decision.speed)
        ok(limits.level_min_m - TOL <= row.level_m <= limits.level_max_m + TOL,
           f"{decision.mode} let the actual level leave the operating band at tick {tick}. "
           "A feasible predicted trajectory alone does not keep a mismatched tank in bounds.")
        rows.append(row)
        modes.append(decision.mode)
    ok(modes.count("mpc" if use_mpc else "pid") >= 0.90 * len(rows),
       "The benchmark must exercise its named controller on at least 90% of the samples.")
    return rows


def metrics(rows, scenario, limits):
    last = scenario.initial_speed
    travel = 0.0
    violations = 0
    for row in rows:
        travel += sum(abs(u - old) for u, old in zip(row.applied, last))
        violations += not (
            limits.level_min_m - TOL <= row.level_m <= limits.level_max_m + TOL
            and all(-TOL <= u <= limits.speed_max + TOL for u in row.command)
            and all(abs(u - old) <= limits.max_step + TOL for u, old in zip(row.command, last))
        )
        last = row.applied
    return {
        "rmse_m": math.sqrt(sum((row.level_m - row.target_m) ** 2 for row in rows) / len(rows)),
        "violation_samples": violations,
        "cost": sum(row.energy_kwh * row.price_per_kwh for row in rows),
        "energy_kwh": sum(row.energy_kwh for row in rows),
        "travel": travel,
    }


@pytest.mark.timeout(95)
def test_closed_loop_paired_scorecard_and_repeatability(lab, work):
    savings = []
    for delay, actual_delay, seed, windows in [
        (1, 1, 2719, ((20, 46), (60, 83))),
        (3, 4, 5071, ((26, 47), (67, 86))),
    ]:
        limits = lab.Limits(level_min_m=0.86, level_max_m=1.68, max_step=0.067)
        commissioned = lab.PlantConfig(delay_steps=delay, pump_gain_m3_s=(0.063, 0.054))
        actual = replace(commissioned, delay_steps=actual_delay, pump_gain_m3_s=(0.060, 0.0555))
        model = fit(lab, work.identify, commissioned, limits, seed)
        scenario = scenario_for(lab, seed, 104, delay + 3, windows)
        pid = replay(lab, work, actual, limits, model, scenario, use_mpc=False)
        mpc = replay(lab, work, actual, limits, model, scenario, use_mpc=True)
        expected = {name: metrics(rows, scenario, limits) for name, rows in [("pid", pid), ("mpc", mpc)]}
        pid_metrics, mpc_metrics = expected["pid"], expected["mpc"]
        ok(pid_metrics["rmse_m"] <= 0.15 and mpc_metrics["rmse_m"] <= 0.18,
           f"Tracking error is too high for a fair energy comparison (PID {pid_metrics['rmse_m']:.3f} m, "
           f"MPC {mpc_metrics['rmse_m']:.3f} m). The tank still has to serve its loads.")
        ok(all(abs(rows[-1].level_m - scenario.target_m) <= 0.13 for rows in [pid, mpc]),
           "Both runs must finish within 0.13 m of target. Emptying the tank hides an energy debt.")
        ok(mpc_metrics["cost"] < pid_metrics["cost"],
           "MPC must cost less than your own PID on each paired replay while remaining within the operating band.")
        savings.append(1 - mpc_metrics["cost"] / pid_metrics["cost"])
        if delay == 1:
            report = work.compare(actual, limits, model, scenario)
            repeated = work.compare(actual, limits, model, scenario)
            for name, score in expected.items():
                got = {key: report.get(name, {}).get(key) for key in score}
                again = {key: repeated.get(name, {}).get(key) for key in score}
                ok(got == pytest.approx(score, rel=1e-6, abs=1e-7),
                   f"The {name} scorecard must report error, cost, energy, violations and travel "
                   "from the same controller replay. A plausible summary can hide a real limit violation.")
                ok(again == pytest.approx(got, rel=1e-8, abs=1e-8),
                   "The same run must produce the same metrics. Use fresh state for each paired replay.")
    ok(sum(savings) / len(savings) >= 0.02,
       "Average paired savings must reach 2% so numerical noise cannot pass for a cost benefit.")


def test_compare_cli_smoke(lab):
    learner("compare", "compare")
    result = py(
        ["-m", "process_control.compare", "--seed", "621"],
        env={"PYTHONPATH": f"{ROOT / 'platform/control'}:{ROOT}", "MPLBACKEND": "Agg"},
        timeout=25,
    )
    ok(result.returncode == 0,
       "The paired replay must run through python -m process_control.compare --seed N.\n" + tail(result))
    try:
        report = json.loads(result.stdout)
    except ValueError:
        ok(False, "The comparison CLI must print a JSON scorecard so the results can be recorded.")
    ok(isinstance(report, dict) and all(
        isinstance(report.get(mode), dict)
        and {"rmse_m", "violation_samples", "cost", "energy_kwh", "travel"} <= report[mode].keys()
        for mode in ("pid", "mpc")
    ), "Both controllers need a complete scorecard in the CLI output.")
