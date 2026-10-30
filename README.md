# CryoOpt

CryoOpt estimates the steady-state heat that each stage of a dilution
refrigerator must remove. Supply the stage temperatures, cooling curves and
heat paths for your configuration. The results are conceptual estimates.
Use measurements to check whether the assumptions hold for your system.

## Install

Run these commands from the repository root with Python 3.12 or 3.13.

```sh
python -m venv .venv
source .venv/bin/activate
python -m pip install .
cryoopt validate examples/first_slice/project.json --compact
cryoopt analyze examples/first_slice/project.json --output out/run.json --compact
cryoopt export out/run.json --output out/tables --figures both
```

The [single-stage example](examples/first_slice/README.md) has 4 mW of heat
and 5 mW of cooling power. Its reserve is 20%. The [model cards](model_cards/)
describe equations, units and limits. See [scientific sources](docs/science/)
for the assumptions behind those calculations.

## Desktop

```sh
python -m pip install -e ".[desktop]"
cryoopt-desktop examples/first_slice/project.json
```

Use **File → Open** to load a project and **Analysis** to validate the inputs
or calculate the selected scenario. Save a draft to keep incomplete inputs.

On Windows, activate the environment with `.venv\Scripts\Activate.ps1`
in PowerShell or follow the [Windows setup guide](docs/user/WINDOWS_TRIAL.md).

## Guides

- [Desktop workflows](docs/user/DESKTOP_WORKFLOWS.md)
- [CLI commands and exports](docs/user/CLI_WORKFLOWS.md)
- [Python API](docs/user/PYTHON_API_WORKFLOWS.md)
- [Supported file formats](docs/user/COMPATIBILITY.md)
- [Custom cables](docs/user/CUSTOM_CABLES.md)
- [Measured conductor data](docs/user/CABLE_DATA.md)
- [Device, response and cost studies](docs/user/STUDIES.md)
- [Optimize cable counts](examples/optimization/README.md)
- [Run tests and build packages](CONTRIBUTING.md)
- [Build the desktop app](tools/desktop/README.md)
- [Data attribution and terms](src/cryoopt/resources/DATA_NOTICES.md)
- [Report software vulnerabilities](SECURITY.md)
