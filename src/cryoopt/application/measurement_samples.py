"""Copy editable templates out of the installed app without replacing user files."""

from importlib.resources import files
from pathlib import Path

SAMPLES = (
    "stage_temperatures.csv",
    "add_stages.csv",
    "heat_loads.csv",
    "wiring_cables.csv",
    "wiring_anchors.csv",
    "wiring_geometry.csv",
    "wiring_conductivity.csv",
    "heater_mxc.csv",
    "heater_plate.csv",
)


def save_measurement_samples(parent: Path) -> Path:
    destination = parent / "CryoOpt CSV samples"
    data = {
        name: files("cryoopt").joinpath("resources", name).read_bytes()
        for name in SAMPLES
    }
    destination.mkdir()
    for name, contents in data.items():
        with (destination / name).open("xb") as stream:
            stream.write(contents)
    return destination
