"""Package and schema version identities."""

__version__ = "0.1.0.dev0"
PROJECT_SCHEMA_VERSION = 1
VALIDATION_SCHEMA_VERSION = 1
PROJECT_FINGERPRINT_POLICY = "sha256-f64-project-v1"
SCENARIO_FINGERPRINT_POLICY = "sha256-f64-scenario-v1"
RESULT_FINGERPRINT_POLICY = "sha256-f64-result-v1"
DIFF_FINGERPRINT_POLICY = "sha256-f64-comparison-v1"
DOCUMENT_HASH_POLICY = "sha256-json-artifact-v1"
CATALOG_HASH_POLICY = "sha256-json-catalog-v1"

# Older clients import this name when reading validation reports.
FINGERPRINT_POLICY = PROJECT_FINGERPRINT_POLICY
