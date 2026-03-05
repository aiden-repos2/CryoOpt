from cryoopt.normalization.policy import validate_policy_definitions


def test_canonical_input_field_policies_match_contracts() -> None:
    validate_policy_definitions()
