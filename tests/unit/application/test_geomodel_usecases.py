"""BuildGeologicalModel, BuildBlockModel, ExportInterop and ImportSurface with fakes."""

from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import pytest
from numpy.typing import NDArray

from porphyry_geomodel.application.assemble_bundle import AssembleBundle
from porphyry_geomodel.application.build_block_model import BuildBlockModel, block_definition
from porphyry_geomodel.application.build_geological_model import (
    BuildGeologicalModel,
    holdout_split,
)
from porphyry_geomodel.application.export_interop import (
    ExportInterop,
    FormatResult,
    ImportSurface,
    geometry_error,
)
from porphyry_geomodel.application.render_views import RenderViews
from porphyry_geomodel.application.settings import CompositeSettings
from porphyry_geomodel.domain.block_model import BlockModelDefinition
from porphyry_geomodel.domain.blocks import BlockModel
from porphyry_geomodel.domain.interchange import HoleTrace, InteropBundle, SurfaceFootprint
from porphyry_geomodel.domain.mesh import SurfaceMesh, grid_mesh
from porphyry_geomodel.domain.structural import AIR, StructuralInputs
from tests.unit.application.fakes import FakeRepository, clean_database


@dataclass
class ConstantModel:
    """Predicts one lithology (AND = 0, POR = 2) and the HYP weathering below z = 1000."""

    lithology: int
    ground_z: float = 1500.0

    def lithology_at(self, xyz: NDArray[np.float64]) -> NDArray[np.int8]:
        return np.where(xyz[:, 2] > self.ground_z, AIR, self.lithology).astype(np.int8)

    def weathering_at(self, xyz: NDArray[np.float64]) -> NDArray[np.int8]:
        return np.where(xyz[:, 2] > self.ground_z, AIR, 3).astype(np.int8)

    def topography_at(self, xy: NDArray[np.float64]) -> NDArray[np.float64]:
        return np.full(len(xy), self.ground_z)

    def lithology_on_grid(self, definition: BlockModelDefinition) -> NDArray[np.int8]:
        return self.lithology_at(definition.centroids())


@dataclass
class FakeModeller:
    lithology: int
    built: list[StructuralInputs] = field(default_factory=list)

    def build(self, inputs: StructuralInputs) -> ConstantModel:
        self.built.append(inputs)
        return ConstantModel(self.lithology)


@dataclass
class RecordingReportStore:
    saved: list[object] = field(default_factory=list)

    def save(self, report: object, inputs: StructuralInputs) -> None:
        self.saved.append(report)


@dataclass
class RecordingBlockStore:
    saved: list[tuple[BlockModel, int]] = field(default_factory=list)

    def save(self, model: BlockModel, surfaces: object) -> list[Path]:
        self.saved.append((model, len(list(surfaces))))  # type: ignore[call-overload]
        return [Path("block_model.csv")]


class FlatExtractor:
    def extract(
        self, model: object, definition: BlockModelDefinition, structural: StructuralInputs
    ) -> tuple[SurfaceMesh, ...]:
        xs = np.array([definition.x0, definition.x0 + 10.0])
        return (grid_mesh("topography", xs, xs, np.full((2, 2), 1400.0)),)


def test_holdout_split_is_deterministic_and_disjoint() -> None:
    ids = [f"H{i:02d}" for i in range(10)]
    fit, held = holdout_split(ids, 5)
    assert held == ["H04", "H09"]
    assert set(fit).isdisjoint(held)
    assert holdout_split(ids, 0) == (ids, [])


def test_agreement_is_reported_per_unit_and_held_out() -> None:
    # every clean hole is AND down to 9 m then POR: a constant AND model is right about 45 %
    store = RecordingReportStore()
    uc = BuildGeologicalModel(
        FakeRepository(clean_database(10)),
        FakeModeller(0),
        CompositeSettings(),
        store=store,
        holdout_every=5,
    )
    result = uc.execute()
    v = result.validation
    assert v.n_holes == 10
    assert v.n_holdout_holes == 2
    assert 0.2 < v.lithology.fraction < 0.8
    assert v.lithology.per_unit["AND"] == 1.0
    assert v.lithology.per_unit["POR"] == 0.0
    assert v.weathering.fraction == 1.0  # the clean holes are all HYP
    assert v.holdout is not None
    assert len(store.saved) == 1


