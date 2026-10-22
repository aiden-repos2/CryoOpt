"""Shared interactive/report projections of a single immutable analysis run."""

from cryoopt.contracts.run import AnalysisRun
from cryoopt.contracts.run_v2 import AnalysisRunV2
from cryoopt.visualization.cable_views import cable_views
from cryoopt.visualization.cooling_views import cooling_views
from cryoopt.visualization.flow_views import flow_view
from cryoopt.visualization.result_summary import run_summary_views
from cryoopt.visualization.stage_views import stage_view
from cryoopt.visualization.study_views import study_views
from cryoopt.visualization.view_cells import view_source
from cryoopt.visualization.view_types import ViewSpec


def run_views(run: AnalysisRun) -> tuple[ViewSpec, ...]:
    source = view_source(run)
    base = (
        *run_summary_views(run),
        flow_view(run, source),
        stage_view(run, source),
        *cooling_views(run, source),
        *cable_views(run, source),
    )
    return (
        (*base, *study_views(run, source)) if isinstance(run, AnalysisRunV2) else base
    )


__all__ = ["run_views"]
