#!/usr/bin/env bash
set -euo pipefail

cryoopt_python_version=${1:?Pass 3.12 or 3.13}
cryoopt_revision=${2:?Pass the archived main source revision}
case "$cryoopt_python_version" in 3.12|3.13) ;; *) exit 2 ;; esac
cryoopt_python="/opt/py${cryoopt_python_version}/bin/python"
cryoopt_architecture=$(uname -m)
case "$cryoopt_architecture" in
  aarch64) cryoopt_runner=ubuntu-24.04-arm64 ;;
  x86_64) cryoopt_runner=ubuntu-24.04 ;;
  *) exit 2 ;;
esac
cryoopt_cell="$cryoopt_runner-py$cryoopt_python_version"
cryoopt_evidence_root=${CRYOOPT_EVIDENCE_ROOT:-/output}
cryoopt_evidence="$cryoopt_evidence_root/$cryoopt_cell"
cryoopt_sdist_evidence="$cryoopt_evidence_root/sdist-$cryoopt_cell"
if [ -e "$cryoopt_evidence" ] || [ -L "$cryoopt_evidence" ] ||
   [ -e "$cryoopt_sdist_evidence" ] || [ -L "$cryoopt_sdist_evidence" ]; then
  echo 'Evidence destinations must not exist; choose a fresh output directory.' >&2
  exit 2
fi
mkdir "$cryoopt_evidence"
exec > >(tee "$cryoopt_evidence/check.log") 2>&1

"$cryoopt_python" -m pip install -e '.[dev,plotly,pdf]'
"$cryoopt_python" -m pip freeze > "$cryoopt_evidence/dependencies.txt"
"$cryoopt_python" -m ruff check src tests tools
# This Qt-free cell omits the GUI adapter; hosted CI checks it.
"$cryoopt_python" -m mypy src --exclude '^src/cryoopt/gui/'
"$cryoopt_python" -m coverage erase
# Matched-runtime audits require native macOS ARM64 and run in macOS cells.
"$cryoopt_python" -m coverage run -m pytest -p no:pytest-qt \
  --ignore=tests/gui \
  --ignore=tests/unit/test_frozen_runtime_aliases.py \
  --ignore=tests/unit/test_frozen_runtime_audit.py \
  --ignore=tests/unit/test_frozen_runtime_inventory.py \
  --ignore=tests/unit/test_frozen_runtime_manifest.py \
  --junitxml="$cryoopt_evidence/tests.xml"
"$cryoopt_python" -m coverage report --omit='src/cryoopt/gui/*'
"$cryoopt_python" -m coverage json --omit='src/cryoopt/gui/*' \
  -o "$cryoopt_evidence/coverage.json"
"$cryoopt_python" -m build --outdir dist
"$cryoopt_python" tools/record_distribution_inventory.py dist/*.whl \
  --kind wheel --output "$cryoopt_evidence/wheel-inventory.json" \
  --require cryoopt/resources/DATA_NOTICES.md \
  --require cryoopt/resources/raicu_sc086_conductors.v1.json
"$cryoopt_python" tools/record_distribution_inventory.py dist/*.tar.gz \
  --kind sdist --output "$cryoopt_sdist_evidence/sdist-inventory.json" \
  --require SECURITY.md \
  --require src/cryoopt/resources/DATA_NOTICES.md \
  --require tools/desktop/notices/manifest.json
"$cryoopt_python" tools/verify_distribution.py --kind wheel \
  --smoke-report "$cryoopt_evidence/smoke.json" --cell-id "$cryoopt_cell" \
  --source-revision "$cryoopt_revision" \
  --dependency-report "$cryoopt_evidence/dependency-inventory.json" \
  --run-file "$cryoopt_evidence/sealed-run.json" \
  --export-bundle "$cryoopt_evidence/export" \
  --distribution-copy-directory "$cryoopt_evidence/distribution" \
  --benchmark-project examples/performance/reference_10_stage_200_paths/project.json \
  --benchmark-report "$cryoopt_evidence/benchmark.json"
"$cryoopt_python" tools/verify_distribution.py --kind sdist \
  --smoke-report "$cryoopt_sdist_evidence/sdist-smoke.json" \
  --source-revision "$cryoopt_revision" \
  --dependency-report "$cryoopt_sdist_evidence/dependency-inventory.json" \
  --distribution-copy-directory "$cryoopt_sdist_evidence/distribution"
