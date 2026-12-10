"""Use case: overlap of the permit with synthetic constraint layers, in hectares per category.

The overlays are SYNTHETIC and fictional: forest-area status (including a forest-area use
approval case in the style of a PPKH), a spatial-plan (RTRW-style) zoning, a neighbouring permit
and land parcels quoted on the TM-3 grid. Nothing here is a statement about a real area.

The protection-forest note follows UU 41/1999 Pasal 38(4), unchanged in substance by UU 6/2023:
open-pit mining is prohibited in Hutan Lindung. PP 23/2021 Pasal 92(1)(b) allows only underground
mining there, and Pasal 94(1) requires a Persetujuan Penggunaan Kawasan Hutan (PPKH). Sources
and access dates: docs/indonesian-data-sources.md.
"""

from collections.abc import Sequence
from dataclasses import dataclass, field
from enum import StrEnum

from porphyry_geomodel.application.gis_model import LayerData, wkt_polygon
from porphyry_geomodel.application.overlay_ports import OverlapMeasure, Ring


class OverlayKind(StrEnum):
    """The four kinds of constraint layer."""

    FOREST = "forest_area"
    SPATIAL_PLAN = "spatial_plan"
    NEIGHBOUR = "neighbour_permit"
    PARCEL = "land_parcel"


NOTES = {
    ("forest_area", "HPT", "REQUIRED_NOT_HELD"): (
        "forest-area use approval (PPKH) needed before any ground disturbance; not held"
    ),
    ("forest_area", "HP", "APPROVED_SYNTHETIC"): "forest-area use approval held (synthetic case)",
    ("forest_area", "HL", "OPEN_PIT_PROHIBITED"): (
        "protection forest: open-pit mining prohibited (UU 41/1999 Pasal 38(4)); underground "
        "mining only, under a PPKH (PP 23/2021 Pasal 92 and 94)"
    ),
    ("forest_area", "APL", ""): "outside the forest area (remainder of the permit)",
    ("spatial_plan", "NONE", ""): "no zone assigned in the synthetic plan",
}


@dataclass(frozen=True)
class OverlayZone:
    """One synthetic polygon: its kind, code, label and attributes; ring in project UTM metres."""

    kind: OverlayKind
    zone_id: str
    code: str
    name: str
    ring: tuple[tuple[float, float], ...]
    attributes: dict[str, str] = field(default_factory=dict)


@dataclass(frozen=True)
class OverlapRow:
    """One line of the overlap table."""

    category: str
    code: str
    name: str
    status: str
    overlap_ha: float
    pct_of_permit: float
    note: str


@dataclass(frozen=True)
class OverlapReport:
    """Overlap of the permit with every overlay, per category, plus per-zone overlaps."""

    permit_ha: float
    rows: tuple[OverlapRow, ...]
    zone_overlap_ha: dict[str, float]  # by zone_id

    def to_markdown(self) -> str:
        """The overlap table (hectares), ready for the permit sheet and the docs."""
        lines = [
            "| Category | Class | Status | Overlap (ha) | % of permit | Note |",
            "|---|---|---|---|---|---|",
        ]
        lines += [
            f"| {r.category} | {r.code} | {r.status or '-'} | {r.overlap_ha:,.2f} | "
            f"{r.pct_of_permit:.1f} | {r.note} |"
            for r in self.rows
        ]
        lines += [
            "",
            f"Permit area (geodesic): {self.permit_ha:,.2f} ha. "
            "All overlays are SYNTHETIC; nothing here describes a real area.",
        ]
        return "\n".join(lines) + "\n"

    def to_text(self) -> str:
        """The same table as fixed-width text (at most 84 characters wide) for a map sheet."""
        lines = [
            "Overlap with SYNTHETIC overlays (ha, % of permit)",
            f"{'category':<16} {'class':<16} {'status':<18} {'ha':>8} {'%':>5}",
        ]
        lines += [
            f"{r.category:<16} {r.code:<16} {r.status or '-':<18} "
            f"{r.overlap_ha:>8.2f} {r.pct_of_permit:>5.1f}"
            for r in self.rows
        ]
        lines.append(f"permit area (geodesic): {self.permit_ha:,.2f} ha")
        return "\n".join(lines)

    def total(self, category: str) -> float:
        """Sum of the overlaps of one category (zones of one category do not overlap each other)."""
        return sum(r.overlap_ha for r in self.rows if r.category == category)


