# GLD-010: Capacity-Basis Accounting

GLD-010 is a synthetic analytical fixture for the distinction between
`total_heat_lift` and `incremental_external_load` capacity records. It makes no
claim about a physical refrigerator.

Every scenario contains a 3 mW baseline-parasitic source and either a 2.0 mW or
2.5 mW payload. The full stage ledgers are therefore identical across the two
capacity-basis families. What changes is the meaning of the capacity record:

| Pair | Capacity record | Load counted against capacity |
|---|---|---|
| `total-a-reference` / `total-b-payload-plus` | 6 mW total heat lift | full 5.0 / 5.5 mW ledger |
| `incremental-a-reference` / `incremental-b-payload-plus` | 3 mW incremental lift | payload-only 2.0 / 2.5 mW |

The incremental scenarios classify every stage contribution explicitly. The
baseline-parasitic source is `included_in_source_baseline`; the payload is
`incremental_external`.

Scenarios can be compared within each row of the table. Capacity,
capacity-required, margin, utilization, and reserve deltas must not be compared
across the two rows because their capacity bases have different meanings. The
golden test invokes the scenario calculation across those bases and verifies
that it fails before metric rows while retaining both source outcomes.

The independent numerical oracle is in `DERIVATION.md`. Run the fixture with:

```text
pytest -q tests/golden/test_gld_010_*.py
```
