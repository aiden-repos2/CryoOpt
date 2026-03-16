# GLD-003 · Nested synthetic radiation shields

This golden case checks two diffuse-gray radiation contributions and their
stage-by-stage aggregation. A 300 K boundary encloses a refrigerated 100 K
shield, which encloses a refrigerated 10 K shield.

Every surface is synthetic, black, one square metre, and has unit view factor.
The capacity records are also synthetic constants. The case is deliberately
simple enough to reproduce from the Stefan–Boltzmann equation without using
CryoOpt as its own oracle.

Expected behavior:

- contributions are ordered by stable contribution ID;
- the warm stage receives ambient radiation and emits toward the cold stage;
- both stages are complete, applicable, feasible, and above reserve;
- the warm stage is the primary bottleneck;
- the passive ledger conserves exactly and emits no diagnostics.

Run only this case with:

```shell
pytest -q tests/golden/test_gld_003_radiation.py
```

This fixture makes no claim about real shield emissivity or refrigerator
performance.
