# GLD-003 independent derivation

The fixture uses the pinned synthetic constant

`sigma = 5.6703744191844294e-8 W m^-2 K^-4`.

For black, equal-area surfaces with `A = 1 m^2`, `F = 1`, and
`epsilon_a = epsilon_b = 1`, the diffuse-gray resistance is `1 m^-2`.
The enclosure equation therefore reduces to

`Q = sigma (T_hot^4 - T_cold^4)`.

## Component values

Ambient to warm shield:

`Q_aw = sigma (300^4 - 100^4) = 453.629953534754352 W`.

Warm to cold shield:

`Q_wc = sigma (100^4 - 10^4) = 5.66980738174251095706 W`.

Each passive contribution has ledger entries `(-Q, +Q)` at its hot and cold
nodes, so the complete passive boundary residual is exactly zero. The runtime
conservation tolerance is

`1e-12 max(Q_aw, Q_wc) = 4.53629953534754352e-10 W`.

## Warm-stage ledger and rating

- gross input: `Q_aw = 453.629953534754352 W`
- gross output: `Q_wc = 5.66980738174251095706 W`
- signed balance and cooling required:
  `Q_aw - Q_wc = 447.96014615301184104294 W`
- capacity: `500 W`
- margin: `52.03985384698815895706 W`
- utilization: `0.89592029230602368208588`
- reserve fraction: `0.10407970769397631791412`

The reserve fraction exceeds the configured `0.1` threshold. It is the smaller
of the two stage reserves, so the warm stage receives bottleneck rank 1.

## Cold-stage ledger and rating

- gross input, signed balance, and cooling required:
  `Q_wc = 5.66980738174251095706 W`
- gross output: `0 W`
- capacity: `10 W`
- margin: `4.33019261825748904294 W`
- utilization: `0.566980738174251095706`
- reserve fraction: `0.433019261825748904294`

The cold stage meets reserve and receives bottleneck rank 2.
