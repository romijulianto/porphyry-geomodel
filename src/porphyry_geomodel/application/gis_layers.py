"""Builds the project layers (naming standard ``<theme>_<subject>_<geom>``) from domain objects."""

from collections.abc import Collection, Sequence

import numpy as np

from porphyry_geomodel.application.crs_report import CrsReport
from porphyry_geomodel.application.gis_model import (
    ELEVATION_DATUM,
    LayerData,
    wkt_linestring_z,
    wkt_point,
)
from porphyry_geomodel.application.gis_ports import GeochemSample, MagReading
from porphyry_geomodel.domain.composite import Composite
from porphyry_geomodel.domain.crs import MineGridTransform
from porphyry_geomodel.domain.database import DrillholeDatabase
from porphyry_geomodel.domain.desurvey import DesurveyedTrace
from porphyry_geomodel.domain.drillhole import Drillhole, ValueFlag

ELEMENTS = ("cu_ppm", "au_ppb", "mo_ppm", "as_ppm", "pb_ppm", "zn_ppm")


def _iso(value: object) -> str | None:
    return None if value is None else str(value)


def drillhole_layers(
    holes: Sequence[Drillhole],
    traces: dict[str, DesurveyedTrace],
    composites: Sequence[Composite],
    transform: MineGridTransform,
    utm_epsg: int,
    trace_step_m: float = 10.0,
) -> list[LayerData]:
    """Collars, 3D traces, composites and the downhole tables of the curated holes."""
    holes = sorted(holes, key=lambda h: h.collar.hole_id)
    cx = np.array([h.collar.x for h in holes])
    cy = np.array([h.collar.y for h in holes])
    ce, cn = transform.to_utm(cx, cy)
    # The surveyed SRGI2013 / UTM 50S fix is the primary position; the mine grid is derived from
    # it. A collar without a delivered fix (an export already in the mine grid) is projected.
    ce = np.array(
        [
            h.collar.easting if h.collar.easting is not None else e
            for h, e in zip(holes, ce, strict=True)
        ]
    )
    cn = np.array(
        [
            h.collar.northing if h.collar.northing is not None else n
            for h, n in zip(holes, cn, strict=True)
        ]
    )
    collar = LayerData(
        name="dh_collar_pt",
        geometry_type="Point",
        epsg=utm_epsg,
        title="Drillhole collars",
        columns={
            "hole_id": [h.collar.hole_id for h in holes],
            "hole_type": [h.collar.hole_type for h in holes],
            "x_mine": [round(h.collar.x, 2) for h in holes],
            "y_mine": [round(h.collar.y, 2) for h in holes],
            "rl_m": [round(h.collar.z, 2) for h in holes],
            "elevation_m": [round(float(transform.rl_to_elevation(h.collar.z)), 2) for h in holes],
            "max_depth_m": [h.collar.max_depth for h in holes],
            "drilled_on": [_iso(h.collar.drilled_on) for h in holes],
            "precollar_m": [h.collar.precollar_m for h in holes],
            "plan_azimuth_deg": [h.collar.plan_azimuth for h in holes],
            "plan_dip_deg": [h.collar.plan_dip for h in holes],
            "survey_confidence": [h.collar.survey_confidence for h in holes],
            "survey_method": [h.collar.survey_method or None for h in holes],
            "easting": [h.collar.easting for h in holes],
            "northing": [h.collar.northing for h in holes],
            "ellipsoidal_height_m": [h.collar.ellipsoidal_height_m for h in holes],
            "geoid_n_m": [h.collar.geoid_undulation_m for h in holes],
            "epoch": [h.collar.survey_epoch for h in holes],
            "accuracy_m": [h.collar.accuracy_m for h in holes],
            "accuracy_v_m": [h.collar.accuracy_v_m for h in holes],
        },
        geometries=[wkt_point(float(e), float(n)) for e, n in zip(ce, cn, strict=True)],
    )
    lines: list[str] = []
    for h in holes:
        trace = traces[h.collar.hole_id]
        depths = np.unique(
            np.r_[np.arange(0.0, h.collar.max_depth, trace_step_m), h.collar.max_depth]
        )
        pos = trace.positions_at(depths)
        e, n = transform.to_utm(pos[:, 0], pos[:, 1])
        elev = transform.rl_to_elevation(pos[:, 2])
        lines.append(
            wkt_linestring_z(list(zip(e.tolist(), n.tolist(), elev.tolist(), strict=True)))
        )
    trace_layer = LayerData(
        name="dh_trace_ln3d",
        geometry_type="LineString Z",
        epsg=utm_epsg,
        title="Desurveyed drillhole traces (minimum curvature, Z = elevation)",
        vertical_datum=ELEVATION_DATUM,
        columns={
            "hole_id": [h.collar.hole_id for h in holes],
            "max_depth_m": [h.collar.max_depth for h in holes],
            "n_assays": [len(h.assays) for h in holes],
        },
        geometries=lines,
    )
    located = [c for c in composites if np.isfinite(c.x) and np.isfinite(c.y) and np.isfinite(c.z)]
    pe, pn = transform.to_utm(np.array([c.x for c in located]), np.array([c.y for c in located]))
    pz = transform.rl_to_elevation(np.array([c.z for c in located]))
    composite_layer = LayerData(
        name="dh_composite_pt3d",
        geometry_type="Point Z",
        epsg=utm_epsg,
        title="Composites at interval midpoints (Z = elevation)",
        vertical_datum=ELEVATION_DATUM,
        columns={
            "hole_id": [c.hole_id for c in located],
            "from_m": [c.from_m for c in located],
            "to_m": [c.to_m for c in located],
            "domain": [c.domain for c in located],
            "cu_pct": [c.cu_pct for c in located],
            "au_ppm": [c.au_ppm for c in located],
            "cu_capped_pct": [c.cu_capped_pct for c in located],
            "au_capped_ppm": [c.au_capped_ppm for c in located],
        },
        geometries=[
            wkt_point(float(a), float(b), float(c)) for a, b, c in zip(pe, pn, pz, strict=True)
        ],
    )
    assays = [a for h in holes for a in h.assays]
    liths = [x for h in holes for x in h.lithologies]
    surveys = [s for h in holes for s in h.surveys]

    def value(v: float | None, flag: ValueFlag) -> float | None:
        return v if flag in (ValueFlag.OK, ValueFlag.BELOW_DETECTION) else None

    assay_table = LayerData(
        name="dh_assay_tbl",
        geometry_type="",
        epsg=None,
        title="Assay intervals (curated holes; below-detection values keep the DL)",
        columns={
            "sample_id": [a.sample_id for a in assays],
            "hole_id": [a.hole_id for a in assays],
            "from_m": [a.from_m for a in assays],
            "to_m": [a.to_m for a in assays],
            "cu_pct": [value(a.cu_pct, a.cu_flag) for a in assays],
            "au_ppm": [value(a.au_ppm, a.au_flag) for a in assays],
            "cu_flag": [a.cu_flag.value for a in assays],
            "au_flag": [a.au_flag.value for a in assays],
            "batch_id": [a.batch_id for a in assays],
            "lab_method": [a.lab_method for a in assays],
            "certificate_no": [a.certificate_no for a in assays],
            "received_on": [_iso(a.received_on) for a in assays],
            "reported_on": [_iso(a.reported_on) for a in assays],
            "sample_status": [a.sample_status for a in assays],
            "qc_status": [a.qc_status for a in assays],
        },
    )
    lith_table = LayerData(
        name="dh_lithology_tbl",
        geometry_type="",
        epsg=None,
        title="Lithology and weathering log",
        columns={
            "hole_id": [x.hole_id for x in liths],
            "from_m": [x.from_m for x in liths],
            "to_m": [x.to_m for x in liths],
            "lith_code": [x.lith_code for x in liths],
            "weathering": [x.weathering for x in liths],
        },
    )
    survey_table = LayerData(
        name="dh_survey_tbl",
        geometry_type="",
        epsg=None,
        title="Downhole survey stations",
        columns={
            "hole_id": [s.hole_id for s in surveys],
            "depth_m": [s.depth for s in surveys],
            "azimuth_deg": [s.azimuth for s in surveys],
            "dip_deg": [s.dip for s in surveys],
            "source": [s.source for s in surveys],
            "instrument": [s.instrument or None for s in surveys],
            "north_ref": [s.north_ref_raw for s in surveys],
            "azimuth_raw_deg": [s.azimuth_raw for s in surveys],
            "survey_date": [_iso(s.survey_date) for s in surveys],
            "declination_deg": [s.declination_applied for s in surveys],
            "mag_field_nt": [s.mag_field_nt for s in surveys],
            "mag_dip_deg": [s.mag_dip_deg for s in surveys],
        },
    )
    return [collar, trace_layer, composite_layer, assay_table, lith_table, survey_table]


