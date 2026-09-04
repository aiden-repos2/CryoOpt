"""Small form for one bounded cable decision and a named-stage goal."""

from math import isfinite

from PySide6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QMessageBox,
    QVBoxLayout,
    QWidget,
)

from cryoopt.contracts.catalog import RecordReference
from cryoopt.contracts.optimization_problem import (
    ConstructionOption,
    CountOption,
    GeneratedCableDomain,
    InputProjectRef,
    MetricTarget,
    OptimizationConstraint,
    OptimizationObjective,
    OptimizationProblem,
)
from cryoopt.contracts.project_v2 import SystemProjectV2
from cryoopt.contracts.thermal_nodes import NodeRole

_OBJECTIVES = (
    ("Lowest cooling load", "stage_cooling_required_w", "min"),
    ("Lowest capacity-required power", "stage_capacity_required_w", "min"),
    ("Highest stage margin", "stage_margin_w", "max"),
)
_CONSTRAINTS = (
    ("None", None, None),
    ("Stage margin at least", "stage_margin_w", "ge"),
    ("Cooling load at most", "stage_cooling_required_w", "le"),
)


class OptimizationDialog(QDialog):
    def __init__(
        self,
        project: SystemProjectV2,
        source: InputProjectRef,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.project = project
        self.source = source
        self.setWindowTitle("Compare cable choices")
        self.setAccessibleName("Bounded cable optimization choices")
        layout = QVBoxLayout(self)
        notice = QLabel(
            "Compare only the cable constructions and whole-number counts you "
            "choose. Stage temperatures and other system inputs stay fixed."
        )
        notice.setWordWrap(True)
        layout.addWidget(notice)
        form = QFormLayout()
        self.cases = QComboBox()
        self.cases.setAccessibleName("Required operating case")
        self._scenarios = {
            item.operating_case.case_id: item
            for item in project.scenarios
            if item.operating_case is not None
            and item.operating_case.required_for_design
        }
        self.cases.addItems(sorted(self._scenarios))
        self.cases.currentIndexChanged.connect(self._refresh_stages)
        form.addRow("Operating case", self.cases)
        first = next(iter(self._scenarios.values()))
        self.assemblies = QComboBox()
        self.assemblies.setAccessibleName("Cable assembly to change")
        self.assemblies.addItems(
            sorted(item.cable_id for item in first.system.cable_assemblies)
        )
        self.assemblies.currentIndexChanged.connect(self._refresh_count)
        form.addRow("Cable assembly", self.assemblies)
        self.constructions = QListWidget()
        self.constructions.setAccessibleName("Allowed cable constructions")
        self.constructions.setSelectionMode(
            QAbstractItemView.SelectionMode.MultiSelection
        )
        self._options = _construction_options(project)
        for option in self._options:
            self.constructions.addItem(
                f"{option.construction.record_id} "
                f"({option.construction.record_version})"
            )
        for index in range(self.constructions.count()):
            self.constructions.item(index).setSelected(True)
        form.addRow("Allowed constructions", self.constructions)
        self.counts = QLineEdit()
        self.counts.setAccessibleName("Allowed positive cable counts")
        self.counts.setPlaceholderText("For example: 2, 4, 8")
        self._refresh_count()
        form.addRow("Allowed cable counts", self.counts)
        self.stages = QComboBox()
        self.stages.setAccessibleName("Stage to optimize")
        form.addRow("Stage", self.stages)
        self.objectives = QComboBox()
        self.objectives.setAccessibleName("Optimization goal")
        for label, metric_id, direction in _OBJECTIVES:
            self.objectives.addItem(label, (metric_id, direction))
        form.addRow("Goal", self.objectives)
        self.constraints = QComboBox()
        self.constraints.setAccessibleName("Optional hard limit")
        for label, constraint_metric, relation in _CONSTRAINTS:
            self.constraints.addItem(label, (constraint_metric, relation))
        form.addRow("Required limit", self.constraints)
        self.bound = QLineEdit("0")
        self.bound.setAccessibleName("Hard limit in watts")
        self.bound.setPlaceholderText("Watts, for example 0.0001")
        form.addRow("Limit (W)", self.bound)
        layout.addLayout(form)
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self._accept_valid)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        self._refresh_stages()

    def problem(self) -> OptimizationProblem:
        selected = tuple(
            self._options[index]
            for index in range(self.constructions.count())
            if self.constructions.item(index).isSelected()
        )
        if not selected:
            raise ValueError("Choose at least one cable construction.")
        counts = _positive_counts(self.counts.text())
        case_id = self.cases.currentText()
        stage_id = self.stages.currentText()
        metric_id, direction = self.objectives.currentData()
        constraints: tuple[OptimizationConstraint, ...] = ()
        limit_metric, relation = self.constraints.currentData()
        if limit_metric is not None:
            try:
                bound = float(self.bound.text())
            except ValueError as exc:
                raise ValueError("Enter a numeric limit in watts.") from exc
            if not isfinite(bound):
                raise ValueError("The limit must be a finite number of watts.")
            constraints = (
                OptimizationConstraint.model_validate(
                    {
                        "constraint_id": "stage-limit",
                        "metric": MetricTarget(
                            metric_id=limit_metric,
                            case_id=case_id,
                            target_id=stage_id,
                        ),
                        "relation": relation,
                        "bound": bound,
                    }
                ),
            )
        return OptimizationProblem.model_validate(
            {
                "problem_id": f"{self.project.project_id[:110]}-optimization",
                "mode": "generated_cable",
                "source_project": self.source,
                "generated_cable": GeneratedCableDomain(
                    assembly_id=self.assemblies.currentText(),
                    construction_options=selected,
                    count_options=tuple(
                        CountOption(option_id=f"count-{count}", count=count)
                        for count in counts
                    ),
                ),
                "required_cases": tuple(
                    item.operating_case
                    for item in self.project.scenarios
                    if item.operating_case is not None
                    and item.operating_case.required_for_design
                ),
                "objectives": (
                    OptimizationObjective.model_validate(
                        {
                            "metric": MetricTarget.model_validate(
                                {
                                    "metric_id": metric_id,
                                    "case_id": case_id,
                                    "target_id": stage_id,
                                }
                            ),
                            "direction": direction,
                        }
                    ),
                ),
                "constraints": constraints,
            }
        )

    def _refresh_stages(self) -> None:
        scenario = self._scenarios.get(self.cases.currentText())
        self.stages.clear()
        if scenario is not None and scenario.operating_case is not None:
            required = set(scenario.operating_case.required_stage_ids)
            self.stages.addItems(
                [
                    item.node_id
                    for item in scenario.system.nodes
                    if item.role is NodeRole.REFRIGERATED_STAGE
                    and item.node_id in required
                ]
            )

    def _refresh_count(self) -> None:
        scenario = next(iter(self._scenarios.values()))
        assembly = next(
            (
                item
                for item in scenario.system.cable_assemblies
                if item.cable_id == self.assemblies.currentText()
            ),
            None,
        )
        if assembly is not None:
            self.counts.setText(str(assembly.count))

    def _accept_valid(self) -> None:
        try:
            self.problem()
        except ValueError as exc:
            QMessageBox.warning(self, "Check optimization choices", str(exc))
            return
        self.accept()


def _construction_options(project: SystemProjectV2) -> tuple[ConstructionOption, ...]:
    manifests = {item.catalog_id: item for item in project.catalog_manifests}
    unique: dict[str, ConstructionOption] = {}
    for scenario in project.scenarios:
        for cable in scenario.system.cable_assemblies:
            record = cable.construction
            key = record.model_dump_json()
            if key in unique:
                continue
            manifest = (
                manifests[record.catalog_id]
                if isinstance(record, RecordReference)
                else None
            )
            unique[key] = ConstructionOption(
                option_id=f"choice-{len(unique) + 1}",
                construction=record,
                catalog_manifest=manifest,
            )
    return tuple(unique.values())


def _positive_counts(text: str) -> tuple[int, ...]:
    parts = tuple(part.strip() for part in text.split(","))
    if not parts or any(not part.isascii() or not part.isdecimal() for part in parts):
        raise ValueError("Enter positive whole-number counts separated by commas.")
    counts = tuple(int(part) for part in parts)
    if 0 in counts or len(set(counts)) != len(counts):
        raise ValueError("Cable counts must be positive and distinct.")
    return counts


__all__ = ["OptimizationDialog"]