class AnalyseOverlaps:
    """Intersect the permit with each overlay and tabulate hectares per category and class."""

    def __init__(self, measure: OverlapMeasure) -> None:
        """Wire the geometry adapter."""
        self._measure = measure

    def execute(self, permit: Ring, zones: Sequence[OverlayZone]) -> OverlapReport:
        """Overlap table and per-zone overlaps."""
        m = self._measure
        permit_ha = m.area_ha(permit)
        per_zone = {z.zone_id: m.overlap_ha(permit, z.ring) for z in zones}
        rows: list[OverlapRow] = []

        def pct(ha: float) -> float:
            return 100.0 * ha / permit_ha

        for kind in OverlayKind:
            members = [z for z in zones if z.kind is kind]
            if not members:
                continue
            groups: dict[tuple[str, str], list[OverlayZone]] = {}
            for z in members:
                status = z.attributes.get("ppkh_status", "")
                groups.setdefault((z.code, status), []).append(z)
            for (code, status), zs in groups.items():
                ha = sum(per_zone[z.zone_id] for z in zs)
                name = "; ".join(dict.fromkeys(z.name for z in zs))
                note = NOTES.get((kind.value, code, status), "")
                rows.append(OverlapRow(kind.value, code, name, status, ha, pct(ha), note))
            if kind in (OverlayKind.FOREST, OverlayKind.SPATIAL_PLAN):
                rest = m.outside_ha(permit, [z.ring for z in members])
                code = "APL" if kind is OverlayKind.FOREST else "NONE"
                label = (
                    "Other use area, outside the forest area (synthetic)"
                    if kind is OverlayKind.FOREST
                    else "Not zoned in the synthetic plan"
                )
                rows.append(
                    OverlapRow(
                        kind.value,
                        code,
                        label,
                        "",
                        rest,
                        pct(rest),
                        NOTES.get((kind.value, code, ""), ""),
                    )
                )
        return OverlapReport(permit_ha, tuple(rows), per_zone)


_LAYER_NAMES = {
    OverlayKind.FOREST: ("land_forest_pl", "Synthetic forest-area status (kawasan hutan style)"),
    OverlayKind.SPATIAL_PLAN: ("land_spatialplan_pl", "Synthetic spatial-plan (RTRW-style) zoning"),
    OverlayKind.NEIGHBOUR: ("land_neighbourpermit_pl", "Synthetic neighbouring exploration permit"),
    OverlayKind.PARCEL: ("land_parcel_pl", "Synthetic land parcels (TM-3 quoted)"),
}


def overlay_layers(
    zones: Sequence[OverlayZone], report: OverlapReport, measure: OverlapMeasure, utm_epsg: int
) -> list[LayerData]:
    """One polygon layer per overlay kind and the ``permit_overlap_tbl`` table."""
    layers: list[LayerData] = []
    for kind, (name, title) in _LAYER_NAMES.items():
        members = [z for z in zones if z.kind is kind]
        if not members:
            continue
        columns: dict[str, list[object]] = {
            "zone_id": [z.zone_id for z in members],
            "code": [z.code for z in members],
            "name": [z.name for z in members],
            "area_ha": [round(measure.area_ha(z.ring), 3) for z in members],
            "overlap_ha_permit": [round(report.zone_overlap_ha[z.zone_id], 3) for z in members],
        }
        if kind is OverlayKind.FOREST:
            columns["ppkh_status"] = [z.attributes.get("ppkh_status", "") for z in members]
        if kind is OverlayKind.PARCEL:
            columns["holder_type"] = [z.attributes.get("holder_type", "") for z in members]
            columns["source_epsg"] = [int(z.attributes.get("source_epsg", "0")) for z in members]
        layers.append(
            LayerData(
                name=name,
                geometry_type="Polygon",
                epsg=utm_epsg,
                title=f"{title}: SYNTHETIC, fictional",
                columns=columns,
                geometries=[wkt_polygon(list(z.ring)) for z in members],
            )
        )
    rows = report.rows
    layers.append(
        LayerData(
            name="permit_overlap_tbl",
            geometry_type="",
            epsg=None,
            title="Overlap of the permit with the synthetic overlays, hectares per class",
            columns={
                "category": [r.category for r in rows],
                "class_code": [r.code for r in rows],
                "class_name": [r.name for r in rows],
                "status": [r.status for r in rows],
                "overlap_ha": [round(r.overlap_ha, 3) for r in rows],
                "pct_of_permit": [round(r.pct_of_permit, 2) for r in rows],
                "note": [r.note for r in rows],
            },
        )
    )
    return layers
