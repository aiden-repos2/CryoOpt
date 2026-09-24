# Synthetic cable-count walkthrough

This example generates a version-two project and a matching, fingerprint-pinned
optimization problem from the [GLD-002 analytical cable fixture](../golden/gld_002/README.md).
It tests the workflow and exact finite-choice ranking, not a real cable or
refrigerator. Its made-up conductivity, density, capacity and perfect intercepts
must not be used as a sourced hardware specification.

From the repository root, install CryoOpt with its declared PDF extra and choose
new output directories:

```console
python -m pip install ".[pdf]"
```

Then run:

```console
python examples/optimization/build_count_example.py out/count-example
cryoopt validate out/count-example/project.json --compact
cryoopt optimize out/count-example/problem.json \
  --project out/count-example/project.json \
  --output out/count-study
cryoopt export-optimization out/count-study \
  --output out/count-export --pdf
```

With the base CryoOpt install, omit `--pdf`; the optimization still saves its
JSON study and exports CSV and JSON results. This single-objective example has
no Pareto plot.

The source project requires two readout channels at its 50 K stage. The only
design choice is one, two, three or four identical synthetic cables. One cable
misses the required channel count; four overloads the synthetic 0.002 W stage.
Of the two feasible choices, two cables minimize 50 K cooling requirement:
0.001224 W versus 0.001836 W for three. The selected result should therefore
be `candidate-0002` with option `b-two`. These numbers are hand-calculated from
the fixture's artificial constants. Check `result.json` for every candidate's
status and `runs/` for its linked forward calculations; `manifest.json` in the
derived export checks the files rather than rerunning the physics.

To use a real system, replace the synthetic project with a version-two project
whose capacities, cable construction, geometry, anchored stages and workload
are supported by sources for the exact conditions. Then define only the
choices you actually wish to compare and inspect every status and domain
diagnostic. A selected choice is best only among the supplied, successfully
evaluated feasible choices.