def core_table_layers(database: DrillholeDatabase, hole_ids: Collection[str]) -> list[LayerData]:
    """Alteration log, core recovery/RQD, density, sequential Cu and Mo/S of the given holes."""
    keep = set(hole_ids)
    alt = [a for a in database.alterations if a.hole_id in keep]
    runs = [r for r in database.core_runs if r.hole_id in keep]
    dens = [d for d in database.densities if d.hole_id in keep]
    sample_ids = {a.sample_id for a in database.assays if a.hole_id in keep}
    seq = [q for q in database.sequential_cu if q.sample_id in sample_ids]
    mes = [m for m in database.multi_element if m.sample_id in sample_ids]

    def table(name: str, title: str, columns: dict[str, list[object]]) -> LayerData:
        return LayerData(name=name, geometry_type="", epsg=None, title=title, columns=columns)

    return [
        table(
            "dh_alteration_tbl",
            "Alteration log (potassic, phyllic, argillic, propylitic zoning)",
            {
                "hole_id": [x.hole_id for x in alt],
                "from_m": [x.from_m for x in alt],
                "to_m": [x.to_m for x in alt],
                "alt_code": [x.alt_code for x in alt],
            },
        ),
        table(
            "dh_recovery_tbl",
            "Core recovery and RQD per run (percent of the run length)",
            {
                "hole_id": [x.hole_id for x in runs],
                "from_m": [x.from_m for x in runs],
                "to_m": [x.to_m for x in runs],
                "recovery_pct": [x.recovery_pct for x in runs],
                "rqd_pct": [x.rqd_pct for x in runs],
            },
        ),
        table(
            "dh_density_tbl",
            "Measured bulk density (Archimedes; wax-coated where porous)",
            {
                "hole_id": [x.hole_id for x in dens],
                "from_m": [x.from_m for x in dens],
                "to_m": [x.to_m for x in dens],
                "density_t_m3": [x.density_t_m3 for x in dens],
                "method": [x.method for x in dens],
            },
        ),
        table(
            "dh_seqcu_tbl",
            "Sequential copper (total, acid-soluble, cyanide-soluble; percent)",
            {
                "sample_id": [x.sample_id for x in seq],
                "cu_t_pct": [x.cu_t_pct for x in seq],
                "cu_as_pct": [x.cu_as_pct for x in seq],
                "cu_cn_pct": [x.cu_cn_pct for x in seq],
            },
        ),
        table(
            "dh_multielement_tbl",
            "Molybdenum (ppm) and sulphur (percent) of the assay samples",
            {
                "sample_id": [x.sample_id for x in mes],
                "mo_ppm": [x.mo_ppm for x in mes],
                "s_pct": [x.s_pct for x in mes],
            },
        ),
    ]


