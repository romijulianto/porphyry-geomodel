"""AC19: prospectivity raster, ranked targets and a ROC AUC of at least 0.80 against the truth."""

import csv
from pathlib import Path

import numpy as np
import pyogrio
import rasterio

from porphyry_geomodel.infrastructure.targeting_io import TruthFootprint
from porphyry_geomodel.interfaces import gis_container as gc
from tests.integration.gis.conftest import GisWorkspace


def test_prospectivity_validates_against_the_true_footprint(gis_workspace: GisWorkspace) -> None:
    s = gis_workspace.settings
    result = gc.build_targeting(s).execute()
    assert result.auc >= s.gis.targeting.min_auc
    # The leached cap (spec 003 AC48) strips Cu from the top of the stock, so the true footprint
    # (mean Cu above 0.30 % in the top 100 m) is now a few cells on the 50 m grid, not tens of cells.
    assert result.n_footprint_cells >= 3
    assert result.targets
    assert result.targets[0].rank == 1
    assert result.targets[0].region.integrated_score >= result.targets[-1].region.integrated_score


def test_auc_is_also_reported_without_the_drilling_derived_layer(
    gis_workspace: GisWorkspace,
) -> None:
    """The contact layer comes from drilling, so the headline AUC is partly circular: the AUC
    without that layer is reported next to it (the two can be equal when the surface evidence
    alone already ranks the footprint first)."""
    result = gc.build_targeting(gis_workspace.settings).execute()
    assert 0.5 < result.auc_without_contact <= 1.0
    text = (gis_workspace.settings.paths.outputs_dir / "targets" / "targeting_report.md").read_text(
        encoding="utf-8"
    )
    assert "without the drilling-derived contact layer" in text
    assert "consistency check, not a blind test" in text


def test_products_are_written_with_declared_epsg(gis_workspace: GisWorkspace) -> None:
    s = gis_workspace.settings
    gc.build_targeting(s).execute()
    tif = gc.gis_dir(s) / "target_prospectivity.tif"
    with rasterio.open(tif) as src:
        data = src.read(1, masked=True)
        assert src.crs.to_epsg() == 9490
    assert float(data.min()) >= 0.0
    assert float(data.max()) <= 1.0
    layer = pyogrio.read_dataframe(gis_workspace.gpkg, layer="target_drill_pl")
    assert layer.crs.to_epsg() == 9490
    assert layer["rank"].tolist() == sorted(layer["rank"].tolist())
    assert layer["rationale"].str.len().min() > 20
    with (s.paths.outputs_dir / "targets" / "targets.csv").open(encoding="utf-8") as fh:
        rows = list(csv.DictReader(fh))
    assert rows[0]["target_id"] == "T01"
    report = (s.paths.outputs_dir / "targets" / "targeting_report.md").read_text(encoding="utf-8")
    assert "ROC AUC" in report
    assert "SYNTHETIC" in report


def test_the_target_polygon_covers_the_true_footprint_centre(gis_workspace: GisWorkspace) -> None:
    s = gis_workspace.settings
    result = gc.build_targeting(s).execute()
    truth = TruthFootprint(
        s.paths.truth_dir / "true_field.npz",
        gc.build_transform(s),
        s.synth.stock.apex_rl,
        s.gis.targeting.truth_window_m,
        s.gis.targeting.truth_cu_threshold_pct,
    )
    footprint, covered = truth.footprint(result.grid)
    rows, cols = np.nonzero(footprint & covered)
    in_target = result.target_labels[rows, cols] > 0
    assert in_target.mean() > 0.5  # most of the true footprint lies inside a ranked target


def test_prospectivity_does_not_depend_on_the_truth(
    gis_workspace: GisWorkspace, tmp_path: Path
) -> None:
    """Truth only validates: a different truth file changes the AUC, never the prospectivity."""
    s = gis_workspace.settings
    a = gc.build_targeting(s).execute()
    other = tmp_path / "truth"
    other.mkdir()
    with np.load(s.paths.truth_dir / "true_field.npz") as t:
        arrays = {k: t[k] for k in t.files}
    arrays["cu_pct"] = np.flip(arrays["cu_pct"], axis=0).copy()
    np.savez_compressed(other / "true_field.npz", **arrays)
    s2 = s.model_copy(update={"paths": s.paths.model_copy(update={"truth_dir": other})})
    b = gc.build_targeting(s2).execute()
    assert np.array_equal(a.prospectivity, b.prospectivity, equal_nan=True)
    assert a.auc != b.auc


def test_magnetic_evidence_is_the_analytic_signal_not_the_total_field(
    gis_workspace: GisWorkspace,
) -> None:
    s = gis_workspace.settings
    assert s.gis.targeting.magnetic_evidence == "analytic_signal"
    result = gc.build_targeting(s).execute()
    assert result.params.magnetic_evidence == "analytic_signal"
    from porphyry_geomodel.infrastructure.raster import read_geotiff

    _, tmi, _ = read_geotiff(gc.gis_dir(s) / "geophys_mag_tmi.tif")
    mag = result.memberships["magnetic"]
    by_tmi = np.clip((tmi - 20.0) / 230.0, 0, 1)
    ok = np.isfinite(mag) & np.isfinite(by_tmi)
    assert not np.allclose(mag[ok], by_tmi[ok])  # a different evidence layer, not a relabel


def test_tmi_evidence_stays_available_by_explicit_choice(gis_workspace: GisWorkspace) -> None:
    s = gis_workspace.settings
    t = s.gis.targeting.model_copy(update={"magnetic_evidence": "tmi"})
    s2 = s.model_copy(update={"gis": s.gis.model_copy(update={"targeting": t})})
    result = gc.build_targeting(s2).execute()
    assert result.params.magnetic_evidence == "tmi"


def test_validation_report_carries_ablation_success_rate_and_spatial_cv(
    gis_workspace: GisWorkspace,
) -> None:
    s = gis_workspace.settings
    result = gc.build_targeting(s).execute()
    v = result.validation
    assert v.auc == result.auc
    assert set(v.layer_auc) == {"geochem", "magnetic", "contact", "structure"}
    assert v.success_full[-1] == 1.0
    text = (s.paths.outputs_dir / "targets" / "targeting_report.md").read_text(encoding="utf-8")
    for expected in (
        "Layer ablation",
        "Success-rate curve",
        "Blocked spatial cross-validation",
        "contact layer",
    ):
        assert expected in text, expected
    assert (s.paths.outputs_dir / "targets" / "success_rate.csv").exists()


def test_the_report_states_the_bootstrap_interval_the_positive_count_and_the_soil_only_grid(
    gis_workspace: GisWorkspace,
) -> None:
    """AC81: AUC with a seeded bootstrap interval, the number of positive cells, soil gridded
    alone and the rock chips posted (biased outcrop samples with a different support)."""
    s = gis_workspace.settings
    result = gc.build_targeting(s).execute()
    v = result.validation
    assert v.auc_ci.lower <= result.auc <= v.auc_ci.upper
    assert v.n_positive == result.n_footprint_cells
    assert [m.medium for m in result.posted_geochem] == ["rockchip"]
    text = (s.paths.outputs_dir / "targets" / "targeting_report.md").read_text(encoding="utf-8")
    assert f"{v.n_positive} positive cells" in text
    assert "bootstrap" in text
    assert "95 %" in text
    assert "soil survey alone" in text
    assert "rock chips" in text
    assert "not gridded" in text
    # the same seed reproduces the interval
    again = gc.build_targeting(s).execute().validation.auc_ci
    assert (again.lower, again.upper) == (v.auc_ci.lower, v.auc_ci.upper)
