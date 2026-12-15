"""Incremental heater-response imports, held-out baselines and reusable estimates."""

import json
from copy import deepcopy
from importlib.resources import files
from pathlib import Path

import pytest

from cryoopt.application.analyze_project import analyze_project_bytes
from cryoopt.application.heater_sweep import (
    accept_fit,
    inspect_sweep,
    predict_temperature,
    preview_sweep,
)
from cryoopt.application.sweep_draft import Draft
from cryoopt.contracts.project_v2 import SystemProjectV2
from cryoopt.contracts.response_datasets import MxcResponsePoint, PlateResponsePoint
from cryoopt.contracts.run_v2 import AnalysisRunV2
from cryoopt.gui.project_session import ProjectSession
from cryoopt.gui.recovery_store import make_recovery, read_recovery, write_draft
from cryoopt.io.project_json import (
    canonical_project_json,
    load_project_json,
    load_system_project,
)
from cryoopt.io.run_json import analysis_run_json, load_analysis_run
from cryoopt.visualization.run_views import run_views

RESOURCES = files("cryoopt").joinpath("resources")


@pytest.fixture
def wiring() -> Draft:
    project: Draft = json.loads(
        RESOURCES.joinpath("wiring_example.v2.json").read_bytes()
    )
    return project


@pytest.fixture
def mxc(tmp_path: Path) -> Path:
    path = tmp_path / "mxc.csv"
    path.write_bytes(RESOURCES.joinpath("heater_mxc.csv").read_bytes())
    return path


@pytest.fixture
def plate(tmp_path: Path) -> Path:
    path = tmp_path / "plate.csv"
    path.write_bytes(RESOURCES.joinpath("heater_plate.csv").read_bytes())
    return path


def _change(path: Path, old: str, new: str) -> None:
    original = path.read_text()
    assert old in original
    path.write_text(original.replace(old, new))


def test_sweep_alone_to_local_draft_then_checked_run(mxc: Path, tmp_path: Path) -> None:
    proposal = preview_sweep(mxc)
    assert "boundary reservoir" in proposal.summary
    assert "0 to 4 uW" in proposal.applicability
    assert "error +0.0002 K" in proposal.summary
    assert "error -0.0001 K" in proposal.summary
    assert proposal.result.candidates[0].holdout_ids == ("check-a", "check-b")
    assert proposal.dataset.load_reference == "applied_incremental"
    document = proposal.draft
    system = document["scenarios"][0]["system"]
    assert len(system["nodes"]) == 1 and "capacity" not in system["nodes"][0]
    assert system["nodes"][0]["temperature"] == {"value": 10, "unit": "mK"}
    assert not isinstance(
        analyze_project_bytes(json.dumps(document).encode()), AnalysisRunV2
    )
    session = ProjectSession({"schema_version": 2})
    session.edit(document)
    assert session.undo()
    assert session.draft == {"schema_version": 2}
    assert session.redo()
    record = make_recovery(session.session_id, session.data, None, None)
    destination = tmp_path / "stage.cryodraft"
    write_draft(destination, record)
    reopened: Draft = load_project_json(read_recovery(destination).data)
    assert inspect_sweep(reopened, "measured").result == proposal.result
    reopened["scenarios"][0]["system"]["nodes"].append(
        {
            "node_id": "room",
            "name": "Room",
            "role": "boundary_reservoir",
            "temperature": {"value": 300, "unit": "K"},
        }
    )
    run = analyze_project_bytes(json.dumps(reopened).encode())
    assert isinstance(run, AnalysisRunV2)
    saved = load_analysis_run(analysis_run_json(run))
    assert isinstance(saved, AnalysisRunV2)
    assert saved.study_results.fit == proposal.result


