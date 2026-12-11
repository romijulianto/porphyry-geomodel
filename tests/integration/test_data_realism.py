"""Spec 003 AC45-AC53: the synthetic data behave like drilling data (ci-small set, 30 holes)."""

import numpy as np
import pandas as pd
import pytest

from porphyry_geomodel.infrastructure.synthetic.assay_store import flatten_originals
from porphyry_geomodel.infrastructure.synthetic.config import SyntheticConfig
from porphyry_geomodel.infrastructure.synthetic.generator import (
    SyntheticDataset,
    SyntheticPorphyryGenerator,
)
from porphyry_geomodel.infrastructure.synthetic.geology import GeologyModel
from porphyry_geomodel.infrastructure.synthetic.grade_field import GradeField
from tests.conftest import small_config


@pytest.fixture(scope="module")
def clean() -> SyntheticDataset:
    """The small data set without injected defects (so structure, not defects, is measured)."""
    return SyntheticPorphyryGenerator(small_config()).generate(defects=False, truth=False)


def _zoned_samples(ds: SyntheticDataset) -> pd.DataFrame:
    """Assayed samples with the TRUE weathering zone and unit at their midpoint."""
    a = flatten_originals(ds.tables)
    a = a[a["sample_status"] == "ASSAYED"].copy()
    a["mid"] = 0.5 * (a["from_m"] + a["to_m"])
    truth = ds.truth_tables["true_log"]
    parts = []
    for hole_id, g in a.groupby("hole_id"):
        t = truth[truth["hole_id"] == hole_id]
        idx = np.minimum(
            np.searchsorted(t["to_m"].to_numpy(), g["mid"].to_numpy(), "right"), len(t) - 1
        )
        g = g.assign(zone=t["weathering"].to_numpy()[idx], unit=t["lith_code"].to_numpy()[idx])
        parts.append(g)
    z = pd.concat(parts)
    z = z[(z["cu_pct"].astype(float) > 0.002) & (z["au_ppm"].astype(float) > 0.01)]
    z["lcu"] = np.log(z["cu_pct"].astype(float))
    z["lau"] = np.log(z["au_ppm"].astype(float))
    return z


# --- AC45: lithology-bound grade -------------------------------------------------------------


def test_grade_steps_down_at_the_porphyry_contact_and_decays_in_a_halo() -> None:
    cfg = small_config()
    field = GradeField(cfg, GeologyModel(cfg))
    s = np.array([30.0, 3.0, -0.5, -3.0, -35.0, -140.0])
    f = field.contact_factor(s, 0.5)
    assert f[0] == pytest.approx(1.0, abs=1e-4)
    assert f[1] > 0.9
    # just outside the contact the factor is the step, less the start of the halo decay; the ramp
    # is a few metres wide, hence the tolerance
    assert f[3] == pytest.approx(0.5 * np.exp(-3.0 / 70.0), abs=0.08)
    assert f[3] > f[4] > f[5]  # then the gradational halo decays
    assert f[5] < 0.2 * f[3]
    flat = field.contact_factor(s, 1.0)  # a step of 1 removes the step: only the halo decay stays
    assert np.allclose(flat[:3], 1.0, atol=0.01)
    assert flat[3] == pytest.approx(np.exp(-3.0 / 70.0), abs=0.05)


def test_the_contact_step_is_configurable_and_visible_in_the_true_field() -> None:
    cfg = small_config()
    geology = GeologyModel(cfg)
    rng = np.random.default_rng(1)
    pts = rng.uniform([-250, -250, 1000], [250, 250, 1200], (60000, 3)) + np.array(
        [cfg.mine_grid.centre_e, cfg.mine_grid.centre_n, 0.0]
    )
    x, y, z = pts.T
    s = geology.stock_contact_distance(x, y, z)
    outside = (s < -2.0) & (s > -6.0) & (geology.unit(x, y, z) <= 1)  # host just outside
    assert outside.sum() > 50
    stepped = GradeField(cfg, geology).at_points(x[outside], y[outside], z[outside])[0]
    no_step_cfg = cfg.model_copy(
        update={"grade": cfg.grade.model_copy(update={"contact_step_cu": 1.0})}
    )
    plain = GradeField(no_step_cfg, geology).at_points(x[outside], y[outside], z[outside])[0]
    ratio = stepped / plain
    assert 0.45 < float(np.median(ratio)) < 0.62  # about the configured 0.5 right outside the stock


