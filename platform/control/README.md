# The hydraulic lab

This discrete simulator models one open tank with two parallel variable-speed pumps.
It has no equipment interface. The rates, drive speeds and tariffs are synthetic.

| Symbol | Meaning | Default or units |
|---|---|---|
| `Δt`, `A`, `H` | sample interval, tank area, head scale | 30 s, 12 m², 3.5 m |
| `h[k]` | true level at the start of sample k | m |
| `g` | pump flow gains | (0.065, 0.052) m³/s |
| `r` | pump power coefficients | (3.25, 2.0) kW |
| `c[k]`, `a[k]` | commanded and applied speeds | fractions of rated speed |
| `d` | transport lag | 2 samples by default, 0–4 supported |
| `i[k]`, `w[k]` | external inlet and demand | m³/s |
| `p[k]` | tariff for the interval | currency units/kWh |

For each pump, the drive applies
`a[k] = clip(c[k], max(0, a[k-1] - max_step), min(speed_max, a[k-1] + max_step))`.
The default limits are `speed_max = 1.0` and `max_step = 0.08` per sample. The delivered
speeds in interval k are `v = a[k-d]`, including `v = a[k]` for zero delay. Before tick
zero the drives were already running at `Scenario.initial_speed`.

The pump and tank equations, with A and B indexing the two pumps, are

```text
q_pump[k] = (g_A * v_A² + g_B * v_B²) / (1 + max(h[k], 0) / H)
h[k+1] = h[k] + (Δt / A) * (q_pump[k] + i[k] - w[k])
P[k] = 0.12 * (a_A[k] + a_B[k]) + r_A * a_A[k]³ + r_B * a_B[k]³
E[k] = P[k] * Δt / 3600
cost[k] = E[k] * p[k]
```

Power is in kW and follows the applied drives immediately. Only flow is delayed.
At steady state `q_pump + i = w`. Multiplying net flow in m³/s by seconds gives the
volume change in m³. Dividing that volume by m² gives metres. Level is never clipped.
Leaving the default operating band [0.80, 1.75] m must be visible. The model omits
spill and empty-tank physics, so levels outside the band are diagnostic.

`Tank.sample()` gives the start-of-interval measurement, with seeded Gaussian noise
(standard deviation 0.003 m by default). Bad ticks carry a `NaN` level and a false
quality flag. Reading a sample does not advance the tank or draw noise.
`Sample.history` contains four previous applied speeds, oldest first.
`Sample.forecast` contains 24 loads from this interval onward and repeats the last
load past the end. It is a perfect forecast for this exercise.
`Tank.advance(command)` uses one load interval and returns a `Row` with the ending true
level, the three different speeds, flow and energy for that interval.

`step_test(config, limits, seed)` returns open-loop commissioning rows with separate
steps on both drives. The before and after levels are measured, the speeds are applied,
and the inlet and demand for each interval are known. `demo_scenario()` gives an example
with two tariff windows and changing loads. Neither exercise needs a running service.

Run `make control-steps` for the commissioning CSV. For an open-loop trace, run
`python3.12 platform/control/hydraulic_lab.py open-loop` or `make control-sim-docker`.