def test_copy_is_source_bound_and_original_system_stays_unchanged(
    mxc: Path, wiring: Draft
) -> None:
    original = deepcopy(wiring)
    preview = preview_sweep(mxc, wiring, "baseline")
    assert wiring == original
    assert "No comparable baseline" in preview.summary
    assert "study" not in wiring["scenarios"][0]
    with pytest.raises(ValueError, match="Accept"):
        predict_temperature(preview.draft, "baseline", 2e-6)
    before = deepcopy(preview.draft)
    edited = accept_fit(preview.draft, "baseline", "mxc_affine")
    assert preview.draft == before
    assert edited["scenarios"][:-1] == before["scenarios"]
    assert edited["scenarios"][-1]["system"] == original["scenarios"][0]["system"]
    project = load_system_project(json.dumps(edited).encode())
    assert isinstance(project, SystemProjectV2)
    saved: Draft = load_project_json(canonical_project_json(project))
    key = saved["scenarios"][-1]["scenario_id"]
    review = inspect_sweep(saved, key)
    assert review.families == ("mxc_affine",)
    assert "Synthetic mixing chamber sweep" in review.applicability
    assert predict_temperature(saved, key, 2e-6) == pytest.approx(0.014)
    run = analyze_project_bytes(json.dumps(saved).encode(), scenario_id=key)
    assert isinstance(run, AnalysisRunV2)
    reopened = load_analysis_run(analysis_run_json(run))
    assert isinstance(reopened, AnalysisRunV2)
    assert reopened.study_results.fit is not None
    assert reopened.study_results.fit.accepted_family == "mxc_affine"
    table = next(item for item in run_views(reopened) if item.view_id == "study-fit")
    cells = {cell.source.path: cell for row in table.rows for cell in row.cells}
    assert cells["/study_results/fit/accepted_family"].raw_value == "mxc_affine"
    assert cells["/study_results/fit/declared_domain_si/power_max_w"].raw_value == 4e-6
    assert reopened.input.source_project_snapshot.response_datasets == (
        preview.dataset,
    )
    saved["response_datasets"][0]["points"][1]["temperature"] = 12.5
    with pytest.raises(ValueError, match="accepted fit"):
        predict_temperature(saved, key, 2e-6)
    with pytest.raises(ValueError, match="accepted fit"):
        SystemProjectV2.model_validate_json(json.dumps(saved))


def test_each_family_reproduces_fitter_and_refuses_extrapolation(
    plate: Path, mxc: Path
) -> None:
    for path in (mxc, plate):
        preview = preview_sweep(path)
        assert len(preview.families) == (4 if preview.is_plate else 2)
        for result in preview.result.candidates:
            edited = accept_fit(preview.draft, preview.scenario_id, result.family)
            key = edited["scenarios"][-1]["scenario_id"]
            for index, observed in enumerate(preview.dataset.points):
                if isinstance(observed, PlateResponsePoint):
                    powers: tuple[float, ...] = (observed.q50, observed.q4)
                else:
                    assert isinstance(observed, MxcResponsePoint)
                    powers = (observed.applied_power * 1e-6,)
                assert predict_temperature(edited, key, *powers) == pytest.approx(
                    result.predictions[index].predicted_temperature_k
                )
            for value in (float("nan"), -1, 12):
                with pytest.raises(ValueError, match="measured range"):
                    powers = (value, 0.5) if preview.is_plate else (value,)
                    predict_temperature(edited, key, *powers)
            with pytest.raises(ValueError, match="Enter both"):
                predict_temperature(edited, key, 1e-6, None if preview.is_plate else 1)
            if preview.is_plate:
                with pytest.raises(ValueError, match="measured range"):
                    predict_temperature(edited, key, 1, 1.1)
            edited["scenarios"][-1]["operating_state_id"] = "other"
            with pytest.raises(ValueError, match="operating_state_id"):
                predict_temperature(edited, key, 0)


def test_prior_response_and_new_fit_score_only_new_holdouts(
    mxc: Path, wiring: Draft
) -> None:
    initial = preview_sweep(mxc, wiring, "baseline")
    project = accept_fit(initial.draft, "baseline", "mxc_affine")
    key = project["scenarios"][-1]["scenario_id"]
    _change(mxc, "heater-mxc", "second-sweep")
    _change(mxc, "1,12", "1,13")
    _change(mxc, "1.5,13.2", "1.5,13.3")
    second = preview_sweep(mxc, project, key)
    assert second.draft["scenarios"][:-1] == project["scenarios"]
    assert "Original mxc_affine (heater-mxc)" in second.summary
    assert "predicted 0.013 K    error +0.0003 K" in second.summary
    assert second.summary.count("check-a    measured 0.0133 K") == 3
    before = second.result.candidates[0].coefficients
    _change(mxc, "1.5,13.3", "1.5,22")
    changed = preview_sweep(mxc, project, key)
    assert changed.result.candidates[0].coefficients == before
    copied = accept_fit(changed.draft, changed.scenario_id, "mxc_sqrt")
    typed = load_system_project(json.dumps(copied).encode())
    reopened: Draft = load_project_json(canonical_project_json(typed))
    assert (
        "Original mxc_affine"
        in inspect_sweep(reopened, copied["scenarios"][-1]["scenario_id"]).summary
    )
    _change(mxc, "1.5,22", "1,12")
    assert "No comparable baseline" in preview_sweep(mxc, project, key).summary
    _change(mxc, "1,12", "1.5,22")
    _change(mxc, "Heater off", "Different zero")
    assert "No comparable baseline" in preview_sweep(mxc, project, key).summary