def surface_layers(
    soil: Sequence[GeochemSample],
    rock: Sequence[GeochemSample],
    mag: Sequence[MagReading],
    transform: MineGridTransform,
    utm_epsg: int,
) -> list[LayerData]:
    """Soil, rock-chip and ground magnetic point layers."""

    def geochem(
        name: str, title: str, items: Sequence[GeochemSample], *, rock_fields: bool
    ) -> LayerData:
        e, n = transform.to_utm(np.array([s.x for s in items]), np.array([s.y for s in items]))
        columns: dict[str, list[object]] = {
            "sample_id": [s.sample_id for s in items],
            "sample_type": [s.sample_type for s in items],
            "collected_on": [s.collected_on for s in items],
            "x_mine": [round(s.x, 2) for s in items],
            "y_mine": [round(s.y, 2) for s in items],
            "elevation_m": [round(float(transform.rl_to_elevation(s.z_rl)), 2) for s in items],
        }
        if rock_fields:
            columns["lith_code"] = [s.lith_code for s in items]
            columns["alteration"] = [s.alteration for s in items]
            columns["weathering"] = [s.weathering for s in items]
        for element in ELEMENTS:
            columns[element] = [round(s.values[element], 3) for s in items]
        return LayerData(
            name=name,
            geometry_type="Point",
            epsg=utm_epsg,
            title=title,
            columns=columns,
            geometries=[wkt_point(float(a), float(b)) for a, b in zip(e, n, strict=True)],
        )

    me, mn = transform.to_utm(np.array([m.x for m in mag]), np.array([m.y for m in mag]))
    mag_layer = LayerData(
        name="geophys_mag_pt",
        geometry_type="Point",
        epsg=utm_epsg,
        title="Ground magnetic survey readings (synthetic residual TMI, induced dipole at low "
        "magnetic latitude, not reduced to the pole)",
        columns={
            "line_id": [m.line_id for m in mag],
            "station_id": [m.station_id for m in mag],
            "x_mine": [round(m.x, 2) for m in mag],
            "y_mine": [round(m.y, 2) for m in mag],
            "tmi_nt": [round(m.tmi_nt, 2) for m in mag],
        },
        geometries=[wkt_point(float(a), float(b)) for a, b in zip(me, mn, strict=True)],
    )
    return [
        geochem("geochem_soil_pt", "Soil geochemistry (ppm; Au in ppb)", soil, rock_fields=False),
        geochem(
            "geochem_rockchip_pt", "Rock-chip geochemistry (ppm; Au in ppb)", rock, rock_fields=True
        ),
        mag_layer,
    ]


def legacy_collar_layer(report: CrsReport, utm_epsg: int) -> LayerData:
    """Legacy-datum collars transformed to UTM with the named operation (for the audit trail)."""
    cs = report.legacy_collars
    op = report.operation
    return LayerData(
        name="dh_legacycollar_pt",
        geometry_type="Point",
        epsg=utm_epsg,
        title=f"Legacy collars transformed with {op.name} ({op.authority_code})",
        columns={
            "hole_id": [c.hole_id for c in cs],
            "easting_legacy": [round(c.legacy_easting, 2) for c in cs],
            "northing_legacy": [round(c.legacy_northing, 2) for c in cs],
            "datum_shift_m": [round(c.datum_shift_m, 2) for c in cs],
            "operation": [op.name for _ in cs],
            "operation_accuracy_m": [op.accuracy_m for _ in cs],
        },
        geometries=[wkt_point(c.utm_easting, c.utm_northing) for c in cs],
    )