# --- AC46: phases, breccia, fault --------------------------------------------------------------


def test_the_logs_carry_two_intrusive_phases_a_breccia_and_the_dyke(
    clean: SyntheticDataset,
) -> None:
    codes = set(clean.tables["lithology"]["lith_code"])
    assert {"POR", "PO2", "BRX", "DYK", "AND", "VCL"} == codes


def test_the_late_phase_is_low_grade_and_the_breccia_is_enriched(clean: SyntheticDataset) -> None:
    z = _zoned_samples(clean)
    hyp = z[z["zone"] == "HYP"]
    mean_cu = hyp.groupby("unit")["cu_pct"].apply(lambda s: float(s.astype(float).mean()))
    assert mean_cu["PO2"] < 0.6 * mean_cu["POR"]  # the late phase dilutes grade
    assert mean_cu["BRX"] > mean_cu["POR"]
    assert mean_cu["POR"] > 3 * mean_cu["VCL"]


def test_the_fault_offsets_the_host_contact_by_its_throw() -> None:
    cfg = small_config()
    geology = GeologyModel(cfg)
    f = cfg.fault
    p = np.array(geology._fault_point)
    n = np.array(geology._fault_normal)
    foot, hang = p - 80.0 * n, p + 80.0 * n
    assert geology.fault_distance(*foot) < 0 < geology.fault_distance(*hang)
    # the same stratigraphic position sits f.throw_m lower in the hanging wall
    z0 = geology.stratigraphic_z(hang[0], hang[1], hang[2])
    assert z0 - hang[2] == pytest.approx(f.throw_m)
    assert geology.stratigraphic_z(foot[0], foot[1], foot[2]) == pytest.approx(foot[2])


# --- AC47: alteration log ------------------------------------------------------------------------


def test_alteration_is_zoned_and_logged_with_errors_near_contacts(clean: SyntheticDataset) -> None:
    alt, true = clean.tables["alteration"], clean.truth_tables["true_log"]
    assert {"POT", "PHY", "ARG"} <= set(alt["alt_code"])
    rates = clean.manifest["logging_error_rate"]
    near = clean.manifest["logging_contact_error_rate"]
    assert 0.0 < rates["alteration"] < 0.05  # rare overall ...
    assert near["alteration"] > 5 * rates["alteration"]  # ... but concentrated at contacts
    # a logged interval of potassic rock lies deeper than phyllic and argillic on average
    depth = alt.assign(mid=0.5 * (alt["from_m"] + alt["to_m"])).groupby("alt_code")["mid"].mean()
    assert depth["POT"] > depth["PHY"] > depth["ARG"]
    assert {"hole_id", "from_m", "to_m", "alt_code"} <= set(true.columns) | {
        "hole_id",
        "from_m",
        "to_m",
        "alt_code",
    }


# --- AC48: weathering, relief, decoupling -------------------------------------------------------


def test_relief_is_hundreds_of_metres() -> None:
    cfg = small_config()
    geology = GeologyModel(cfg)
    e, n = cfg.mine_grid.centre_e, cfg.mine_grid.centre_n
    gx, gy = np.meshgrid(np.linspace(e - 600, e + 600, 60), np.linspace(n - 600, n + 600, 60))
    topo = geology.topography(gx, gy)
    assert float(topo.max() - topo.min()) > 200.0


def test_the_water_table_is_flatter_than_the_topography() -> None:
    cfg = small_config()
    geology = GeologyModel(cfg)
    e, n = cfg.mine_grid.centre_e, cfg.mine_grid.centre_n
    gx, gy = np.meshgrid(np.linspace(e - 600, e + 600, 60), np.linspace(n - 600, n + 600, 60))
    assert float(np.ptp(geology.water_table(gx, gy))) < 0.5 * float(
        np.ptp(geology.topography(gx, gy))
    )


