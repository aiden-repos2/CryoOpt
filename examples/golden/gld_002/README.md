# GLD-002 Ideal-Intercept Cable Trade Fixture

**Golden fixture ID:** `GLD-002`
**Revision:** 2<br>
**Data class:** deliberately synthetic engineering data

This fixture compares two otherwise identical cables anchored at 300 K, 50 K,
4 K, and 100 mK. The baseline has two cables and the candidate has one. Constant
properties and one-metre segments make every expected value independently
calculable without using CryoOpt as the oracle.

## Modeled system

| Object | Fixture value |
|---|---|
| Scenarios | `ideal-intercepts` (baseline, count 2); `single-cable` (candidate, count 1) |
| Nodes | `ambient` at 300 K; `stage-50k` at 50 K; `stage-4k` at 4 K; `stage-100mk` at 0.1 K |
| Cable | `intercept-cable`, ideal anchors at 0 m, 1 m, 2 m, and 3 m |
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

The baseline produces adjacent contributions of 0.0015 W, 0.000276 W, and
0.0000234 W from warm to cold. The candidate halves them. Its stage-load deltas
are therefore -0.000612 W at 50 K, -0.0001263 W at 4 K, and -0.0000117 W at
100 mK; every relative load delta is -0.5. Cable mass changes from 0.018 kg to
0.009 kg while delay remains 2e-8 s.

All stages in both scenarios are complete, applicable, feasible, and
`not_configured` for reserve status. The 100 mK stage remains the primary
bottleneck. The scenario diff is `incomplete` only because the fixture
intentionally omits optional attenuation and RF-power metrics; its stage and
mass/delay deltas remain available and fully reconciled.

[`DERIVATION.md`](DERIVATION.md) is the authoritative independent oracle. Tests
may transcribe its literal expected values but must not calculate those values by
calling CryoOpt.

## Compare the two scenarios

From the repository root:

```bash
python -m cryoopt compare examples/golden/gld_002/project.json \
  --baseline ideal-intercepts
```

The command emits the versioned scenario diff. Its documented
`incomplete` status maps to CLI exit code 6 because the optional metrics above
are unavailable; this does not suppress the available stage and cable deltas.

## Provenance

Every numerical value was constructed specifically for this open analytical
fixture. No manufacturer, laboratory, or literature data were copied. Automated
agreement establishes implementation verification only; it does not promote the
fixture or model to independently validated scientific evidence.
