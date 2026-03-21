# GLD-005 · Deterministic overload

This golden case checks exact overload and system-status propagation. Two fixed
loads sum to 12 W on a cold stage whose total-heat-lift capacity is 10 W. A
second stage receives 5 W against the same 10 W capacity.

Expected behavior:

- contribution and stage results use semantic-ID ordering;
- the cold stage has margin `-2 W`, utilization `1.2`, and reserve `-0.2`;
- the cold stage is infeasible, below reserve, and bottleneck rank 1;
- the warm stage remains feasible, meets reserve, and has rank 2;
- system feasibility is infeasible and the cold stage is the primary bottleneck;
- the empty passive-edge ledger conserves exactly and emits no diagnostics.

Run only this case with:

```shell
pytest -q tests/golden/test_gld_005_overload.py
```

All inputs are synthetic and make no physical performance claim.
