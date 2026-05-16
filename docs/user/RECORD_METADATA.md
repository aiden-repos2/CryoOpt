# Record source and uncertainty metadata

Material, capacity, radiation, and cable records accept an optional `provenance`
object. It supplements the required `origin_note`, `source_conditions`, and
operating-domain fields. Custom cable constructions and their constituent
materials can each carry their own metadata.

## Add a source description

Add the following object as a record's `provenance` value. All text and values
are synthetic examples, not a citation, permission grant, or measured uncertainty
for a real cable. Replace them with information from your actual source.

```json
{
  "citations": [
    {
      "citation": "Example laboratory, synthetic cable worksheet, revision 1.",
      "source_type": "laboratory",
      "title": "Synthetic cable worksheet",
      "authors": ["Example researcher"],
      "organization": "Example laboratory",
      "persistent_id": "example:worksheet-v1",
      "locator": "Synthetic table 2, conductivity column"
    }
  ],
  "license": {
    "redistribution": "unknown",
    "note": "Record the actual source permissions before distributing its data."
  },
  "uncertainties": [
    {
      "property_name": "thermal conductivity",
      "kind": "expanded",
      "value": {"value": 5.0, "unit": "percent"},
      "relative": true,
      "coverage_factor": 2.0,
      "source_type": "engineering_judgment",
      "note": "Synthetic example only; no confidence level is asserted."
    }
  ],
  "note": "Supplied metadata does not validate these synthetic values."
}
```

Citations require `citation` text. Optional fields include `title`, `authors`,
`organization`, `publisher`, `persistent_id`, `url`, `retrieved_date` (`YYYY-MM-DD`),
and `locator`. Source types distinguish literature, theses, standards,
manufacturers, repositories, laboratories, compilations, engineering estimates,
and unknown sources. URL pointers are stored but never fetched automatically.

The optional license statement accepts `identifier` (preferably an SPDX
identifier), `url`, `copyright_holder`, `attribution`, `conditions`, and `note`.
Its `redistribution` category is `allowed`, `metadata_only`, `user_supplied`,
`permission_required`, `prohibited`, or `unknown`. These are supplied assertions,
not legal conclusions or checks against a license registry; they do not override
catalog licensing rules.

## Describe uncertainty without changing the calculation

Each statement has a descriptive `property_name`; this is a label, not a field
selector that changes a property or its applicability domain. Supported kinds are
`standard`, `expanded`, `interval`, `tolerance`, `resolution`, and `unknown`.

- Magnitudes require a nonnegative `value` with valid linear units. Temperature
  differences use K or a delta-temperature unit, not absolute degrees Celsius.
- Relative magnitudes use `relative: true` with dimensionless units; `percent`
  is accepted. Five percent remains stored as five percent, not silently rewritten.
- Intervals require `lower_bound` and `upper_bound` with compatible units and
  ordered values. They have no `value` and are not relative magnitudes.
- A positive `coverage_factor` is allowed only for expanded uncertainty.
  `confidence_level` is allowed for expanded uncertainty or intervals and must be
  strictly between zero and one. Neither is inferred when omitted.
- `unknown` has no numerical magnitude, bounds, coverage factor, or confidence
  level. Missing metadata does not mean zero uncertainty.

Optional `distribution`, `component` (`random`, `systematic`, `combined`, or
`unknown`), `correlation_group`, `source_type`, and `note` preserve how the source
describes its uncertainty. CryoOpt does not combine these statements, propagate
them into output error bars, infer a distribution, or change nominal results.

## Inspect and exchange metadata

Project JSON retains inline metadata, including nested custom cable materials.
Catalog JSON and the catalog CSV bundle retain it in each complete `record_json`
cell. Saved runs preserve the authored project, the resolved calculation scenario,
and exact consumed catalog record payloads. There is no separate provenance CSV
table; use those JSON objects or catalog `record_json` cells to inspect the fields.

Metadata is excluded from normalized numerical input content. Source snapshots and
catalog content hashes still cover it, so editing a citation or license statement
can change source pins without changing predicted heat loads. Old records without
`provenance` remain supported. Evidence and applicability statuses must still be
checked independently.
