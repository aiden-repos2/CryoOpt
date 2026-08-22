"""Version-two project sections remain visible in the guided builder."""

from cryoopt.gui.editors.navigation import navigation_entries


def test_studies_and_response_data_are_navigation_groups() -> None:
    entries = navigation_entries(
        {
            "response_datasets": [{"dataset_id": "response-a", "kind": "mxc"}],
            "scenarios": [
                {
                    "scenario_id": "nominal",
                    "study": {"fit": {"dataset_id": "response-a"}, "cost": {}},
                    "operating_case": {"case_id": "nominal"},
                }
            ],
        }
    )
    datasets = next(item for item in entries if item.label == "Response datasets")
    assert datasets.children[0].label.startswith("response-a")
    scenarios = next(item for item in entries if item.label == "Scenarios")
    children = scenarios.children[0].children
    assert {item.label for item in children} == {"Studies", "Operating case"}
    study = next(item for item in children if item.label == "Studies")
    assert {item.label for item in study.children} == {"Fit", "Cost"}
