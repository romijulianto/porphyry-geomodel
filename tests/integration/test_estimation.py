"""Estimation adapters and the pgm estimate / report commands on a small fabricated deposit."""

import csv
import json
from dataclasses import replace
from pathlib import Path

import gstools as gs
import numpy as np
import pytest
import yaml
from typer.testing import CliRunner

from porphyry_geomodel.application.estimation_models import (
    EstimationRequest,
    FittedVariogram,
    SearchParams,
    SearchRule,
    VariogramRequest,
    VariographyParams,
)
from porphyry_geomodel.domain.block_model import BlockModelDefinition
from porphyry_geomodel.domain.blocks import BlockModel
from porphyry_geomodel.domain.kriging import block_variance, discretisation_offsets, krige_batch
from porphyry_geomodel.domain.variography import (
    ExperimentalVariogram,
    FitAssessment,
    FitCriteria,
    Structure,
    VariogramModel,
)
from porphyry_geomodel.infrastructure.estimation.estimators import (
    InverseDistanceEstimator,
    LocalOrdinaryKriging,
    NearestNeighbourEstimator,
)
from porphyry_geomodel.infrastructure.estimation.search import scaled
from porphyry_geomodel.infrastructure.estimation.stores import (
    CsvDuplicateSource,
    FileGradeBlockStore,
    FileVariogramStore,
    NpzTruthSource,
)
from porphyry_geomodel.infrastructure.estimation.variography import CorrelogramVariogramFitter
from porphyry_geomodel.infrastructure.interop.block_csv import read_block_csv, write_block_csv
from porphyry_geomodel.interfaces.cli import app
from tests.conftest import CI_SMALL

runner = CliRunner()
MODEL = VariogramModel(0.05, (Structure("spherical", 0.95, (60.0, 40.0, 30.0)),), azimuth_deg=315.0)


def request_from(xyz: np.ndarray, values: np.ndarray, holes: np.ndarray, centroids: np.ndarray,
                 **search: float) -> EstimationRequest:  # fmt: skip
    return EstimationRequest(
        "POR_HYP", "cu", xyz, values, holes, centroids, (10.0, 10.0, 10.0),
        SearchParams((60.0, 40.0, 30.0), 315.0, **{"min_samples": 1, "max_samples": 8, **search}),  # type: ignore[arg-type]
        MODEL, (2, 2, 2),
    )  # fmt: skip


def test_engine_matches_a_direct_solve_and_leaves_far_blocks_unestimated() -> None:
    rng = np.random.default_rng(5)
    xyz = rng.uniform(0, 80, (30, 3))
    values = rng.uniform(0.1, 1.0, 30)
    holes = np.arange(30)
    near = xyz[:6].mean(axis=0)
    centroids = np.vstack([near, [900.0, 900.0, 900.0]])
    out = LocalOrdinaryKriging().estimate(
        request_from(xyz, values, holes, centroids, max_samples=30)
    )
    assert np.isnan(out.estimate[1])
    assert out.n_samples[1] == 0
    # direct solve with every sample inside the ellipsoid
    a = np.radians(315.0)
    axes = np.array([[np.sin(a), np.cos(a), 0], [np.cos(a), -np.sin(a), 0], [0, 0, 1]])
    inside = np.linalg.norm(((xyz - near) @ axes.T) / np.array([60.0, 40.0, 30.0]), axis=1) <= 1.0
    off = discretisation_offsets((10.0, 10.0, 10.0), (2, 2, 2))
    ref = krige_batch(MODEL, near[None], xyz[inside][None], values[inside][None],
                      np.ones((1, int(inside.sum())), bool), off, block_variance(MODEL, off))  # fmt: skip
    assert out.n_samples[0] == inside.sum()
    assert out.estimate[0] == pytest.approx(max(ref.estimate[0], 0.0), abs=1e-9)
    assert out.variance[0] == pytest.approx(ref.variance[0], abs=1e-9)
    assert out.slope[0] == pytest.approx(ref.slope[0], abs=1e-9)


