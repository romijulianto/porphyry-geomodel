"""Block model, section and imported-footprint layers (AC11 completion, UC-5 import back)."""

import numpy as np
import pytest

from porphyry_geomodel.application.block_layers import (
    BlockLayerParams,
    BuildBlockLayers,
    SectionLine,
)
from porphyry_geomodel.domain.block_model import BlockModelDefinition
from porphyry_geomodel.domain.blocks import BlockModel
from porphyry_geomodel.domain.crs import MineGridTransform
from porphyry_geomodel.domain.interchange import SurfaceFootprint

TRANSFORM = MineGridTransform(1000.0, 2000.0, 790000.0, 9540000.0, 27.0, rl_offset=1000.0)


def graded_blocks() -> BlockModel:
    """4 x 4 x 4 blocks of 10 m; Cu grows with x (0.05 to 0.35 %), the top layer is air, one block is unclassified."""
    d = BlockModelDefinition(1000.0, 2000.0, 0.0, 10.0, 10.0, 10.0, 4, 4, 4)
    n = d.n_blocks
    c = d.centroids()
    lith = np.full(n, 2, dtype=np.int8)  # POR
    weath = np.full(n, 3, dtype=np.int8)  # HYP
    lith[c[:, 2] > 30] = -1  # air above 30 m (the AIR code of the block model)
    weath[c[:, 2] > 30] = -1
    cu = 0.05 + 0.1 * np.floor((c[:, 0] - 1000.0) / 10.0)  # 0.05, 0.15, 0.25, 0.35 along x
    au = cu * 0.8
    cls = np.where(cu >= 0.1, 1.0, 0.0)
    cu[lith < 0] = np.nan
    return BlockModel(
        d,
        lith,
        weath,
        extra={"cu_ok": cu, "au_ok": au, "class_code": cls, "est_domain": np.zeros(n)},
    )


class Blocks:
    def load(self) -> BlockModel:
        return graded_blocks()


class FakeTracer:
    def __init__(self) -> None:
        self.calls: list[tuple[int, int]] = []

    def trace(self, x, y, grid, levels):  # type: ignore[no-untyped-def]
        self.calls.append(grid.shape)
        return {lv: [np.array([[x[0], y[0]], [x[-1], y[-1]]])] for lv in levels}


class Footprints:
    def load(self) -> SurfaceFootprint:
        ring = np.array([[1000.0, 2000.0], [1040.0, 2000.0], [1040.0, 2040.0], [1000.0, 2000.0]])
        line = np.array([[1000.0, 2010.0], [1040.0, 2010.0]])
        return SurfaceFootprint("stock_contact", (ring,), ((1015.0, (line,)),), 800.0)


def build(stride: int = 1, footprint: bool = True) -> list:  # type: ignore[type-arg]
    sections = (SectionLine("SEC-A", (1000.0, 2020.0), (1040.0, 2020.0)),)
    uc = BuildBlockLayers(
        Blocks(),
        FakeTracer(),
        Footprints() if footprint else None,
        TRANSFORM,
        32750,
        BlockLayerParams(
            min_cu_pct=0.1,
            stride=stride,
            contour_levels_pct=(0.2, 0.3),
            slice_interval_m=10.0,
        ),
        sections,
    )
    return uc.execute()


def test_block_layer_keeps_only_classified_blocks_above_the_cutoff_with_utm_and_elevation() -> None:
    by_name = {layer.name: layer for layer in build()}
    layer = by_name["bm_block_pt3d"]
    assert layer.epsg == 32750
    assert layer.geometry_type == "Point Z"
    cu = np.asarray(layer.columns["cu_ok_pct"], dtype=float)
    assert cu.min() >= 0.1
    # columns x = 1, 2, 3 of 4 reach 0.1 or more; 3 layers in z; 4 rows in y
    assert layer.n_features == 3 * 3 * 4
    assert set(layer.columns["class_name"]) == {"Inferred"}
    # first block (x=1005 m mine grid, y=2005, rl=5): UTM east/north and elevation = rl - 1000
    e, n = TRANSFORM.to_utm(1015.0, 2005.0)
    assert layer.geometries is not None
    assert any(g.startswith(f"POINT Z ({e:.4f} {n:.4f} -995.0000)") for g in layer.geometries)


def test_stride_thins_the_block_layer_to_a_coarser_grid() -> None:
    full = {layer.name: layer for layer in build(stride=1)}["bm_block_pt3d"]
    thin = {layer.name: layer for layer in build(stride=2)}["bm_block_pt3d"]
    assert 0 < thin.n_features < full.n_features / 4 * 1.5


def test_contours_are_traced_on_slices_and_labelled_with_level_and_elevation() -> None:
    contour = {layer.name: layer for layer in build()}["bm_cu_contour_ln"]
    assert contour.geometry_type == "LineString"
    assert set(contour.columns["level_pct"]) == {0.2, 0.3}
    # slices every 10 m of elevation (blocks at RL 5, 15, 25 are below the 30 m air limit)
    assert len(set(contour.columns["elevation_m"])) >= 1
    assert contour.n_features == 2 * len(set(contour.columns["elevation_m"]))


def test_section_lines_and_imported_footprint_are_transformed_to_utm() -> None:
    by_name = {layer.name: layer for layer in build()}
    sec = by_name["geol_section_ln"]
    assert sec.columns["section_id"] == ["SEC-A"]
    assert sec.columns["length_m"] == [pytest.approx(40.0)]
    foot = by_name["geol_stock_footprint_pl"]
    assert foot.geometry_type == "Polygon"
    assert foot.columns["area_m2"] == [800.0]
    e, n = TRANSFORM.to_utm(1000.0, 2000.0)
    assert foot.geometries is not None
    assert foot.geometries[0].startswith(f"POLYGON (({e:.4f} {n:.4f}")
    cont = by_name["geol_stock_contour_ln"]
    assert cont.columns["elevation_m"] == [15.0]  # RL 1015 m -> elevation 15 m
    assert cont.columns["rl_m"] == [1015.0]


def test_without_an_imported_surface_only_block_and_section_layers_are_built() -> None:
    names = {layer.name for layer in build(footprint=False)}
    assert names == {"bm_block_pt3d", "bm_cu_contour_ln", "geol_section_ln"}


def test_a_block_model_without_grades_yields_no_block_layers() -> None:
    class Ungraded:
        def load(self) -> BlockModel:
            b = graded_blocks()
            return BlockModel(b.definition, b.lithology, b.weathering)

    uc = BuildBlockLayers(Ungraded(), FakeTracer(), None, TRANSFORM, 32750, BlockLayerParams(), ())
    assert uc.execute() == []