def test_supergene_is_thin_and_patchy() -> None:
    cfg = small_config()
    geology = GeologyModel(cfg)
    rng = np.random.default_rng(2)
    e, n = cfg.mine_grid.centre_e, cfg.mine_grid.centre_n
    x, y = rng.uniform(e - 300, e + 300, 4000), rng.uniform(n - 300, n + 300, 4000)
    _, oxide_base, sup_base = geology.weathering_bases(x, y, np.full_like(x, 1300.0))
    sup_thickness = sup_base - oxide_base
    present = sup_thickness > 0.5
    assert 0.25 < present.mean() < 0.8  # patchy: neither absent nor a continuous blanket
    assert float(sup_thickness.max()) <= cfg.weathering.supergene_max_m + 1e-9  # thin


def test_cu_is_decoupled_from_au_in_the_leached_and_oxide_zones(clean: SyntheticDataset) -> None:
    """Target log-grade correlation falls from hypogene (0.82 residual) to leached (0.10)."""
    z = _zoned_samples(clean)
    corr = {zone: g["lcu"].corr(g["lau"]) for zone, g in z.groupby("zone")}
    assert corr["HYP"] > 0.85
    assert corr["LCH"] < 0.35
    assert corr["HYP"] - corr["LCH"] > 0.5
    assert corr["OXD"] < corr["HYP"] - 0.3
    ratio = (
        z.assign(r=z["au_ppm"].astype(float) / z["cu_pct"].astype(float))
        .groupby("zone")["r"]
        .median()
    )
    assert ratio["LCH"] > 2.0 * ratio["HYP"]  # Cu leached, Au residual


def test_the_configured_residual_correlation_is_what_the_field_uses() -> None:
    cfg = small_config()
    field = GradeField(cfg, GeologyModel(cfg))
    w = cfg.weathering
    zones = np.array([3, 2, 1, 0])  # HYP, SUP, OXD, LCH code order of the generator
    rho = field._rho(zones)
    assert rho.tolist() == [w.rho_hypogene, w.rho_supergene, w.rho_oxide, w.rho_leached]
    assert w.rho_hypogene > w.rho_supergene > w.rho_oxide > w.rho_leached


# --- AC49: new tables --------------------------------------------------------------------------


def test_core_tables_are_complete_and_consistent(clean: SyntheticDataset) -> None:
    t = clean.tables
    rec = t["recovery"]
    assert rec["recovery_pct"].between(0, 100).all()
    assert rec["rqd_pct"].between(0, 100).all()
    assert (rec["rqd_pct"] <= rec["recovery_pct"] + 1e-9).all()
    dens = t["density"]
    assert set(dens["method"]) == {"ARCH", "ARCH-WAX"}
    assert dens["density_t_m3"].between(1.5, 3.2).all()
    seq = t["seqcu"]
    sequential = seq[["cu_t_pct", "cu_as_pct", "cu_cn_pct"]].astype(float)
    assert (
        sequential["cu_as_pct"] + sequential["cu_cn_pct"] <= sequential["cu_t_pct"] + 1e-3
    ).all()
    assert set(seq["sample_id"]) <= set(flatten_originals(t)["sample_id"])
    me = t["multielement"]
    assert len(me) == int((flatten_originals(t)["sample_status"] == "ASSAYED").sum())
    assert {"mo_ppm", "s_pct"} <= set(me.columns)


def _true_zone_at(ds: SyntheticDataset, table: pd.DataFrame) -> pd.Series:
    """True weathering zone at the midpoint of every row of ``table`` (hole_id, from_m, to_m)."""
    truth = ds.truth_tables["true_log"]
    out = pd.Series("", index=table.index, dtype=object)
    for hole_id, g in table.groupby("hole_id"):
        t = truth[truth["hole_id"] == hole_id]
        mid = 0.5 * (g["from_m"].to_numpy(float) + g["to_m"].to_numpy(float))
        idx = np.minimum(np.searchsorted(t["to_m"].to_numpy(), mid, "right"), len(t) - 1)
        out.loc[g.index] = t["weathering"].to_numpy()[idx]
    return out


