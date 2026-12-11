"""``Renderer`` adapter: static PNG figures with PyVista (off-screen) and the web viewer."""

from pathlib import Path

import numpy as np
import pyvista as pv

from porphyry_geomodel.domain.interchange import InteropBundle
from porphyry_geomodel.infrastructure.viz import scene
from porphyry_geomodel.infrastructure.viz.cartography import (
    Cartography,
    annotate_3d,
    cu_class_labels,
    cu_class_of,
    cu_log_class_edges,
)
from porphyry_geomodel.infrastructure.viz.gltf_export import write_gltf_scene
from porphyry_geomodel.infrastructure.viz.web_viewer import write_viewer

pv.OFF_SCREEN = True

SIZE = (1400, 950)
GRADE_FIGURES = frozenset({"drillholes_cu.png", "geology_model.png"})


PERSPECTIVE_NOTE = "View: perspective, scale indicative (the *_ortho.png figure is to scale)"


class PyVistaRenderer:
    """Draw the static figures twice (perspective and orthographic) and write the viewer.

    The perspective views are kept for depth; their scale bar is indicative. Each figure is also
    drawn with a parallel-projection camera as ``<name>_ortho.png``, with a scale bar that is true
    in the image plane and the foreshortening of each axis stated (AC101).
    """

    def __init__(self, figures_dir: Path, viewer_dir: Path, cu_max_pct: float = 1.0) -> None:
        """Figures go to ``figures_dir``; the viewer to ``viewer_dir/index.html``."""
        self._figures = figures_dir
        self._viewer = viewer_dir
        self._cu_max = cu_max_pct
        self._parallel = False
        self._carto: Cartography | None = None

    def render_figures(self, bundle: InteropBundle) -> list[Path]:
        """Write every static figure in perspective, then in parallel projection."""
        self._figures.mkdir(parents=True, exist_ok=True)
        files: list[Path] = []
        for self._parallel in (False, True):
            drawn = [
                self._drillholes(bundle),
                self._geology(bundle),
                self._cutaway(bundle),
                self._weathering(bundle),
            ]
            files.extend(f for f in drawn if f is not None)
        self._parallel = False
        return files

    def render(self, bundle: InteropBundle) -> list[Path]:
        """Write all figures and the viewer; return the files."""
        files = self.render_figures(bundle)
        files.append(write_viewer(bundle, self._viewer, self._cu_max))
        files.extend(write_gltf_scene(bundle, self._figures / "gltf-scene", self._cu_max))
        return files

    # -- helpers -------------------------------------------------------------------------

    def _plotter(self) -> pv.Plotter:
        plotter = pv.Plotter(off_screen=True, window_size=list(SIZE))
        plotter.set_background("white")
        return plotter

    def _save(self, plotter: pv.Plotter, name: str, title: str) -> Path:
        plotter.add_text(title, position="upper_left", font_size=12, color="black")
        plotter.add_text(self._projection_note(), position="lower_left", font_size=9, color="black")
        if self._parallel:
            name = name.replace(".png", "_ortho.png")
        if name in GRADE_FIGURES:
            plotter.add_text(
                "Cu by log class; grey = interval not assayed",
                position="lower_right",
                font_size=9,
                color="black",
            )
        path = self._figures / name
        plotter.screenshot(str(path))
        plotter.close()
        return path

    def _surface(self, bundle: InteropBundle, name: str) -> pv.PolyData | None:
        for s in bundle.surfaces:
            if s.name == name:
                return scene.polydata(s)
        return None

    def _projection_note(self) -> str:
        """Caption of the projection: what the scale bar of this view means."""
        if not self._parallel or self._carto is None or self._carto.foreshortening is None:
            return PERSPECTIVE_NOTE
        fx, fy, fz = self._carto.foreshortening
        return (
            "Orthographic view (parallel projection): the scale bar is true in the image plane; "
            f"axis foreshortening X {fx:.2f}, Y {fy:.2f}, RL {fz:.2f} (RL includes any "
            "vertical exaggeration)"
        )

    def _camera(
        self, plotter: pv.Plotter, mesh: pv.DataSet, zoom: float = 1.0, z_scale: float = 1.0
    ) -> None:
        """Annotate the scene (axes, scale bar, north arrow) and frame it in an isometric view."""
        x0, x1, y0, y1, z0, z1 = mesh.bounds
        padx, pady = 0.14 * (x1 - x0), 0.12 * (y1 - y0)
        plotter.camera_position = "iso"
        plotter.camera.azimuth = -35
        plotter.camera.parallel_projection = self._parallel
        plotter.reset_camera(bounds=(x0 - padx, x1 + padx, y0 - pady, y1 + pady, z0, z1))
        plotter.camera.zoom(zoom)
        self._carto = annotate_3d(
            plotter,
            (x0, x1, y0, y1, z0, z1),
            z_scale=z_scale,
            camera_position=tuple(plotter.camera.position),
            parallel=self._parallel,
        )

    @staticmethod
    def _add_grade_traces(plotter: pv.Plotter, traces: pv.PolyData, radius: float) -> None:
        """Drillhole tubes coloured by Cu in doubling log classes, class limits on the colour bar."""
        cu = np.asarray(traces.point_data["Cu_pct"], dtype=float)
        edges = cu_log_class_edges(cu)
        traces.point_data["Cu_class"] = cu_class_of(cu, edges)
        labels = cu_class_labels(edges)
        n = len(labels)
        plotter.add_mesh(
            traces.tube(radius=radius),
            scalars="Cu_class",
            cmap="viridis",
            n_colors=n,
            clim=(0.0, float(n - 1)),
            annotations=dict(enumerate(labels)),
            nan_color="lightgrey",
            scalar_bar_args={
                "title": " ",
                "n_labels": 0,
                "color": "black",
                "vertical": True,
                "position_x": 0.90,
                "position_y": 0.25,
                "height": 0.5,
                "width": 0.06,
            },
        )
        width, height = plotter.window_size
        plotter.add_text(
            "Cu (%)", position=(int(0.885 * width), int(0.80 * height)), font_size=12, color="black"
        )

    # -- figures -------------------------------------------------------------------------

    def _drillholes(self, bundle: InteropBundle) -> Path | None:
        if not bundle.traces:
            return None
        plotter = self._plotter()
        traces = scene.traces_polydata(bundle)
        self._add_grade_traces(plotter, traces, 3.0)
        topo = self._surface(bundle, "topography")
        if topo is not None:
            plotter.add_mesh(topo, color="#c8d3c0", opacity=0.35, show_edges=False)
        self._camera(plotter, traces)
        return self._save(
            plotter, "drillholes_cu.png", "Drillholes coloured by Cu, log classes (synthetic)"
        )

    def _geology(self, bundle: InteropBundle) -> Path | None:
        stock = self._surface(bundle, "stock_contact")
        if stock is None:
            return None
        plotter = self._plotter()
        plotter.add_mesh(
            stock, color=scene.LITHOLOGY_COLOURS["POR"], opacity=0.85, smooth_shading=True
        )
        for name in ("dyke_wall_lower", "dyke_wall_upper"):
            wall = self._surface(bundle, name)
            if wall is not None:
                plotter.add_mesh(wall, color=scene.LITHOLOGY_COLOURS["DYK"], opacity=0.55)
        topo = self._surface(bundle, "topography")
        if topo is not None:
            plotter.add_mesh(topo, color="#c8d3c0", opacity=0.25)
        focus: pv.DataSet = stock
        if bundle.traces:
            focus = scene.traces_polydata(bundle)
            self._add_grade_traces(plotter, focus, 2.0)
        plotter.add_legend(
            [
                ["Diorite porphyry stock", scene.LITHOLOGY_COLOURS["POR"]],
                ["Late barren dyke", scene.LITHOLOGY_COLOURS["DYK"]],
                ["Topography", "#c8d3c0"],
            ],
            bcolor="white",
            border=True,
        )
        self._camera(plotter, focus, zoom=1.1)
        return self._save(
            plotter,
            "geology_model.png",
            "Geological model: stock, dyke and drillholes (Cu, log classes)",
        )

    def _cutaway(self, bundle: InteropBundle) -> Path | None:
        if bundle.blocks is None:
            return None
        grid = scene.block_grid(bundle.blocks)
        scene.colour_cells(grid, "lith", scene.LITHOLOGY_COLOURS, scene.LITHOLOGY_CODES)
        ground = scene.in_ground(grid)
        x0, x1, y0, y1, z0, z1 = ground.bounds
        # remove the north-east quadrant above the mid-depth so the stock core is visible
        cut = ground.clip_box(
            bounds=((x0 + x1) / 2, x1 + 1, (y0 + y1) / 2, y1 + 1, z0 + (z1 - z0) * 0.25, z1 + 1),
            invert=True,
            crinkle=True,
        )
        plotter = self._plotter()
        plotter.add_mesh(cut, scalars="rgb", rgb=True, show_edges=False, lighting=False)
        plotter.add_legend(
            scene.legend(scene.LITHOLOGY_COLOURS, scene.LITHOLOGY_NAMES),
            bcolor="white",
            border=True,
        )
        self._camera(plotter, ground)
        return self._save(plotter, "cutaway_section.png", "Block model cutaway by lithology")

    def _weathering(self, bundle: InteropBundle) -> Path | None:
        if bundle.blocks is None:
            return None
        grid = scene.block_grid(bundle.blocks)
        scene.colour_cells(grid, "weath", scene.WEATHERING_COLOURS, scene.WEATHERING_CODES)
        ground = scene.in_ground(grid)
        x0, x1, y0, y1, _z0, z1 = ground.bounds
        plotter = self._plotter()
        # The weathering profile is a thin shell below topography: two orthogonal sections
        # through the middle, cut to the top 120 m and drawn with 3x vertical exaggeration.
        top = np.flatnonzero(ground.cell_centers().points[:, 2] > z1 - 120.0)
        shell = ground.extract_cells(top)
        centre = ((x0 + x1) / 2, (y0 + y1) / 2, z1 - 60.0)
        for normal in ("x", "y"):
            sl = shell.slice(normal=normal, origin=centre)
            if sl.n_cells:
                plotter.add_mesh(
                    sl.scale((1.0, 1.0, 3.0), inplace=False),
                    scalars="rgb",
                    rgb=True,
                    lighting=False,
                )
        plotter.add_legend(
            scene.legend(scene.WEATHERING_COLOURS, scene.WEATHERING_NAMES),
            bcolor="white",
            border=True,
        )
        self._camera(plotter, shell.scale((1.0, 1.0, 3.0), inplace=False), z_scale=3.0)
        return self._save(
            plotter,
            "weathering_profile.png",
            "Weathering profile (two sections, 3x vertical; RL axis shows true RL)",
        )
