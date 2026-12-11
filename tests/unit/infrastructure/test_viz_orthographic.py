"""AC101: every static 3D figure also exists as an orthographic view; perspective is labelled."""

from pathlib import Path

import numpy as np
import pytest
import pyvista as pv

from porphyry_geomodel.domain.interchange import InteropBundle
from porphyry_geomodel.domain.mesh import SurfaceMesh
from porphyry_geomodel.infrastructure.viz.pyvista_renderer import PyVistaRenderer


def _bundle() -> InteropBundle:
    sphere = pv.Sphere(radius=200.0, center=(10000.0, 20000.0, 900.0)).triangulate()
    faces = np.asarray(sphere.faces).reshape(-1, 4)[:, 1:]
    stock = SurfaceMesh("stock_contact", np.asarray(sphere.points), faces.astype(np.int64))
    return InteropBundle(database=None, surfaces=(stock,))  # type: ignore[arg-type]


@pytest.fixture
def captions(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    seen: list[str] = []
    original = pv.Plotter.add_text

    def record(self: pv.Plotter, text: str, *args: object, **kwargs: object) -> object:
        seen.append(text)
        return original(self, text, *args, **kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr(pv.Plotter, "add_text", record)
    return seen


def test_each_figure_is_written_in_perspective_and_orthographic(
    tmp_path: Path, captions: list[str]
) -> None:
    renderer = PyVistaRenderer(tmp_path / "figs", tmp_path / "viewer")
    files = renderer.render_figures(_bundle())
    names = {f.name for f in files}
    assert names == {"geology_model.png", "geology_model_ortho.png"}
    assert all(f.stat().st_size > 5_000 for f in files)
    perspective = [c for c in captions if "perspective" in c.lower()]
    assert any("perspective, scale indicative" in c.lower() for c in perspective), captions
    ortho = [c for c in captions if "orthographic" in c.lower()]
    assert ortho, captions
    # the orthographic caption states the foreshortening of each axis
    assert any("X" in c and "Y" in c and "RL" in c and "foreshortening" in c for c in ortho)
    assert any("orthographic" in c.lower() and "parallel" in c.lower() for c in captions)
