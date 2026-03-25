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
    assert {
        "baseline_scenario_id",
        "comparison_fingerprint",
        "comparison_fingerprint_policy",
        "artifact_hash",
        "artifact_hash_policy",
    } <= set(properties)
