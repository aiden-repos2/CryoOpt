from cryoopt.analysis.model_failures import diagnostic_for
from cryoopt.physics.errors import ModelInputError


def test_model_error_context_reaches_typed_diagnostic() -> None:
    error = ModelInputError(
        "MODEL_DOMAIN_INVALID",
        "input is outside the model domain",
        context={"supplied": 12.0, "allowed_maximum": 10.0},
    )

    diagnostic = diagnostic_for(error, object_id="component-1", path="/components/0")

    assert dict(diagnostic.context) == {
        "allowed_maximum": 10.0,
        "supplied": 12.0,
    }
