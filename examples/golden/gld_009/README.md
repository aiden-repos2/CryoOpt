# GLD-009: Catalog Applicability and Blocking

GLD-009 separates failures that occur before analysis from applicability limits
discovered after a record resolves.

- `catalog.json` is a synthetic user-supplied snapshot. Its manifest is
  `unreviewed`; a permitted entry means only that the registry permits its use.
- The project references the permitted capacity record in two scenarios. The
  applicable control matches its baseline configuration. The second scenario
  deliberately uses a different operating configuration.
- The golden test substitutes the quarantined record reference into an immutable
  copy of the project to exercise the blocked resource path. No fallback record
  may be selected.

The layers have different outcomes:

| Layer | Case | Required label |
|---|---|---|
| Resource/validation | registry absent | `resource_error` / `CATALOG_RESOLUTION_UNAVAILABLE` |
| Resource/validation | record quarantined | `resource_error` / `CAT_RECORD_QUARANTINED` |
| Analysis | matching permitted record | `complete`, `applicable`, `feasible` |
| Analysis | mismatched permitted record | `complete`, `screening_only`, feasibility `unavailable` |

Resource errors produce no validated project snapshot or input fingerprint and
must never enter analysis. A configuration mismatch is different: its numeric
capacity and margin remain visible, but feasibility, reserve metrics, and
bottleneck rank are withheld.

The catalog content hash is an opaque synthetic fixture pin, not a publication
or evidence claim. This case checks exact manifest/trace metadata equality; it
does not claim resource-byte or canonical-payload hash verification, which
belongs to the catalog-loading boundary. See `DERIVATION.md` for the exact
expected diagnostics and calculation results.
