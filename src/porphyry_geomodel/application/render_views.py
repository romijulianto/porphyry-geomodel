"""Use case: render the static figures and the interactive viewer."""

from pathlib import Path

from porphyry_geomodel.application.assemble_bundle import AssembleBundle
from porphyry_geomodel.application.geomodel_ports import Renderer


class RenderViews:
    """Assemble the curated data and the model, then hand them to the renderer."""

    def __init__(self, assemble: AssembleBundle, renderer: Renderer) -> None:
        """Wire the bundle assembler and the renderer."""
        self._assemble = assemble
        self._renderer = renderer

    def execute(self) -> list[Path]:
        """Write the views; returns the files."""
        return self._renderer.render(self._assemble.execute())
