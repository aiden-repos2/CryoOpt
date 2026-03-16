# GLD-002 Ideal-Intercept Cable Fixture

**Golden fixture ID:** `GLD-002`
**Revision:** 1
**Data class:** deliberately synthetic engineering data

This fixture exercises a cable anchored at 300 K, 50 K, 4 K, and 100 mK
through the real CryoOpt project, normalization, component, stage-balance, and
system-balance path. Its constant properties and one-metre segments make every
expected value independently calculable without using CryoOpt as the oracle.

## Modeled system

| Object | Fixture value |
|---|---|
| Nodes | `ambient` at 300 K; `stage-50k` at 50 K; `stage-4k` at 4 K; `stage-100mk` at 0.1 K |
| Cable | `intercept-cable`, count 2, ideal anchors at 0 m, 1 m, 2 m, and 3 m |
| Core | multiplicity 1, area 1e-6 m², conductivity 1 W/(m K), density 1000 kg/m³ |
| Shield | multiplicity 2, area 5e-7 m², conductivity 2 W/(m K), density 2000 kg/m³ |
| Phase velocity | 1.5e8 m/s |
| Capacities | 0.002 W at 50 K; 0.0004 W at 4 K; 0.00003 W at 100 mK |
| Capacity basis | `total_heat_lift`, with exact operating/baseline identity matches |
| Reserve threshold | none |

The fixture represents ideal thermalization at every anchor. It excludes contact
resistance, connector conduction, temperature-dependent properties, and
imperfect intercepts. It is not a model of a commercial cable or refrigerator.

## Expected outcome

The cable produces three adjacent, conserved contributions. Their magnitudes are
0.0015 W, 0.000276 W, and 0.0000234 W from warm to cold. All three stage results
are complete, applicable, feasible, and `not_configured` for reserve status. The
100 mK stage is the primary bottleneck because its reserve fraction, 0.22, is
the smallest.

[`DERIVATION.md`](DERIVATION.md) is the authoritative independent oracle. Tests
may transcribe its literal expected values but must not calculate those values by
calling CryoOpt.

## Provenance

Every numerical value was constructed specifically for this open analytical
fixture. No manufacturer, laboratory, or literature data were copied. Automated
agreement establishes implementation verification only; it does not promote the
fixture or model to independently validated scientific evidence.
