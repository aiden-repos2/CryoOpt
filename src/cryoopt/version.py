"""Package and schema version identities."""

__version__ = "0.1.0a4"
RELEASE_NAME = f"CryoOpt Alpha v{__version__}"

PROJECT_SCHEMA_VERSION = 1
PROJECT_SCHEMA_VERSION_V2 = 2
SUPPORTED_PROJECT_SCHEMA_VERSIONS = (1, 2)
VALIDATION_SCHEMA_VERSION = 1
PROJECT_FINGERPRINT_POLICY = "sha256-f64-project-v1"
SCENARIO_FINGERPRINT_POLICY = "sha256-f64-scenario-v1"
RESULT_FINGERPRINT_POLICY = "sha256-f64-result-v1"
PROJECT_FINGERPRINT_POLICY_V2 = "sha256-f64-project-v2"
SCENARIO_FINGERPRINT_POLICY_V2 = "sha256-f64-scenario-v2"
RESULT_FINGERPRINT_POLICY_V2 = "sha256-f64-result-v2"
DIFF_FINGERPRINT_POLICY = "sha256-f64-comparison-v1"
DIFF_FINGERPRINT_POLICY_V2 = "sha256-f64-comparison-v2"
DOCUMENT_HASH_POLICY = "sha256-json-artifact-v1"
CATALOG_HASH_POLICY = "sha256-json-catalog-v1"

# Older clients import this name when reading validation reports.
FINGERPRINT_POLICY = PROJECT_FINGERPRINT_POLICY