def test_kriging_without_a_model_is_refused() -> None:
    req = request_from(np.zeros((3, 3)), np.ones(3), np.arange(3), np.zeros((1, 3)))
    with pytest.raises(ValueError, match="variogram"):
        LocalOrdinaryKriging().estimate(EstimationRequest(**{**req.__dict__, "model": None}))


def test_nn_idw_and_hole_cap() -> None:
    xyz = np.array([[10.0, 0, 0], [20.0, 0, 0], [30.0, 0, 0], [0, 25.0, 0]])
    values = np.array([1.0, 2.0, 3.0, 4.0])
    holes = np.array([0, 0, 0, 1])
    centroids = np.array([[0.0, 0.0, 0.0]])
    req = request_from(xyz, values, holes, centroids)
    nn = NearestNeighbourEstimator().estimate(req)
    assert nn.estimate[0] == 1.0
    idw = InverseDistanceEstimator().estimate(req)
    w = 1.0 / np.array([10.0, 20.0, 30.0, 25.0]) ** 2
    assert idw.estimate[0] == pytest.approx((w * values).sum() / w.sum())
    capped = InverseDistanceEstimator().estimate(
        request_from(xyz, values, holes, centroids, max_per_hole=1)
    )
    w2 = 1.0 / np.array([10.0, 25.0]) ** 2
    assert capped.estimate[0] == pytest.approx((w2 * np.array([1.0, 4.0])).sum() / w2.sum())
    assert capped.n_holes[0] == 2
    assert capped.n_samples[0] == 2


def test_fitter_recovers_a_known_anisotropic_range() -> None:
    model = gs.Spherical(
        dim=3, var=1.0, len_scale=[120.0, 60.0, 40.0], angles=[np.radians(90 - 315), 0.0, 0.0]
    )
    srf = gs.SRF(model, seed=11, mode_no=400)
    rng = np.random.default_rng(2)
    collars = rng.uniform(0, 600, (300, 2))  # ~35 m spacing: enough pairs for the fans
    z = np.arange(0.0, 200.0, 4.0)
    xyz = np.array([[x, y, 200.0 - d] for x, y in collars for d in z])
    holes = np.repeat(np.arange(len(collars)), len(z))
    along = np.tile(z + 2.0, len(collars))
    values = np.asarray(srf((xyz[:, 0], xyz[:, 1], xyz[:, 2]))) + 3.0
    params = VariographyParams(max_structures=1, min_composites=10, max_points=8000, lag_m=25.0)
    request = VariogramRequest(
        "T", "cu", xyz, values, params, holes, along, np.full(len(values), 4.0)
    )
    fit = CorrelogramVariogramFitter().fit(request)
    r = fit.model.effective_ranges()
    assert r[0] > r[1]  # major longer than the semi-major
    assert 0.5 * 120 < r[0] < 2.5 * 120
    # the fans find the N315 elongation (an axis: 315 and 135 are the same direction)
    off = abs(fit.model.azimuth_deg - 315.0) % 180.0
    assert min(off, 180.0 - off) <= 15.0
    assert abs(fit.model.plunge_deg) <= 15
    assert fit.model.total_sill == pytest.approx(float(np.var(values)), rel=0.25)
    # the experimental directions are the axes of the fitting frame, not a ranking by range
    assert [e.direction for e in fit.experimental] == ["axis 1", "axis 2", "axis 3", "downhole"]
    assert fit.nugget_source == "downhole intercept"
    assert fit.assessment is not None
    assert fit.assessment.passed
    assert fit.model.meta["n_structures"] == 1


