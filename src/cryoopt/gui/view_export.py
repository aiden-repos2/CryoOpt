"""Worker-side export of the selected shared view without scientific recalculation."""

import os
import tempfile
from pathlib import Path

from cryoopt.visualization.plotly_renderer import plotly_html
from cryoopt.visualization.view_renderer import render_view_png, render_view_svg
from cryoopt.visualization.view_types import ViewSpec


def export_view(
    view: ViewSpec,
    path: str | Path,
    *,
    metric_id: str | None = None,
    overwrite: bool = False,
) -> str:
    destination = Path(path)
    if destination.is_symlink() or (destination.exists() and not destination.is_file()):
        raise ValueError("Chart destination must be a regular file.")
    if destination.exists() and not overwrite:
        raise FileExistsError("Replacing a chart requires explicit consent.")
    suffix = destination.suffix.lower()
    if suffix == ".png":
        data = render_view_png(view, metric_id=metric_id)
    elif suffix == ".svg":
        data = render_view_svg(view, metric_id=metric_id)
    elif suffix == ".html":
        data = plotly_html(view, metric_id=metric_id).encode("utf-8")
    else:
        raise ValueError("Choose .png, .svg, or .html for the chart export.")
    if len(data) > 100 * 1024 * 1024:
        raise ValueError("Chart exceeds the export size limit.")
    descriptor, name = tempfile.mkstemp(
        prefix=f".{destination.name}.", dir=destination.parent
    )
    temporary = Path(name)
    try:
        with os.fdopen(descriptor, "wb") as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        if overwrite:
            if destination.is_symlink():
                raise ValueError("Chart destination changed to a symbolic link.")
            os.replace(temporary, destination)
        else:
            os.link(temporary, destination)
    finally:
        temporary.unlink(missing_ok=True)
    return str(destination)
