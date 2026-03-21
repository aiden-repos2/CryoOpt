# GLD-007 Independent Derivation

The two scenarios differ only in `scenario_id`, descriptive text, and authored
units. Their scientific inputs convert as follows:

| Quantity | SI scenario | Alternate scenario | Canonical value |
|---|---:|---:|---:|
| Warm temperature | 300 K | 300000 mK | 300 K |
| Cold temperature | 4 K | 4000 mK | 4 K |
| Support length | 1 m | 100 cm | 1 m |
| Support area | 0.0001 m² | 1 cm² | 0.0001 m² |
| Conductivity | 0.1 W/(m K) | 100 mW/(m K) | 0.1 W/(m K) |
| Payload | 0.00104 W | 1.04 mW | 0.00104 W |
| Capacity | 0.005 W | 5 mW | 0.005 W |

The capacity-domain endpoints likewise map from 3500–4500 mK to 3.5–4.5 K.

For both scenarios:

```text
Q_support = (0.1 * 0.0001 / 1) * (300 - 4) = 0.00296 W
Q_stage   = 0.00296 + 0.00104              = 0.004 W
margin    = 0.005 - 0.004                  = 0.001 W
utilization = 0.004 / 0.005                = 0.8
reserve     = 0.001 / 0.005                = 0.2
```

With reserve threshold 0.15, both outcomes are complete, applicable, feasible,
and meet reserve. Each has bottleneck rank 1 and a zero passive-edge residual.
The conservation tolerance is `1e-12 * 0.00296 = 2.96e-15 W`.

Tests compare every normalized system field exactly, calculation records exactly,
and the independently derived numerical values with `rtol = 1e-12` and
`atol = 1e-15`.