def test_modeller_is_built_twice_when_a_holdout_is_requested() -> None:
    modeller = FakeModeller(0)
    BuildGeologicalModel(
        FakeRepository(clean_database(10)), modeller, CompositeSettings(), holdout_every=5
    ).execute()
    assert len(modeller.built) == 2
    assert len(modeller.built[1].collars) < len(modeller.built[0].collars)


def test_block_model_use_case_codes_blocks_and_saves() -> None:
    store = RecordingBlockStore()
    builder = BuildGeologicalModel(
        FakeRepository(clean_database(6)), FakeModeller(2), CompositeSettings()
    )
    result = BuildBlockModel(builder, (40.0, 40.0, 20.0), FlatExtractor(), store).execute()
    d = result.blocks.definition
    assert (d.x0 % 40.0, d.y0 % 40.0, d.z0 % 20.0) == (0.0, 0.0, 0.0)
    assert result.blocks.in_ground.any()
    assert (result.blocks.lithology[result.blocks.in_ground] == 2).all()
    assert (result.blocks.weathering[~result.blocks.in_ground] == AIR).all()
    assert store.saved == [(result.blocks, 1)]
    assert block_definition(result.geology.inputs, (40.0, 40.0, 20.0)) == d


@dataclass
class MemoryArtifacts:
    blocks: BlockModel | None
    surfaces: tuple[SurfaceMesh, ...]
    directory: Path = Path(".")

    def load(self) -> tuple[BlockModel | None, tuple[SurfaceMesh, ...]]:
        return self.blocks, self.surfaces


def test_assemble_bundle_samples_traces_of_every_desurveyable_hole() -> None:
    db = clean_database(4)
    bundle = AssembleBundle(FakeRepository(db), MemoryArtifacts(None, ())).execute()
    assert [t.hole_id for t in bundle.traces] == ["H00", "H01", "H02", "H03"]
    assert all(t.depths[-1] == 20.0 for t in bundle.traces)
    assert bundle.project == "bukit-hijau"


class RecordingRenderer:
    def __init__(self) -> None:
        self.bundles: list[InteropBundle] = []

    def render(self, bundle: InteropBundle) -> list[Path]:
        self.bundles.append(bundle)
        return [Path("a.png")]


def test_render_views_passes_the_assembled_bundle_to_the_renderer() -> None:
    renderer = RecordingRenderer()
    files = RenderViews(
        AssembleBundle(FakeRepository(clean_database(2)), MemoryArtifacts(None, ())), renderer
    ).execute()
    assert files == [Path("a.png")]
    assert len(renderer.bundles[0].traces) == 2


def _bundle() -> InteropBundle:
    trace = HoleTrace("H1", np.array([0.0, 10.0]), np.array([[0.0, 0.0, 10.0], [0.0, 0.0, 0.0]]))
    mesh = grid_mesh("s", np.array([0.0, 1.0]), np.array([0.0, 1.0]), np.zeros((2, 2)))
    return InteropBundle(clean_database(2), (trace,), (mesh,))


class PerfectExporter:
    format_name = "perfect"

    def export(self, bundle: InteropBundle, directory: Path) -> list[Path]:
        self.bundle = bundle
        return [directory / "x"]

    def read_back(self, directory: Path) -> InteropBundle:
        return self.bundle


class ShiftedExporter(PerfectExporter):
    format_name = "shifted"

    def read_back(self, directory: Path) -> InteropBundle:
        b = self.bundle
        shifted = HoleTrace(b.traces[0].hole_id, b.traces[0].depths, b.traces[0].xyz + 1e-3)
        return InteropBundle(b.database, (shifted,), b.surfaces)