def test_compare_only_compatible_invertible_incremental_tables(
    wiring: Draft, mxc: Path
) -> None:
    node = wiring["scenarios"][0]["system"]["nodes"][-1]
    record = node["capacity"]["record"]
    record.update(
        capacity_basis="incremental_external_load",
        source_conditions=["Heater off with the background load still present"],
        held_constant_conditions=["Wiring and circulation held constant"],
        capacity_model={
            "model_kind": "pchip_table",
            "knots": [
                {
                    "temperature": {"value": t, "unit": "mK"},
                    "capacity": {"value": p, "unit": "uW"},
                }
                for t, p in [(10, 0), (14, 2), (20, 5)]
            ],
        },
    )
    node["capacity"]["contribution_accounting"] = {
        name: "incremental_external" for name in ("microwave", "dc", "budget-mxc")
    }
    preview = preview_sweep(mxc, wiring, "baseline")
    load_system_project(json.dumps(preview.draft).encode())
    assert "Original curve (capacity-mxc)" in preview.summary
    assert preview.summary.count("predicted 0.013 K    error +0.0002 K") == 2
    for field, value in (
        ("capacity_basis", "total_heat_lift"),
        ("baseline_configuration_id", "other"),
        ("held_constant_conditions", ["other"]),
        ("source_conditions", ["other"]),
    ):
        original = record[field]
        record[field] = value
        assert (
            "No comparable baseline" in preview_sweep(mxc, wiring, "baseline").summary
        )
        record[field] = original
    for peak in (1.5, 2.5):
        record["capacity_model"]["knots"][-1]["capacity"]["value"] = peak
        assert (
            "No comparable baseline" in preview_sweep(mxc, wiring, "baseline").summary
        )


@pytest.mark.parametrize(
    ("old", "new", "message"),
    [
        ("check-a", "off", "Line 6, point_id"),
        ("check-a", "bad id", "Line 6, point_id"),
        ("check-a,holdout", "check-a,test", "Line 6, role"),
        ("3,15.9", "3,nan", "Line 7, temperature_mK"),
        ("3,15.9", "3,0", "Line 7, temperature_mK"),
        ("3,15.9", "-3,15.9", "Line 7, power_uW"),
        ("3,15.9,", "3,15.9,other", "Line 7, dataset_id"),
        ("nominal,", "other,", "Line 2, operating_state_id"),
        (",mxc,", ",wrong,", "Line 2, stage_id"),
        ("synthetic-wiring,", ",", "Line 2, operating_configuration_id"),
        ("temperature_mK", "temperature", "Line 1"),
        ("calibration", "holdout", "two distinct calibration loads"),
    ],
)
def test_row_errors_do_not_touch_original(
    mxc: Path, wiring: Draft, old: str, new: str, message: str
) -> None:
    before = deepcopy(wiring)
    _change(mxc, old, new)
    with pytest.raises(ValueError, match=message):
        preview_sweep(mxc, wiring, "baseline")
    assert wiring == before


def test_sparse_fits_explain_missing_checks_and_rank_failure(
    mxc: Path, plate: Path
) -> None:
    _change(mxc, "holdout", "calibration")
    result = preview_sweep(mxc)
    assert "No held-out check" in result.summary
    assert result.result.candidates[0].holdout_rmse_k is None
    with pytest.raises(ValueError, match="dataset_id"):
        preview_sweep(mxc, result.draft, result.scenario_id)
    _change(plate, "both,calibration", "both,holdout")
    sparse = preview_sweep(plate)
    assert "plate_bilinear unavailable" in sparse.summary
    assert "plate_additive" in sparse.families
    assert "plate_bilinear" not in sparse.families
    with pytest.raises(ValueError, match="failed fit"):
        accept_fit(sparse.draft, sparse.scenario_id, "plate_bilinear")
