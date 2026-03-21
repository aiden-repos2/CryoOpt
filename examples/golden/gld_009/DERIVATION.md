# GLD-009 Independent Applicability Derivation

**Golden fixture ID:** `GLD-009`

**Derivation revision:** 1

**Evidence classification:** synthetic

## 1. Resource and schema boundary

The project is schema-valid: its manifest and exact capacity references are
declared, versioned, and type-compatible. Catalog usability remains a separate
resource decision.

This fixture asserts the exact synthetic manifest hash carried through the
resolution trace. It does not verify catalog resource bytes against that token;
The catalog loader handles resource loading and hash verification before registry injection.

Without a registry, validation must return:

```text
status       = resource_error
code         = CATALOG_RESOLUTION_UNAVAILABLE
path         = /catalog_manifests
diagnostics  = one error
snapshot     = unavailable
fingerprint  = unavailable
```

The blocked variant changes only the applicable-control record ID to
`gld-009-quarantined-capacity`. The registry contains that exact version but its
registry decision is `quarantined`, so the expected result is:

```text
status  = resource_error
code    = CAT_RECORD_QUARANTINED
path    = /scenarios/applicable-control/system/nodes/stage-4k/capacity/record
context = {
  catalog_id: gld-009-capacity-catalog,
  record_id: gld-009-quarantined-capacity,
  record_version: 1.0.0,
  path: /scenarios/applicable-control/system/nodes/stage-4k/capacity/record
}
```

No permitted record may be substituted. A resource-error report contains neither
a validated source snapshot nor a canonical input fingerprint, and no analysis
result exists.

## 2. Applicable control

The permitted record declares baseline configuration
`gld-009-reference-config`; the control selects the same configuration. Its fixed
load is 0.004 W and its total-heat-lift capacity is 0.005 W.

```text
signed balance     = 0.004 W
cooling required   = 0.004 W
capacity required  = 0.004 W
margin             = 0.005 - 0.004 = 0.001 W
utilization        = 0.004 / 0.005 = 0.8
reserve fraction   = 0.001 / 0.005 = 0.2
```

The reserve threshold is 0.15, so reserve status is `meets_reserve`. The stage
and system are `complete`, `applicable`, `not_assessed`, and `feasible`. The sole
stage has bottleneck rank 1. Diagnostics are empty.

## 3. Resolved configuration mismatch

The second scenario resolves the same permitted 0.005 W record but selects
`gld-009-alternate-config`. That differs exactly from the record baseline, so the
capacity result, stage, and system are `screening_only`.

The full 0.004 W ledger, 0.005 W capacity, 0.004 W load counted against capacity, and 0.001 W
margin remain inspectable. Calculation status remains `complete`. Screening does
not establish engineering authority, so feasibility is `unavailable`, reserve
status is `unavailable`, utilization and reserve fraction are null, and there is
no bottleneck rank or primary bottleneck.

The one ordered warning is:

```text
code      = CAPACITY_SCREENING_ONLY
path      = /nodes/stage-4k/capacity
object_id = stage-4k
context   = {
  baseline_configuration_id: gld-009-reference-config,
  operating_configuration_id: gld-009-alternate-config
}
```

The passive-edge ledger is empty in both scenarios, giving boundary residual
0 W and conservation tolerance 0 W.

## 4. Acceptance

Numerical assertions use `rtol = 1e-12` and `atol = 1e-15`. Statuses, registry
decisions, identifiers, diagnostic code/path/context, trace order, and empty or
null fields compare exactly. Validation and analysis must not mutate the project,
catalog snapshot, normalized scenarios, or result inputs.
