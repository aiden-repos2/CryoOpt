# GLD-002 Independent Derivation

**Derivation revision:** 2<br>
**Governing models:** `SM-CBL-001`, `SM-NET-001`, `SM-CAP-001`, `SM-BAL-001`
**Implementation model versions:** `1.0.0`
**Numerical policy:** `NUM-001` version 1

All calculations below were authored from the declared fixture inputs. CryoOpt
was not used to generate the expected values.

## 1. Cable topology and effective conductance

The anchors are strictly ordered in position and temperature:

| Segment | Warm node | Cold node | Length | Temperature drop |
|---:|---|---|---:|---:|
| 1 | `ambient` | `stage-50k` | 1 m | 300 − 50 = 250 K |
| 2 | `stage-50k` | `stage-4k` | 1 m | 50 − 4 = 46 K |
| 3 | `stage-4k` | `stage-100mk` | 1 m | 4 − 0.1 = 3.9 K |

For constant conductivity, constituent heat is

```text
Q = k (N m A) ΔT / L
```

where `N` is cable count and `m` is constituent multiplicity. The core has

```text
k_core (N m A) / L
  = (1 W/(m K))(2)(1)(1e-6 m²) / (1 m)
  = 2e-6 W/K.
```

The shield has

```text
k_shield (N m A) / L
  = (2 W/(m K))(2)(2)(5e-7 m²) / (1 m)
  = 4e-6 W/K.
```

The parallel constituent sum is therefore `6e-6 W/K` for each one-metre
segment.

## 2. Independent segment values

| Segment | Core heat | Shield heat | Total heat |
|---:|---:|---:|---:|
| 1 | `(2e-6)(250) = 0.0005 W` | `(4e-6)(250) = 0.001 W` | `0.0015 W` |
| 2 | `(2e-6)(46) = 0.000092 W` | `(4e-6)(46) = 0.000184 W` | `0.000276 W` |
| 3 | `(2e-6)(3.9) = 0.0000078 W` | `(4e-6)(3.9) = 0.0000156 W` | `0.0000234 W` |

Each segment contributes the negative total to its warm node and the positive
total to its cold node:

| Contribution ID | Signed warm entry | Signed cold entry |
|---|---:|---:|
| `intercept-cable-segment-001` | `ambient: -0.0015 W` | `stage-50k: +0.0015 W` |
| `intercept-cable-segment-002` | `stage-50k: -0.000276 W` | `stage-4k: +0.000276 W` |
| `intercept-cable-segment-003` | `stage-4k: -0.0000234 W` | `stage-100mk: +0.0000234 W` |

## 3. Cable-level mass and delay

The full cable length is 3 m. Core mass is

```text
m_core = (2)(1)(1e-6 m²)(3 m)(1000 kg/m³) = 0.006 kg.
```

Shield mass is

```text
m_shield = (2)(2)(5e-7 m²)(3 m)(2000 kg/m³) = 0.012 kg.
```

Thus total mass is `0.018 kg`. With phase velocity `1.5e8 m/s`, delay is

```text
delay = 3 m / (1.5e8 m/s) = 2e-8 s.
```

No attenuation metric is requested, so attenuation and RF power are absent
without a diagnostic.

## 4. Stage ledgers

At each ideal intercept, incoming cable heat is positive and heat continuing to
the next segment is negative.

### 50 K stage

```text
gross in         = 0.0015 W
gross out        = 0.000276 W
signed balance   = 0.0015 - 0.000276 = 0.001224 W
cooling required = 0.001224 W
heating required = 0 W
```

### 4 K stage

```text
gross in         = 0.000276 W
gross out        = 0.0000234 W
signed balance   = 0.000276 - 0.0000234 = 0.0002526 W
cooling required = 0.0002526 W
heating required = 0 W
```

### 100 mK stage

```text
gross in         = 0.0000234 W
gross out        = 0 W
signed balance   = 0.0000234 W
cooling required = 0.0000234 W
heating required = 0 W
```

## 5. Capacity, feasibility, and ranking

Every capacity uses `total_heat_lift`, so capacity-required equals the positive
full signed balance.

| Stage | Required | Capacity | Margin | Utilization | Reserve |
|---|---:|---:|---:|---:|---:|
| `stage-50k` | 0.001224 W | 0.002 W | 0.000776 W | 0.612 | 0.388 |
| `stage-4k` | 0.0002526 W | 0.0004 W | 0.0001474 W | 0.6315 | 0.3685 |
| `stage-100mk` | 0.0000234 W | 0.00003 W | 0.0000066 W | 0.78 | 0.22 |

