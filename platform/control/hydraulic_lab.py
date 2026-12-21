"""Deterministic, offline hydraulic lab. See README.md for the model and units."""

from __future__ import annotations

import argparse
import csv
import math
import random
import sys
from collections import deque
from dataclasses import dataclass, fields
from typing import Literal

Speed = tuple[float, float]
MAX_DELAY = 4
HORIZON = 24
TARGET_M = 1.25
SAFE_SPEED: Speed = (0.0, 0.0)


@dataclass(frozen=True)
class Limits:
    level_min_m: float = 0.80
    level_max_m: float = 1.75
    speed_max: float = 1.0
    max_step: float = 0.08


@dataclass(frozen=True)
class PlantConfig:
    dt_s: float = 30.0
    area_m2: float = 12.0
    head_scale_m: float = 3.5
    pump_gain_m3_s: Speed = (0.065, 0.052)
    pump_kw: Speed = (3.25, 2.0)
    delay_steps: int = 2
    noise_sd_m: float = 0.003


@dataclass(frozen=True)
class Load:
    demand_m3_s: float
    inlet_m3_s: float
    price_per_kwh: float


@dataclass(frozen=True)
class Sample:
    tick: int
    level_m: float
    sensor_ok: bool
    target_m: float
    previous: Speed
    history: tuple[Speed, ...]
    forecast: tuple[Load, ...]


@dataclass(frozen=True)
class Plan:
    tick: int
    status: Literal["ok", "infeasible", "error"]
    speeds: tuple[Speed, ...] = ()
    levels_m: tuple[float, ...] = ()
    elapsed_s: float = 0.0


@dataclass(frozen=True)
class Decision:
    speed: Speed
    mode: Literal["mpc", "pid", "safe", "manual"]


@dataclass(frozen=True)
class Row:
    tick: int
    level_m: float
    target_m: float
    command: Speed
    applied: Speed
    delivered: Speed
    pump_flow_m3_s: float
    demand_m3_s: float
    inlet_m3_s: float
    energy_kwh: float
    price_per_kwh: float


@dataclass(frozen=True)
class Scenario:
    loads: tuple[Load, ...]
    seed: int
    initial_level_m: float = TARGET_M
    initial_speed: Speed = (0.74, 0.74)
    target_m: float = TARGET_M
    bad_ticks: tuple[int, ...] = ()

    def forecast(self, tick: int) -> tuple[Load, ...]:
        """Current load first, with the last known load repeated beyond the run."""
        return tuple(self.loads[min(k, len(self.loads) - 1)] for k in range(tick, tick + HORIZON))


@dataclass(frozen=True)
class StepPoint:
    level_m: float
    applied: Speed
    demand_m3_s: float
    inlet_m3_s: float
    next_level_m: float


@dataclass(frozen=True)
class Model:
    pump_gain_m3_s: Speed
    delay_steps: int


def pump_flow(config: PlantConfig, level_m: float, speed: Speed) -> float:
    return sum(gain * u**2 for gain, u in zip(config.pump_gain_m3_s, speed)) / (
        1.0 + max(0.0, level_m) / config.head_scale_m
    )


def power_kw(config: PlantConfig, speed: Speed) -> float:
    return sum(0.12 * u + rated * u**3 for rated, u in zip(config.pump_kw, speed))


def next_level(config: PlantConfig, level_m: float, net_flow_m3_s: float) -> float:
    return level_m + config.dt_s / config.area_m2 * net_flow_m3_s