def test_a_thin_sheet_is_zonal_across_with_the_declared_finite_cap() -> None:
    field = gs.SRF(gs.Spherical(dim=2, var=1.0, len_scale=[150.0, 90.0]), seed=4, mode_no=300)
    rng = np.random.default_rng(6)
    collars = rng.uniform(0, 800, (220, 2))
    z = np.arange(0.0, 16.0, 4.0)  # a 16 m sheet
    xyz = np.array([[x, y, 100.0 - d] for x, y in collars for d in z])
    holes = np.repeat(np.arange(len(collars)), len(z))
    values = np.asarray(field((xyz[:, 0], xyz[:, 1]))) + 3.0 + rng.normal(0, 0.2, len(xyz))
    params = VariographyParams(min_composites=10, max_points=4000, zonal_range_m=9000.0)
    request = VariogramRequest(
        "S", "cu", xyz, values, params, holes, np.tile(z + 2.0, len(collars)),
        np.full(len(values), 4.0), thin=True,
    )  # fmt: skip
    fit = CorrelogramVariogramFitter().fit(request)
    for st in fit.model.structures:
        assert all(np.isfinite(st.ranges))
        assert st.zonal[2]  # across the sheet: declared, finite
        assert st.ranges[2] == 9000.0
    assert all("axis 3" in axes for axes in fit.model.meta["zonal_axes"])


def test_block_store_round_trips_grade_columns_and_exports_them(tmp_path: Path) -> None:
    d = BlockModelDefinition(0, 0, 0, 10, 10, 10, 3, 2, 2)
    lith = np.full(d.n_blocks, 1, dtype=np.int8)
    weath = np.full(d.n_blocks, 3, dtype=np.int8)
    lith[0], weath[0] = -1, -1
    cu = np.linspace(0.1, 1.2, d.n_blocks)
    cu[3] = np.nan
    model = BlockModel(
        d, lith, weath, extra={"cu_ok": cu, "class_code": np.where(np.isnan(cu), np.nan, 2.0)}
    )
    write_block_csv(model, tmp_path / "block_model.csv")
    (tmp_path / "block_model.json").write_text(json.dumps({"columns": "x"}), encoding="utf-8")
    store = FileGradeBlockStore(tmp_path)
    back = store.load()
    assert set(back.extra) == {"cu_ok", "class_code"}
    assert back.extra["cu_ok"][1] == pytest.approx(cu[1], abs=1e-6)
    assert np.isnan(back.extra["cu_ok"][3])
    assert np.isnan(back.extra["cu_ok"][0])
    store.save(back)
    meta = json.loads((tmp_path / "block_model.json").read_text(encoding="utf-8"))
    assert meta["columns"].endswith("cu_ok,class_code")
    with (tmp_path / "block_model.csv").open(encoding="utf-8") as fh:
        header = next(csv.reader(fh))
    assert header[-2:] == ["cu_ok", "class_code"]
    assert read_block_csv(tmp_path / "block_model.csv").extra["cu_ok"][5] == pytest.approx(
        cu[5], abs=1e-6
    )
    with pytest.raises(FileNotFoundError, match="blockmodel"):
        FileGradeBlockStore(tmp_path / "missing").load()


def test_truth_source_reads_the_cell_containing_each_point(tmp_path: Path) -> None:
    xs, ys, zs = np.array([5.0, 15.0]), np.array([5.0, 15.0]), np.array([5.0, 15.0])
    cu = np.arange(8, dtype=np.float32).reshape(2, 2, 2)
    np.savez(tmp_path / "t.npz", x=xs, y=ys, z=zs, cu_pct=cu, au_ppm=cu / 10)
    truth = NpzTruthSource(tmp_path / "t.npz")
    got_cu, got_au, offset = truth.at(
        np.array([[5.0, 5.0, 5.0], [14.0, 6.0, 15.0], [99.0, 5.0, 5.0]])
    )
    assert got_cu[0] == 0
    assert got_cu[1] == cu[1, 0, 1]
    assert got_au[1] == pytest.approx(cu[1, 0, 1] / 10)
    assert np.isnan(got_cu[2])
    assert offset == pytest.approx(1.0)


# ---------------------------------------------------------------- end to end on a fabricated deposit