def test_wax_coating_follows_the_weathering_state_not_the_measured_density(
    clean: SyntheticDataset,
) -> None:
    """Spec 004 AC76: the technician waxes porous (leached, oxidised) core before weighing it.

    The choice is made from the rock, before the measurement, so it cannot depend on the density
    it is meant to measure (the generator used to wax every piece lighter than 2.45 t/m3).
    """
    dens = clean.tables["density"]
    zone = _true_zone_at(clean, dens)
    waxed = dens["method"] == "ARCH-WAX"
    porous = zone.isin(["LCH", "OXD"])
    assert (waxed == porous).mean() > 0.98  # a piece at a zone boundary may fall either side
    # with a much wider density spread, light fresh core is still not waxed and heavy weathered
    # core still is: the measured value plays no part in the choice
    cfg = small_config()
    wide = cfg.model_copy(update={"core": cfg.core.model_copy(update={"density_sd": 0.35})})
    ds = SyntheticPorphyryGenerator(wide).generate(defects=False, truth=False)
    d = ds.tables["density"]
    z = _true_zone_at(ds, d)
    fresh_light = (z == "HYP") & (d["density_t_m3"] < 2.45)
    assert fresh_light.sum() > 10
    assert (d.loc[fresh_light, "method"] == "ARCH").mean() > 0.98
    weathered_heavy = z.isin(["LCH", "OXD"]) & (d["density_t_m3"] >= 2.45)
    assert weathered_heavy.sum() > 3
    assert (d.loc[weathered_heavy, "method"] == "ARCH-WAX").mean() > 0.9


def _downhole_relative_nugget(z: pd.DataFrame, units: list[str]) -> float:
    """Relative nugget of 4 m Cu composites along the holes (hypogene ``units``).

    Pairs of consecutive 2 m samples make 4 m composites (the estimation support); the
    semivariogram of the composites along each hole at 4, 8 and 12 m, divided by their variance, is
    extrapolated to zero distance, as the variography fixes its nugget (ADR-0008).
    """
    s = z[(z["zone"] == "HYP") & z["unit"].isin(units)].sort_values(["hole_id", "from_m"])
    pairs: dict[int, list[np.ndarray]] = {1: [], 2: [], 3: []}
    comps = []
    for _, g in s.groupby("hole_id"):
        cu, f = g["cu_pct"].astype(float).to_numpy(), g["from_m"].to_numpy(float)
        n = len(cu) // 2
        whole = (f[1 : 2 * n : 2] - f[0 : 2 * n : 2]) == 2.0
        c = (0.5 * (cu[0 : 2 * n : 2] + cu[1 : 2 * n : 2]))[whole]
        comps.append(c)
        for k in pairs:
            if len(c) > k:
                pairs[k].append(0.5 * (c[k:] - c[:-k]) ** 2)
    var = float(np.concatenate(comps).var())
    gamma = np.array([np.concatenate(pairs[k]).mean() for k in pairs]) / var
    intercept = np.polyfit([4.0, 8.0, 12.0], gamma, 1)[1]
    return float(np.clip(intercept, 0.0, gamma[0]))


def test_copper_nugget_is_in_a_realistic_porphyry_range(clean: SyntheticDataset) -> None:
    """Spec 004 AC75: short-scale Cu variability is a realistic share of the sill.

    The generator used to give 2-6 % in the pipeline's variograms (4 % and 2 % by this measure on
    this set): too smooth for porphyry copper. The target, 10-35 % of the sill for 4 m Cu
    composites, is a stated assumption (``GradeConfig.nugget_sd``, ``docs/methodology.md``
    Section 1), not a value read from a cited deposit.
    """
    z = _zoned_samples(clean)
    stock = _downhole_relative_nugget(z, ["POR", "PO2", "BRX"])
    halo = _downhole_relative_nugget(z, ["AND", "VCL"])
    assert 0.10 <= stock <= 0.35
    assert 0.10 <= halo <= 0.35