class EmptyExporter(PerfectExporter):
    format_name = "empty"

    def export(self, bundle: InteropBundle, directory: Path) -> list[Path]:
        return []


@dataclass
class MemoryReport:
    written: list[FormatResult] = field(default_factory=list)

    def write(self, results: object) -> None:
        self.written = list(results)  # type: ignore[call-overload]


def test_geometry_error_is_zero_for_identical_bundles_and_inf_for_a_missing_hole() -> None:
    b = _bundle()
    assert geometry_error(b, b) == (0.0, ["collars", "traces", "surfaces"])
    lost = InteropBundle(b.database, (), b.surfaces)
    assert "traces" not in geometry_error(b, lost)[1]
    other = InteropBundle(
        b.database, (HoleTrace("X", b.traces[0].depths, b.traces[0].xyz),), b.surfaces
    )
    assert geometry_error(b, other)[0] == float("inf")


def test_export_interop_flags_a_format_that_loses_precision() -> None:
    report = MemoryReport()
    results = ExportInterop(
        [PerfectExporter(), ShiftedExporter(), EmptyExporter()], Path("out"), report
    ).execute(_bundle())
    by_name = {r.format_name: r for r in results}
    assert set(by_name) == {"perfect", "shifted"}  # an exporter with nothing to write is skipped
    assert by_name["perfect"].passed
    assert not by_name["shifted"].passed
    assert abs(by_name["shifted"].max_error_m - 1e-3) < 1e-9
    assert report.written == results


class MeshImporter:
    def read_surface(self, path: Path) -> SurfaceMesh:
        return _bundle().surfaces[0]


class AreaBuilder:
    def build(self, mesh: SurfaceMesh, contour_interval_m: float) -> SurfaceFootprint:
        return SurfaceFootprint(mesh.name, (), (), mesh.area() + contour_interval_m)


class MemoryFootprintStore:
    def __init__(self) -> None:
        self.saved: list[SurfaceFootprint] = []

    def save(self, footprint: SurfaceFootprint) -> Path:
        self.saved.append(footprint)
        return Path("fp.geojson")


def test_import_surface_reads_derives_and_stores() -> None:
    store = MemoryFootprintStore()
    footprint, path = ImportSurface(MeshImporter(), AreaBuilder(), store, 5.0).execute(Path("x.ts"))
    assert footprint.area_m2 == 6.0
    assert path == Path("fp.geojson")
    assert store.saved == [footprint]


# --- spec 004 AC73: where the model's fault comes from ----------------------------------------


def test_a_given_plane_reaches_both_models_and_the_report() -> None:
    from porphyry_geomodel.application.build_geological_model import FaultPlan
    from porphyry_geomodel.domain.structural import FaultSurface

    plane = FaultSurface.from_dip((100.0, 100.0, 1300.0), 70.0, 45.0, 30.0)
    modeller = FakeModeller(0)
    result = BuildGeologicalModel(
        FakeRepository(clean_database(10)), modeller, CompositeSettings(), holdout_every=5,
        fault=FaultPlan(method="plane", plane=plane),
    ).execute()  # fmt: skip
    assert [b.fault for b in modeller.built] == [plane, plane]
    assert result.fault is not None
    assert result.fault.source == "given plane"
    assert result.validation.fault["source"] == "given plane"


def test_without_broken_core_the_derived_fault_is_rejected_and_not_modelled() -> None:
    from porphyry_geomodel.application.build_geological_model import FaultPlan

    modeller = FakeModeller(0)
    result = BuildGeologicalModel(
        FakeRepository(clean_database(10)), modeller, CompositeSettings(), holdout_every=0,
        fault=FaultPlan(method="derived"),
    ).execute()  # fmt: skip
    assert modeller.built[0].fault is None
    assert result.fault is not None
    assert result.fault.interpretation is not None
    assert not result.fault.interpretation.accepted
    assert result.fault.source == "none (interpretation rejected, no fallback)"
    assert "holes" in result.validation.fault["reason"]


