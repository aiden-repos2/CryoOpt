from cryoopt.contracts.diff import ScenarioDiff


def test_diff_schema_exposes_tagged_outcomes_and_integrity_fields() -> None:
    schema = ScenarioDiff.model_json_schema(mode="validation")
    properties = schema["properties"]
    outcomes = properties["scenario_outcomes"]["items"]

    assert outcomes["discriminator"]["propertyName"] == "outcome_type"
    assert set(outcomes["discriminator"]["mapping"]) == {
        "analysis_run",
        "validation_report",
    }
    basis = schema["$defs"]["DiffBasisSnapshot"]
    assert {
        "project_id",
        "source_artifact_hash",
        "project_fingerprint",
        "fingerprint_policy",
        "engine",
        "model_versions",
        "catalog_manifests",
        "numerical_policy_id",
        "numerical_policy_version",
        "physical_constants_version",
    } <= set(basis["properties"])
    assert "basis" in schema["$defs"]["RunOutcomeReference"]["required"]
    assert "basis" in schema["$defs"]["ReportOutcomeReference"]["required"]
    assert {
        "baseline_scenario_id",
        "comparison_fingerprint",
        "comparison_fingerprint_policy",
        "artifact_hash",
        "artifact_hash_policy",
    } <= set(properties)
