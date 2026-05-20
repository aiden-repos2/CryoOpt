from xml.etree import ElementTree

from cryoopt import AnalysisRun, analyze_project_bytes
from cryoopt.visualization.run_views import run_views
from cryoopt.visualization.view_renderer import render_view_svg


def test_svg_contains_same_source_identity_and_is_deterministic(
    reference_bytes: bytes,
) -> None:
    run = analyze_project_bytes(reference_bytes)
    assert isinstance(run, AnalysisRun)
    for view in run_views(run):
        data = render_view_svg(view)
        assert data == render_view_svg(view)
        root = ElementTree.fromstring(data)
        assert root.tag == "{http://www.w3.org/2000/svg}svg"
        assert view.source_checksum.encode() in data
        assert view.view_id.encode() in data
