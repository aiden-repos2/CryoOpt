# Data notices for packaged CryoOpt resources

The CryoOpt software is BSD-3-Clause licensed. The following data resources
have separate terms. These licenses do not establish scientific accuracy.

## Raicu SC-086 conductor measurements

`raicu_sc086_conductors.v1.json` adapts the measured inner- and outer-conductor
thermal-conductivity CSVs from Naomi Raicu, Tom Hogan, Xian Wu, Mehrnoosh
Vahidpour, David Snow, Matthew Hollister and Mark Field, *Data from: Cryogenic
Thermal Modeling of Microwave High Density Signaling* (2025), Zenodo,
[doi:10.5281/zenodo.15238914](https://doi.org/10.5281/zenodo.15238914).
The [source dataset is CC BY 4.0](https://creativecommons.org/licenses/by/4.0/).
CryoOpt transcribed positive measurement rows into bounded log-log interpolation
tables; it did not copy the paper's polynomial fit or infer values outside the
measured range. Use only within the specified measurement conditions.

## Synthetic projects and measurement samples

`reference_project.v1.json`, `wiring_example.v2.json` and the sample CSV
tables contain synthetic data for learning and testing. They do not contain
vendor or laboratory measurements. Use your own source
conditions and measurements for a refrigerator model. CryoOpt-created
synthetic examples are provided under [CC0-1.0](https://creativecommons.org/publicdomain/zero/1.0/).
