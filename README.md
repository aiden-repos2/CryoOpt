# CryoOpt

**Alpha v0.1.0a4** · Python 3.12 or 3.13 · [BSD 3-Clause](LICENSE)

CryoOpt estimates how much heat each stage of a dilution refrigerator must
remove at a temperature you specify. You can trace the load back to individual
wires, supports and devices, then check how much cooling power remains.

The [wiring example](docs/user/DESKTOP_WORKFLOWS.md#compare-two-wiring-layouts)
keeps eight microwave lines and 24 DC wires in both layouts. Raising the
assumed load per microwave line from 0.125 to 0.30 µW drops the mixing
chamber's cooling reserve from 48% to 8%, below the project's 25% target.

The calculations assume steady state. A positive reserve means the loads
you included fit within the cooling curve you supplied. Check the curve's
measurement conditions and account for missing heat paths before applying
the estimate to hardware.

## Run the first example

From the repository root, create a virtual environment.

```sh
python -m venv .venv
source .venv/bin/activate
```

On Windows, use `.venv\Scripts\Activate.ps1` in PowerShell in place of
`source`. See the [Windows setup guide](docs/user/WINDOWS_TRIAL.md).

```sh
python -m pip install .
cryoopt validate examples/first_slice/project.json --compact
cryoopt analyze examples/first_slice/project.json --output out/run.json --compact
cryoopt export out/run.json --output out/tables --figures both
```

Open `out/tables/stages.csv`. The support conducts 2.96 mW to the 4 K stage
and the payload adds 1.04 mW. With 5 mW of cooling power, that leaves
**1 mW of margin and 20% reserve**. The [worked example](examples/first_slice/DERIVATION.md)
shows the calculation. Use a new or empty export directory on later runs.

## Use the desktop app

```sh
python -m pip install ".[desktop]"
cryoopt-desktop examples/first_slice/project.json
```

Choose **Analysis → Validate**, then **Analyze selected scenario**.
To work with your own measurements, choose **Measurements → Save sample CSVs…**
and replace the sample rows with your readings. The [measurement guide](docs/user/MEASUREMENTS.md)
walks through fitting a heater sweep and checking it against readings
held out of the fit.

## Guides

- [Import wiring and materials](docs/user/WIRING_CSV.md), [define a custom cable](docs/user/CUSTOM_CABLES.md) or [use measured conductor data](docs/user/CABLE_DATA.md)
- [Explore operating cases and costs](docs/user/STUDIES.md) or [optimize cable counts](examples/optimization/README.md)
- [Desktop workflows](docs/user/DESKTOP_WORKFLOWS.md), [command line](docs/user/CLI_WORKFLOWS.md) and [Python API](docs/user/PYTHON_API_WORKFLOWS.md)
- [File formats and compatibility](docs/user/COMPATIBILITY.md)
- [Model equations and limits](model_cards/), [scientific sources](docs/science/) and [data licenses](src/cryoopt/resources/DATA_NOTICES.md)
- [Run tests and build packages](CONTRIBUTING.md), [build the desktop app](tools/desktop/README.md) or [report a security issue](SECURITY.md)
