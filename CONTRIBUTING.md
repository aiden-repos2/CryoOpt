# Develop and test CryoOpt

Create a virtual environment with Python 3.12 or 3.13 as described in the
[installation guide](README.md). Run commands from the checkout root.

```sh
python -m pip install -e ".[dev,desktop,desktop-dev,desktop-build]"
python -m ruff check src tests tools
python -m mypy src
python tools/generate_schemas.py
git diff --exit-code -- schemas
python -m pytest -p no:pytest-qt --ignore=tests/gui
python -m pytest tests/gui
python -m build
```

The build produces a wheel and a source archive in `dist/`. Test a wheel by
installing it in a fresh environment and running the example in the README.
Keep your Python environment outside `src/`.

GUI tests use Qt and open windows. On a headless host set
`QT_QPA_PLATFORM=offscreen` and `QTWEBENGINE_CHROMIUM_FLAGS=--disable-gpu`.
Run on a native display as well to check keyboard focus and accessibility.

## Where to make changes

- Define input and result types in `src/cryoopt/contracts/` and regenerate
  the JSON schemas after a format change. Include a test for old documents.
- Keep calculation code independent of the desktop, CLI and file readers.
  Use explicit units and check that every interpolation stays within its domain.
- Add a worked fixture or analytical test for each change to a heat calculation.
  Include a boundary case and a failure case. Check the stage ledger as well
  as the total. Document physical assumptions and data sources.
- Run the architecture tests to check layer dependencies and the contents of
  built packages. Keep examples synthetic unless their license and provenance
  permit redistribution.