All margins are positive, so every stage is `feasible`. No reserve threshold is
configured, so all reserve statuses are `not_configured`. Ranking by ascending
`(reserve_fraction, stage_id)` gives:

1. `stage-100mk`, reserve 0.22;
2. `stage-4k`, reserve 0.3685;
3. `stage-50k`, reserve 0.388.

The primary bottleneck is therefore `stage-100mk`.

## 6. Conservation

Each passive contribution closes independently:

```text
segment 1: -0.0015 + 0.0015       = 0 W
segment 2: -0.000276 + 0.000276   = 0 W
segment 3: -0.0000234 + 0.0000234 = 0 W
```

The complete passive residual is exactly 0 W. The largest absolute passive
ledger entry is 0.0015 W, so the runtime conservation tolerance is

```text
(1e-12)(0.0015 W) = 1.5e-15 W.
```

As an external audit, the refrigerators remove

```text
0.001224 + 0.0002526 + 0.0000234 = 0.0015 W,
```

exactly matching the heat supplied by the 300 K boundary.

## 7. Exact ordering and statuses

Contribution order is `segment-001`, `segment-002`, `segment-003`. Stage order
is lexical: `stage-100mk`, `stage-4k`, `stage-50k`. Capacity results use the same
stage order. Every stage and the system are `complete` and `applicable`; evidence
is `not_assessed`; diagnostics are empty.

## 8. One-cable candidate

The `single-cable` candidate changes only cable count from two to one. Every
conductive result and the mass therefore scale by one half; geometric delay and
stage capacities do not depend on count.

The candidate conductance is `3e-6 W/K`, giving:

| Segment | Baseline heat | Candidate heat | Absolute delta | Relative delta |
|---:|---:|---:|---:|---:|
| 1 | 0.0015 W | 0.00075 W | -0.00075 W | -0.5 |
| 2 | 0.000276 W | 0.000138 W | -0.000138 W | -0.5 |
| 3 | 0.0000234 W | 0.0000117 W | -0.0000117 W | -0.5 |

The candidate stage balances and capacity results are:

| Stage | Gross in | Gross out | Required | Margin | Utilization | Reserve |
|---|---:|---:|---:|---:|---:|---:|
| `stage-50k` | 0.00075 W | 0.000138 W | 0.000612 W | 0.001388 W | 0.306 | 0.694 |
| `stage-4k` | 0.000138 W | 0.0000117 W | 0.0001263 W | 0.0002737 W | 0.31575 | 0.68425 |
| `stage-100mk` | 0.0000117 W | 0 W | 0.0000117 W | 0.0000183 W | 0.39 | 0.61 |

The candidate cable mass is `0.009 kg`; delay remains `2e-8 s`. Its bottleneck
order remains 100 mK, 4 K, then 50 K. The candidate refrigerators remove

```text
0.000612 + 0.0001263 + 0.0000117 = 0.00075 W,
```

matching its 300 K boundary supply with zero passive residual.

## 9. Expected differences

All deltas use `candidate - baseline`. Capacity is unchanged at every stage.

| Stage | Required delta | Margin delta | Margin relative delta | Utilization delta | Reserve delta | Reserve relative delta |
|---|---:|---:|---:|---:|---:|---:|
| `stage-50k` | -0.000612 W | +0.000612 W | +0.788659793814433 | -0.306 | +0.306 | +0.788659793814433 |
| `stage-4k` | -0.0001263 W | +0.0001263 W | +0.856852103120760 | -0.31575 | +0.31575 | +0.856852103120760 |
| `stage-100mk` | -0.0000117 W | +0.0000117 W | +1.772727272727273 | -0.39 | +0.39 | +1.772727272727273 |

Required-load and utilization relative deltas are exactly `-0.5`. The mass
delta is `-0.009 kg` (`-0.5` relative), and the delay delta is `0 s` (`0`
relative). Optional attenuation, input-power, output-power, and lost-power
metrics are absent in both scenarios, so those cells are explicitly unavailable
and the resulting scenario diff is labeled `incomplete`.

## 10. Numerical acceptance

Watt-valued, mass, delay, tolerance, and dimensionless checks use
`rtol = 1e-12` and `atol = 1e-15`. Identifiers, topology, ordering, signs,
statuses, ranks, null fields, and empty diagnostics compare exactly. These
tolerances judge implementation agreement only and never alter runtime status.