def fabricate(tmp_path: Path) -> Path:
    """Composites, block model and true field of a smooth elongated zone; returns the config."""
    base = tmp_path
    rng = np.random.default_rng(8)
    d = BlockModelDefinition(0, 0, 0, 20, 20, 20, 16, 16, 8)
    cen = d.centroids()

    def field(xyz: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        r2 = (
            ((xyz[:, 0] - 160) / 110) ** 2
            + ((xyz[:, 1] - 160) / 70) ** 2
            + ((xyz[:, 2] - 80) / 120) ** 2
        )
        cu = 0.05 + 0.9 * np.exp(-r2)
        return cu, 0.8 * cu

    lith = np.where(
        ((cen[:, 0] - 160) / 90) ** 2 + ((cen[:, 1] - 160) / 60) ** 2 < 1.0, 2, 1
    ).astype(np.int8)
    weath = np.full(d.n_blocks, 3, dtype=np.int8)
    (base / "outputs" / "model").mkdir(parents=True)
    write_block_csv(BlockModel(d, lith, weath), base / "outputs" / "model" / "block_model.csv")
    (base / "outputs" / "model" / "block_model.json").write_text("{}", encoding="utf-8")
    holes = [(x, y) for x in range(40, 300, 40) for y in range(40, 300, 40)]
    rows = []
    for h, (x, y) in enumerate(holes):
        for i in range(0, 38):
            p = np.array([[x + 0.2 * i, y, 155.0 - 4.0 * i]])
            cu, au = field(p)
            cu = float(cu[0] * rng.lognormal(0, 0.1))
            au = float(au[0] * rng.lognormal(0, 0.1))
            dom = "POR-HYP" if ((x - 160) / 90) ** 2 + ((y - 160) / 60) ** 2 < 1.0 else "VCL-HYP"
            rows.append(
                [
                    f"H{h:03d}",
                    4 * i,
                    4 * i + 4,
                    dom,
                    f"{p[0, 0]:.2f}",
                    f"{p[0, 1]:.2f}",
                    f"{p[0, 2]:.2f}",
                    f"{cu:.5f}",
                    f"{au:.5f}",
                    f"{cu:.5f}",
                    f"{au:.5f}",
                    "4",
                    "4",
                ]
            )
    (base / "processed").mkdir()
    with (base / "processed" / "composites.csv").open("w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh, lineterminator="\n")
        w.writerow(
            [
                "hole_id",
                "from_m",
                "to_m",
                "domain",
                "x",
                "y",
                "z",
                "cu_pct",
                "au_ppm",
                "cu_capped_pct",
                "au_capped_ppm",
                "cu_length_m",
                "au_length_m",
            ]
        )
        w.writerows(rows)
    xs, ys, zs = (np.arange(10.0, 320.0, 20.0),) * 2 + (np.arange(10.0, 160.0, 20.0),)
    gx, gy, gz = np.meshgrid(xs, ys, zs, indexing="ij")
    tcu, tau = field(np.column_stack([gx.ravel(), gy.ravel(), gz.ravel()]))
    (base / "truth").mkdir()
    np.savez(
        base / "truth" / "true_field.npz",
        x=xs,
        y=ys,
        z=zs,
        cu_pct=tcu.reshape(gx.shape).astype(np.float32),
        au_ppm=tau.reshape(gx.shape).astype(np.float32),
    )
    data = yaml.safe_load(CI_SMALL.read_text(encoding="utf-8"))
    data["paths"] = {
        k: str(base / v)
        for k, v in {
            "raw_dir": "raw",
            "truth_dir": "truth",
            "processed_dir": "processed",
            "outputs_dir": "outputs",
        }.items()
    }
    data["estimation"] = {
        "eda": {"decluster_sizes": [40, 80, 120]},
        "variography": {
            "min_composites": 100,
            "max_structures": 1,
            "lag_m": 25,
            "max_lags": 10,
            "max_points": 3000,
            "min_range_m": 15,
        },
        "search": {"min_radius_m": 80, "max_radius_m": 250, "discretisation": [2, 2, 2]},
        "validation": {"swath_width_m": 60},
        # the fabricated deposit sits at the mine-grid origin, outside the configured permit: its
        # shell is tested without the land-status constraints (those: test_pit_constraint_report)
        "resource": {
            "indicated_min_efficiency": 0.2,
            "inferred_max_nearest_m": 200,
            "pit": {"constraints": []},
        },
        "docs_dir": str(base / "docs"),
        "ofr_file": str(base / "missing_ofr.txt"),
    }
    path = base / "config.yaml"
    path.write_text(yaml.safe_dump(data), encoding="utf-8")
    return path


def test_estimate_and_report_commands_on_a_fabricated_deposit(tmp_path: Path) -> None:
    cfg = str(fabricate(tmp_path))
    res = runner.invoke(app, ["estimate", "--config", cfg])
    assert res.exit_code == 0, res.output
    assert "vs truth cu" in res.output
    out = tmp_path / "outputs" / "estimation"
    for name in ("domain_statistics.csv", "eda_report.md", "variograms/variogram_POR_HYP_cu.json", "variograms/variogram_POR_HYP_cu.png",
                 "variograms/variogram_models.csv", "validation_report.md", "validation.json", "swaths/swath_all_cu.png",
                 "visual_check_section.png", "truth_scatter.png"):  # fmt: skip
        assert (out / name).exists(), name
    summary = json.loads((out / "validation.json").read_text(encoding="utf-8"))
    cu = next(t for t in summary["truth"] if t["domain"] == "ALL" and t["element"] == "cu")[
        "metrics"
    ]
    assert cu["ok"]["rmse"] < cu["nn"]["rmse"]
    assert (tmp_path / "docs" / "est_variogram_POR_HYP_cu.png").exists()
    check_variogram_exports(out / "variograms")
    blocks = read_block_csv(tmp_path / "outputs" / "model" / "block_model.csv")
    assert {"cu_ok", "au_ok", "cu_kvar", "cu_slope", "class_code", "est_domain"} <= set(
        blocks.extra
    )
    # spec 005 AC95: the evidence of the classification is in the block model
    assert {"cu_ke", "nearest_m", "range_ratio"} <= set(blocks.extra)
    assert np.isfinite(blocks.extra["cu_ok"]).sum() > 100
    rep = runner.invoke(app, ["report", "--config", cfg])
    assert rep.exit_code == 0, rep.output
    text = (out / "resource_report.md").read_text(encoding="utf-8")
    assert (
        "not a Mineral Resource estimate under the JORC Code (2012) or the KCMI Code (2017)" in text
    )
    assert "no Competent Person has signed it" in text
    assert "USGS OFR 2008-1155 file is not present" in text
    for name in ("resource_table.csv", "grade_tonnage.csv", "grade_tonnage_curve.png",
                 "resource_statement.csv", "kna_report.md", "kna.csv", "contact_report.md"):  # fmt: skip
        assert (out / name).exists(), name
    assert "inside the illustrative pit shell" in text
    # ADR-0026: the intercept-support rule of the classification is stated with its distance
    assert "with no composite of their own domain within 45 m" in text
    # spec 005 AC95: the rule is stated with its thresholds (efficiency 0.2 in this config)
    assert "first-structure Cu variogram ellipsoid" in text
    assert "kriging efficiency is at least 0.2" in text
    assert "slope of regression at least 0.6" in text
    assert "nearest composite lies within 200 m" in text
    assert "not from the known truth" in text
    # no curated density table in this fabricated deposit: every domain keeps the assumed density
    assert "Density by estimation domain" in text
    assert "| POR_HYP | 0 | n/a | assumed |" in text
    meta = json.loads(
        (tmp_path / "outputs" / "model" / "block_model.json").read_text(encoding="utf-8")
    )
    assert "sub_block_size_m" in meta
    summary_cv = json.loads((out / "validation.json").read_text(encoding="utf-8"))
    assert summary_cv["cross_validation"]
    assert summary_cv["truth"][0]["support"] == "parent"
    with (out / "resource_table.csv").open(encoding="utf-8") as fh:
        rows = list(csv.DictReader(fh))
    cutoffs = {float(r["cutoff_cu_pct"]) for r in rows}
    assert cutoffs == {0.2, 0.3, 0.4}
    all_rows = [r for r in rows if r["domain"] == "All" and r["class"] == "All classes"]
    tonnes = {float(r["cutoff_cu_pct"]): float(r["tonnes"]) for r in all_rows}
    assert tonnes[0.2] >= tonnes[0.3] >= tonnes[0.4] > 0


def test_duplicate_source_pairs_field_duplicates_with_their_parent_interval(tmp_path: Path) -> None:
    (tmp_path / "assay.csv").write_text(
        "sample_id,hole_id,from_m,to_m,cu_pct,au_ppm,batch_id\n"
        "S1,BH001,0.00,2.00,0.50,0.30,B1\n"
        "S2,BH001,2.00,4.00,0.40,<0.005,B1\n",
        encoding="utf-8",
    )
    (tmp_path / "qc.csv").write_text(
        "sample_id,batch_id,qc_type,crm_id,parent_sample_id,preceding_sample_id,cu_pct,au_ppm\n"
        "Q1,B1,crm,CRM-L,,S1,0.25,0.24\n"
        "Q2,B1,duplicate,,S2,,0.44,0.01\n",
        encoding="utf-8",
    )
    pairs = CsvDuplicateSource(tmp_path).load()
    assert pairs.hole_ids == ("BH001",)
    assert pairs.depth_m.tolist() == [3.0]
    assert pairs.original["cu"].tolist() == [0.40]
    assert pairs.duplicate["cu"].tolist() == [0.44]
    assert np.isnan(pairs.original["au"][0])  # below detection: not a number


def test_search_ellipsoid_follows_the_plunge_of_the_variogram() -> None:
    flat = SearchParams((100.0, 50.0, 10.0), 0.0)
    plunging = SearchParams((100.0, 50.0, 10.0), 0.0, plunge_deg=90.0)
    down = np.array([[0.0, 0.0, -100.0]])  # 100 m straight down
    assert np.linalg.norm(scaled(down, flat)) == pytest.approx(10.0)
    assert np.linalg.norm(scaled(down, plunging)) == pytest.approx(1.0)


def test_search_rule_carries_plunge_and_rotation() -> None:
    model = VariogramModel(
        0.0, (Structure("spherical", 1.0, (200.0, 100.0, 10000.0), (False, False, True)),),
        120.0, plunge_deg=30.0, rotation_deg=10.0,
    )  # fmt: skip
    s = SearchRule(min_radius_m=50.0, max_radius_m=300.0).params(model)
    assert (s.azimuth_deg, s.plunge_deg, s.rotation_deg) == (120.0, 30.0, 10.0)
    assert s.radii == (200.0, 100.0, 300.0)  # a capped zonal range takes the largest radius


def test_max_flow_pit_matches_brute_force_on_small_instances() -> None:
    from itertools import product

    from porphyry_geomodel.domain.pit import is_closed, precedence_arcs
    from porphyry_geomodel.infrastructure.estimation.pit_solver import MaxFlowClosureSolver

    shape, size = (4, 1, 3), (10.0, 10.0, 10.0)
    arcs = precedence_arcs(shape, size, 45.0)
    rng = np.random.default_rng(3)
    for _ in range(5):
        values = rng.normal(-1.0, 3.0, 12)
        pit = MaxFlowClosureSolver().solve(values, arcs)
        assert is_closed(pit, arcs)
        best = max(
            float(values[np.array(sel, dtype=bool)].sum())
            for sel in product((0, 1), repeat=12)
            if is_closed(np.array(sel, dtype=bool), arcs)
        )
        assert float(values[pit].sum()) == pytest.approx(best, abs=1e-6 * np.abs(values).sum())


def test_variogram_table_says_a_borrowed_model_was_accepted_on_the_donor(tmp_path: Path) -> None:
    model = VariogramModel(0.01, (Structure("spherical", 0.1, (50.0, 40.0, 30.0)),), 315.0)
    passed = FitAssessment((0.05,), 1.0, True, True, FitCriteria())
    lags = np.array([10.0, 30.0, 50.0])
    experimental = (
        ExperimentalVariogram("major", lags, np.array([0.3, 0.7, 0.95]), np.full(3, 40)),
    )
    own = FittedVariogram(
        replace(model, domain="OXIDE"), experimental, 300, 0.11, assessment=passed,
        directions=(np.array([1.0, 0.0, 0.0]),), fit_window=(np.ones(3, bool),),
    )  # fmt: skip
    borrowed = FittedVariogram(
        replace(model, domain="SUPERGENE"), (), 80, 0.11, "OXIDE", assessment=passed
    )
    FileVariogramStore(tmp_path).save({("OXIDE", "cu"): own, ("SUPERGENE", "cu"): borrowed})
    with (tmp_path / "variogram_models.csv").open(encoding="utf-8") as fh:
        rows = {r["domain"]: r for r in csv.DictReader(fh)}
    assert rows["OXIDE"]["acceptance"] == "pass"
    # the borrower's own data were never tested against the model: say whose test it passed
    assert rows["SUPERGENE"]["acceptance"] == "pass on OXIDE (borrowed)"


def test_every_exported_variogram_structure_is_ordered_and_finite(tmp_path: Path) -> None:
    # the stock Cu model of the phase-3 run, in its fitting frame (N315, flat): its longest
    # ranges lie on the third axis and its long structure is zonal across the stock
    stock = VariogramModel(
        0.207 * 0.03,
        (
            Structure("spherical", 0.64 * 0.03, (67.0, 25.0, 84.0)),
            Structure("spherical", 0.21 * 0.03, (103.0, 10000.0, 412.0), (False, True, False)),
        ),
        315.0, "cu", "POR_HYP",
    )  # fmt: skip
    passed = FitAssessment((0.05,), 1.0, True, True, FitCriteria())
    fit = FittedVariogram(stock, (), 900, 0.03, assessment=passed)
    FileVariogramStore(tmp_path).save({("POR_HYP", "cu"): fit})
    check_variogram_exports(tmp_path)
    with (tmp_path / "variogram_models.csv").open(encoding="utf-8") as fh:
        rows = list(csv.DictReader(fh))
    first, second = rows
    assert (first["range_major_m"], first["range_semi_major_m"], first["range_minor_m"]) == (
        "84", "67", "25",
    )  # fmt: skip
    assert first["major_trend_plunge"] == "000/90"
    assert first["semi_major_trend_plunge"] == "315/00"
    assert second["range_major_m"] == "10000"
    assert second["zonal_axes"] == "major"
    with (tmp_path / "variogram_export.csv").open(encoding="utf-8") as fh:
        (dm,) = list(csv.DictReader(fh))
    assert (dm["VAXIS1"], dm["VAXIS2"], dm["VAXIS3"]) == ("3", "1", "2")
    assert dm["ST1"] == "1"  # spherical
    # one rotation for the model: Y is the major axis of the dominant (first) structure
    assert (dm["ST1PAR1"], dm["ST1PAR2"], dm["ST1PAR3"]) == ("67", "84", "25")
    assert (dm["ST2PAR1"], dm["ST2PAR2"], dm["ST2PAR3"]) == ("103", "412", "10000")
    text = (tmp_path / "variogram_export.md").read_text(encoding="utf-8")
    assert "docs.dataminesoftware.com" in text
    assert "unverified for leapfrog edge" in text.lower()
    assert "unverified for isatis" in text.lower()


def check_variogram_exports(directory: Path) -> None:
    """Every structure written to the variogram tables is ordered and finite (spec 005 AC94)."""
    with (directory / "variogram_models.csv").open(encoding="utf-8") as fh:
        rows = list(csv.DictReader(fh))
    assert rows
    for r in rows:
        ranges = [float(r[k]) for k in ("range_major_m", "range_semi_major_m", "range_minor_m")]
        assert all(np.isfinite(ranges)), r
        assert ranges[0] >= ranges[1] >= ranges[2] > 0, r
    with (directory / "variogram_export.csv").open(encoding="utf-8") as fh:
        for r in csv.DictReader(fh):
            values = [v for k, v in r.items() if k.startswith("ST") and "PAR" in k and v]
            assert values, r
            assert all(np.isfinite(float(v)) for v in values), r