class Tank:
    def __init__(self, config: PlantConfig, limits: Limits, scenario: Scenario):
        if not isinstance(config.delay_steps, int) or not 0 <= config.delay_steps <= MAX_DELAY:
            raise ValueError("Transport delay must be a whole number from zero to MAX_DELAY samples.")
        if not scenario.loads:
            raise ValueError("Supply at least one load sample.")
        if len(scenario.initial_speed) != 2 or not all(
            0 <= speed <= limits.speed_max for speed in scenario.initial_speed
        ):
            raise ValueError("Initial drive speeds must be inside the actuator limits.")
        self.config = config
        self.limits = limits
        self.scenario = scenario
        self.tick = 0
        self.level_m = scenario.initial_level_m
        self._history = deque([scenario.initial_speed] * MAX_DELAY, maxlen=MAX_DELAY)
        rng = random.Random(scenario.seed)
        self._noise = tuple(rng.gauss(0.0, config.noise_sd_m) for _ in range(len(scenario.loads) + 1))

    @property
    def measurement_m(self) -> float:
        return self.level_m + self._noise[self.tick]

    def sample(self) -> Sample:
        good = self.tick not in self.scenario.bad_ticks
        return Sample(
            self.tick, self.measurement_m if good else math.nan, good, self.scenario.target_m,
            self._history[-1], tuple(self._history), self.scenario.forecast(self.tick),
        )

    def advance(self, command: Speed) -> Row:
        if len(command) != 2 or not all(map(math.isfinite, command)):
            raise ValueError("Provide two finite pump speeds.")
        previous = self._history[-1]
        applied = tuple(
            min(self.limits.speed_max, old + self.limits.max_step,
                max(0.0, old - self.limits.max_step, new))
            for old, new in zip(previous, command)
        )
        delay = self.config.delay_steps
        delivered = self._history[-delay] if delay else applied
        load = self.scenario.loads[self.tick]
        flow = pump_flow(self.config, self.level_m, delivered)
        self.level_m = next_level(self.config, self.level_m, flow + load.inlet_m3_s - load.demand_m3_s)
        row = Row(
            self.tick, self.level_m, self.scenario.target_m, tuple(command), applied, delivered, flow,
            load.demand_m3_s, load.inlet_m3_s,
            power_kw(self.config, applied) * self.config.dt_s / 3600.0, load.price_per_kwh,
        )
        self._history.append(applied)
        self.tick += 1
        return row


def step_test(config: PlantConfig, limits: Limits, seed: int = 20) -> tuple[StepPoint, ...]:
    """An open-loop commissioning capture with separate steps on the two drives."""
    load = Load(0.050, 0.003, 0.10)
    scenario = Scenario((load,) * 84, seed)
    tank = Tank(config, limits, scenario)
    low_a, low_b = scenario.initial_speed
    points = []
    for tick in range(len(scenario.loads)):
        speed = (
            low_a + (0.19 if 8 <= tick < 26 else -0.18 if 48 <= tick < 61 else 0.0),
            low_b + (0.17 if 32 <= tick < 47 else -0.16 if 64 <= tick < 79 else 0.0),
        )
        before = tank.measurement_m
        row = tank.advance(speed)
        points.append(StepPoint(before, row.applied, load.demand_m3_s, load.inlet_m3_s, tank.measurement_m))
    return tuple(points)


def demo_scenario(n: int = 132, seed: int = 20) -> Scenario:
    rng = random.Random(seed)
    loads = tuple(
        Load(
            0.051 + 0.007 * math.sin(tick / 10) + rng.uniform(-0.0015, 0.0015),
            0.005 + 0.002 * math.cos(tick / 15),
            0.60 if 39 <= tick < 68 or 94 <= tick < 113 else 0.09,
        )
        for tick in range(n)
    )
    return Scenario(loads, seed)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run", choices=("step-test", "open-loop"))
    parser.add_argument("--seed", type=int, default=20)
    args = parser.parse_args()
    config, limits = PlantConfig(), Limits()
    if args.run == "step-test":
        writer = csv.writer(sys.stdout)
        writer.writerow(("level_m", "applied_a", "applied_b", "demand_m3_s", "inlet_m3_s", "next_level_m"))
        for point in step_test(config, limits, args.seed):
            writer.writerow((point.level_m, *point.applied, point.demand_m3_s,
                             point.inlet_m3_s, point.next_level_m))
    else:
        scenario = demo_scenario(seed=args.seed)
        tank = Tank(config, limits, scenario)
        writer = csv.writer(sys.stdout)
        speed_fields = ("command", "applied", "delivered")
        columns = [field.name for field in fields(Row) if field.name not in speed_fields]
        writer.writerow(columns + [f"{name}_{drive}" for name in speed_fields for drive in "ab"])
        for _ in scenario.loads:
            row = tank.advance(scenario.initial_speed)
            speeds = [speed for name in speed_fields for speed in getattr(row, name)]
            writer.writerow([getattr(row, name) for name in columns] + speeds)


if __name__ == "__main__":
    main()