def test_method_none_models_no_fault() -> None:
    from porphyry_geomodel.application.build_geological_model import FaultPlan

    modeller = FakeModeller(0)
    BuildGeologicalModel(
        FakeRepository(clean_database(6)), modeller, CompositeSettings(), holdout_every=0,
        fault=FaultPlan(method="none"),
    ).execute()  # fmt: skip
    assert modeller.built[0].fault is None


# --- spec 005 AC84: the DTM is the model topography ---------------------------------------------


def sloping_dtm(x: NDArray[np.float64], y: NDArray[np.float64]) -> NDArray[np.float64]:
    """A DTM 3 m below the clean collars (which sit at 1400 + 0.03 x) and rising to the north."""
    return 1397.0 + 0.03 * x + 0.5 * y


def test_modeller_receives_the_dtm_surface_not_a_collar_interpolation() -> None:
    modeller = FakeModeller(0)
    BuildGeologicalModel(
        FakeRepository(clean_database(8)),
        modeller,
        CompositeSettings(),
        holdout_every=0,
        terrain=sloping_dtm,
        dtm_spacing_m=10.0,
    ).execute()
    inputs = modeller.built[0]
    grid = inputs.topography
    assert grid is not None
    xmin, xmax, ymin, ymax = inputs.extent[:4]
    assert grid.x0 <= xmin
    assert grid.x0 + (grid.nx - 1) * grid.dx >= xmax
    assert grid.y0 <= ymin
    assert grid.y0 + (grid.ny - 1) * grid.dy >= ymax
    assert grid.dx == grid.dy == 10.0
    xy = np.array([[10.0, 20.0], [235.0, 160.0]])
    np.testing.assert_allclose(grid(xy), sloping_dtm(xy[:, 0], xy[:, 1]), atol=1e-6)


def test_every_model_the_use_case_builds_gets_the_dtm() -> None:
    modeller = FakeModeller(0)
    BuildGeologicalModel(
        FakeRepository(clean_database(10)),
        modeller,
        CompositeSettings(),
        holdout_every=5,
        terrain=sloping_dtm,
    ).execute()
    assert len(modeller.built) == 2  # the model and the held-out cross-check
    assert all(b.topography is not None for b in modeller.built)


def test_without_a_terrain_the_modeller_gets_no_dtm() -> None:
    modeller = FakeModeller(0)
    BuildGeologicalModel(
        FakeRepository(clean_database(4)), modeller, CompositeSettings(), holdout_every=0
    ).execute()
    assert modeller.built[0].topography is None


def test_collar_elevations_are_reported_against_the_dtm() -> None:
    result = BuildGeologicalModel(
        FakeRepository(clean_database(8)),
        FakeModeller(0),
        CompositeSettings(),
        holdout_every=0,
        terrain=sloping_dtm,
    ).execute()
    check = result.validation.collar_vs_dtm
    # collar RL minus DTM: 1400 + 0.03 x - (1397 + 0.03 x + 0.5 y), with y = 0 or 80
    assert check["n"] == 8
    assert check["mean_m"] == pytest.approx(3.0 - 0.5 * 40.0)
    assert check["max_abs_m"] == pytest.approx(37.0)
    assert check["rms_m"] == pytest.approx(float(np.sqrt((3.0**2 + 37.0**2) / 2)))


def test_block_model_reaches_the_highest_point_of_the_dtm() -> None:
    builder = BuildGeologicalModel(
        FakeRepository(clean_database(6)),
        FakeModeller(2),
        CompositeSettings(),
        terrain=sloping_dtm,
    )
    inputs = builder.execute(validate=False).inputs
    assert inputs.topography is not None
    peak = inputs.topography.max_rl
    assert peak > inputs.collars[:, 2].max() + 20.0  # the ridge is above every collar
    d = block_definition(inputs, (40.0, 40.0, 20.0))
    assert d.z0 + d.nz * d.dz >= peak
