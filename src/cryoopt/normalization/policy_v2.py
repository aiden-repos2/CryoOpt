"""Scientific-input field choices for version-two study contracts."""

from cryoopt.contracts.base import FrozenContract
from cryoopt.contracts.project_v2 import ScenarioV2, SystemProjectV2
from cryoopt.contracts.response_datasets import (
    MxcLoadDomain,
    MxcResponseDataset,
    MxcResponsePoint,
    PlateLoadDomain,
    PlateResponseDataset,
    PlateResponsePoint,
)
from cryoopt.contracts.study_cost import CostLineItem, CostRequest
from cryoopt.contracts.study_devices import (
    DeviceStudyRequest,
    IdentityTemperature,
    MeasuredTemperature,
    OffsetFloorTemperature,
    QubitEquilibriumRequest,
    ReadoutOccupationRequest,
)
from cryoopt.contracts.study_fit import FitCriterion, ResponseFitRequest
from cryoopt.contracts.study_flow import CirculationRequest, EnvelopeRequest
from cryoopt.contracts.study_requests import (
    ChannelRequirement,
    OperatingCase,
    StudyRequests,
)
from cryoopt.normalization.policy import FieldPolicy, _fields

V2_POLICIES: dict[type[FrozenContract], FieldPolicy] = {
    SystemProjectV2: FieldPolicy(
        _fields(
            "schema_version project_id catalog_manifests scenarios model_policy "
            "response_datasets"
        ),
        _fields("metadata migration_history display_preferences extensions"),
    ),
    ScenarioV2: FieldPolicy(
        _fields(
            "scenario_id system analysis_settings installation_id "
            "operating_configuration_id operating_state_id operating_case study"
        ),
        _fields("name description assumption_notes extensions"),
    ),
    PlateLoadDomain: FieldPolicy(_fields("q50_min q50_max q4_min q4_max")),
    MxcLoadDomain: FieldPolicy(_fields("power_min power_max")),
    PlateResponsePoint: FieldPolicy(_fields("point_id role temperature q50 q4")),
    MxcResponsePoint: FieldPolicy(_fields("point_id role temperature applied_power")),
    PlateResponseDataset: FieldPolicy(
        _fields(
            "dataset_id dataset_version installation_id operating_configuration_id "
            "operating_state_id target_stage_id load_reference load_zero_reference "
            "temperature_unit held_constant_conditions kind q50_unit q4_unit "
            "domain points"
        ),
        _fields("source_note"),
    ),
    MxcResponseDataset: FieldPolicy(
        _fields(
            "dataset_id dataset_version installation_id operating_configuration_id "
            "operating_state_id target_stage_id load_reference load_zero_reference "
            "temperature_unit held_constant_conditions kind power_unit domain points"
        ),
        _fields("source_note"),
    ),
    IdentityTemperature: FieldPolicy(_fields("kind")),
    OffsetFloorTemperature: FieldPolicy(_fields("kind offset floor")),
    MeasuredTemperature: FieldPolicy(
        _fields("kind temperature"), _fields("source_note")
    ),
    QubitEquilibriumRequest: FieldPolicy(
        _fields("stage_id frequency temperature max_excited_population")
    ),
    ReadoutOccupationRequest: FieldPolicy(
        _fields("stage_id frequency temperature max_occupation")
    ),
    DeviceStudyRequest: FieldPolicy(_fields("model_id model_version qubit readout")),
    FitCriterion: FieldPolicy(
        _fields("intended_use metric tolerance declared_before_evaluation"),
        _fields("source_note"),
    ),
    ResponseFitRequest: FieldPolicy(
        _fields("model_id model_version dataset_id candidate_families loss criterion"),
        # Acceptance pins the inputs above and their provenance. It does not
        # change the scientific model, or the identity of pre-existing runs.
        _fields("accepted_input_hash"),
    ),
    CirculationRequest: FieldPolicy(
        _fields(
            "model_id model_version mxc_stage_id model_kind inlet_temperature "
            "heat_load_source heat_load_basis specified_heat beta study_domain "
            "model_applicability_domain applicability_source_note reference_flow "
            "available_flow_limit"
        )
    ),
    EnvelopeRequest: FieldPolicy(
        _fields("model_id model_version study_domain load_mode enabled_constraints")
    ),
    CostLineItem: FieldPolicy(
        _fields("item_id category amount source_kind"),
        _fields("description source_note"),
    ),
    CostRequest: FieldPolicy(
        _fields(
            "model_id model_version currency price_year horizon_years "
            "equipment_power equipment_power_source operating_hours_per_year "
            "tariff_per_kwh line_items"
        ),
        _fields("equipment_power_note"),
    ),
    ChannelRequirement: FieldPolicy(_fields("channel_kind count cable_assembly_ids")),
    OperatingCase: FieldPolicy(
        _fields(
            "case_id workload_id kind required_for_design required_channels "
            "required_stage_ids required_study_constraints"
        )
    ),
    StudyRequests: FieldPolicy(_fields("device fit circulation envelope cost")),
}
