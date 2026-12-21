"""Unit and mass-balance checks for the hydraulic fixture."""

import math
from dataclasses import replace
from importlib import import_module
from pathlib import Path

import pytest


@pytest.fixture
def lab(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[2] / "control"))
    return import_module("hydraulic_lab")



def test_mass_balance_energy_and_drive_transport(lab):
    config = lab.PlantConfig(delay_steps=2)
    initial = (0.40, 0.65)
    load = lab.Load(0.055, 0.008, 0.61)
    tank = lab.Tank(config, lab.Limits(), lab.Scenario((load,) * 3, 72, initial_speed=initial))
    commands = ((1.8, -0.4), (1.8, -0.4), (0.25, 0.79))
    applied = ((0.48, 0.57), (0.56, 0.49), (0.48, 0.57))
    delivered = (initial, initial, applied[0])
    before = tank.level_m
    for cmd, drive, at_tank in zip(commands, applied, delivered):
        row = tank.advance(cmd)
        assert row.applied == pytest.approx(drive)
        assert row.delivered == pytest.approx(at_tank)
        flow = (0.065 * at_tank[0] ** 2 + 0.052 * at_tank[1] ** 2) / (1 + before / 3.5)
        assert row.pump_flow_m3_s == pytest.approx(flow)
        assert 12 * (row.level_m - before) == pytest.approx(30 * (flow + 0.008 - 0.055))
        power = 0.12 * sum(drive) + 3.25 * drive[0] ** 3 + 2 * drive[1] ** 3
        assert row.energy_kwh == pytest.approx(power / 120)
        assert row.price_per_kwh == 0.61
        before = row.level_m


@pytest.mark.parametrize("delay", [0, 4])
def test_equilibrium_and_unclipped_level(lab, delay):
    config = lab.PlantConfig(delay_steps=delay, noise_sd_m=0)
    speed = (0.51, 0.83)
    level = 1.32
    inlet = 0.006
    demand = lab.pump_flow(config, level, speed) + inlet
    scenario = lab.Scenario((lab.Load(demand, inlet, 0.08),) * 20, 5, level, speed)
    tank = lab.Tank(config, lab.Limits(), scenario)
    for _ in scenario.loads:
        assert tank.advance(speed).level_m == pytest.approx(level)
    high_load = replace(scenario, loads=(lab.Load(0.40, 0, 0.08),), initial_level_m=0.84)
    tank = lab.Tank(config, lab.Limits(), high_load)
    row = tank.advance((0, 0))
    assert row.level_m < tank.limits.level_min_m
    if delay == 0:
        assert row.delivered == row.applied


def test_capture_and_noise_are_seeded_and_forecast_keeps_its_shape(lab):
    config = lab.PlantConfig()
    limits = lab.Limits()
    points = lab.step_test(config, limits, 80)
    assert lab.step_test(config, limits, 80) == points
    assert lab.step_test(config, limits, 81) != points
    assert all(first.next_level_m == second.level_m for first, second in zip(points, points[1:]))
    loads = (lab.Load(0.047, 0, 0.25), lab.Load(0.056, 0.009, 0.60))
    tank = lab.Tank(config, limits, lab.Scenario(loads, 9, bad_ticks=(1,)))
    sample = tank.sample()
    assert sample == tank.sample()
    assert sample.level_m != tank.level_m
    assert sample.forecast == (loads[0],) + (loads[1],) * (lab.HORIZON - 1)
    tank.advance(sample.previous)
    assert not tank.sample().sensor_ok
    assert math.isnan(tank.sample().level_m)


def test_drive_saturates_at_the_configured_absolute_limits(lab):
    limits = lab.Limits(speed_max=0.88, max_step=0.07)
    loads = (lab.Load(0.048, 0.003, 0.15),) * 15
    tank = lab.Tank(lab.PlantConfig(delay_steps=0), limits, lab.Scenario(loads, 3))
    for _ in loads:
        row = tank.advance((-2.0, 2.0))
        assert all(0 <= u <= limits.speed_max for u in row.applied)
    assert row.applied == (0.0, limits.speed_max)
