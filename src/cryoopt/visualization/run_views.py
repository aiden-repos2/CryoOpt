"""Shared interactive/report projections of a single immutable analysis run."""

from cryoopt.contracts.run import AnalysisRun
from cryoopt.visualization.cable_views import cable_views
from cryoopt.visualization.cooling_views import cooling_views
from cryoopt.visualization.flow_views import flow_view
from cryoopt.visualization.stage_views import stage_view
from cryoopt.visualization.view_cells import view_source
from cryoopt.visualization.view_types import ViewSpec


def run_views(run: AnalysisRun) -> tuple[ViewSpec, ...]:
    source = view_source(run)
    return (
        flow_view(run, source),
        stage_view(run, source),
        *cooling_views(run, source),
        *cable_views(run, source),
    )


__all__ = ["run_views"]
