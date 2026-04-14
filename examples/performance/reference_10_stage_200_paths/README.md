# Supported-size calculation reference

This deterministic synthetic project contains 10 refrigerated stages and 200
conductive load paths. It is the calculation-performance fixture; its
values are deliberately simple and make no physical-performance claim.

Run `python tools/run_reference_benchmark.py` from the repository root. The
acceptance threshold is a median calculation time below five seconds. Parsing,
normalization, analysis, run construction, and integrity sealing are included;
figure rendering and file export are excluded.

Regenerate `project.json` with
`python tools/generate_performance_fixture.py`. A freshness test prevents the
committed fixture from drifting from its generator.