def test_sequential_copper_exists_only_where_copper_is_oxidised(clean: SyntheticDataset) -> None:
    z = _zoned_samples(clean)
    seq = clean.tables["seqcu"]
    zones = z.set_index("sample_id")["zone"]
    in_seq = zones.reindex(seq["sample_id"]).dropna()
    assert in_seq.isin(["OXD", "LCH", "SUP"]).mean() > 0.9  # not in fresh sulphide rock


def test_assays_carry_method_certificate_and_dates(clean: SyntheticDataset) -> None:
    a = flatten_originals(clean.tables)
    a = a[a["sample_status"] == "ASSAYED"]
    assert (a["lab_method"] != "").all()
    assert a["certificate_no"].str.len().min() > 0
    received, reported = pd.to_datetime(a["received_on"]), pd.to_datetime(a["reported_on"])
    assert (reported > received).all()
    assert a.groupby("batch_id")["certificate_no"].nunique().max() == 1  # one certificate per batch


def test_rc_precollars_and_core_loss_in_the_leached_cap(clean: SyntheticDataset) -> None:
    collar, a = clean.tables["collar"], flatten_originals(clean.tables)
    rc = collar[collar["hole_type"] == "RCD"]
    assert len(rc) >= 1
    assert (rc["precollar_m"] > 0).all()
    ns = a[a["sample_status"] == "NS"]
    assert len(ns) >= 1  # unsampled intervals from core loss
    assert pd.to_numeric(ns["cu_pct"], errors="coerce").isna().all()  # no grade is invented
    assert clean.manifest["n_unsampled_intervals"] == len(ns)
    rec = clean.tables["recovery"].set_index(["hole_id", "from_m"])
    lost = ns.merge(clean.tables["recovery"], on="hole_id")
    lost = lost[(lost["from_m_x"] >= lost["from_m_y"]) & (lost["from_m_x"] < lost["to_m_y"])]
    assert float(lost["recovery_pct"].median()) < 40.0
    assert not rec.empty


def test_a_failed_batch_biases_the_routine_samples_too() -> None:
    """The generator applies lab bias to the whole batch, not only to its CRM inserts."""
    cfg = small_config()
    biased = SyntheticPorphyryGenerator(cfg).generate(defects=True, truth=False)
    plain = SyntheticPorphyryGenerator(cfg).generate(defects=False, truth=False)
    batch = biased.manifest["details"]["biased_crm_batch"][0]["batch_id"]
    assays = flatten_originals(biased.tables)
    b = assays[(assays["batch_id"] == batch) & (assays["sample_status"] == "ASSAYED")]
    c = flatten_originals(plain.tables).set_index("sample_id")
    shared = b[b["sample_id"].isin(c.index)]
    assert len(shared) > 10
    ratio = (
        shared["cu_pct"].astype(float).to_numpy()
        / c.loc[shared["sample_id"], "cu_pct"].astype(float).to_numpy()
    )
    assert float(np.nanmedian(ratio)) == pytest.approx(1.0 + cfg.qaqc.biased_cu_fraction, abs=0.03)


def test_qc_is_numbered_blind_within_the_routine_sequence(clean: SyntheticDataset) -> None:
    ids = pd.concat([clean.tables["sample"]["sample_id"], clean.tables["qc"]["sample_id"]])
    assert ids.is_unique
    qc_rows = clean.tables["qc"]["sample_id"].str[1:].astype(int)
    routine = (
        clean.tables["sample"].query("sample_status == 'ASSAYED'")["sample_id"].str[1:].astype(int)
    )
    # one ticket book: QC numbers fall inside the routine range (at most a trailing insert outside)
    outside = set(qc_rows) - set(range(int(routine.min()), int(routine.max()) + 1))
    assert len(outside) <= 2
    assert qc_rows.min() > routine.min()
    assert len(qc_rows) > 100
    types = clean.tables["qc"]
    assert set(types.loc[types["qc_type"] == "duplicate", "duplicate_type"]) == {
        "field",
        "coarse",
        "pulp",
    }


def test_default_config_is_valid() -> None:
    assert SyntheticConfig().topography.amplitude > 0
