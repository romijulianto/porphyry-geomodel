"""Composition of the constrained pit shell (spec 005 AC85-AC86, ADR-0027).

The constraints are the layers the project already models (``gis.permit``, ``gis.overlays``):

- ``permit``: the shell stays inside the permit boundary;
- ``protection_forest``: forest zones with the status ``OPEN_PIT_PROHIBITED`` (Hutan Lindung,
  UU 41/1999 Pasal 38(4); ADR-0020);
- ``river_buffer``: spatial-plan zones with a code of ``gis.mine_grid.river_buffer_codes`` (default
  ``PROT``), the river margin (sempadan sungai style), the same zones the mine-grid export writes;
  its width in the configuration is illustrative, not taken from a regulation;
- ``neighbour_permit``: every neighbouring permit.

Every layer is synthetic and fictional, and so is every constraint drawn from it.
"""

from collections.abc import Callable, Sequence
from pathlib import Path

from porphyry_geomodel.application.analyse_overlaps import OverlayZone
from porphyry_geomodel.application.pit_constraints import ConstraintZone
from porphyry_geomodel.application.pit_layers import BuildPitShellLayers, PitShellSource
from porphyry_geomodel.infrastructure.estimation.pit_shell_writer import SHELLS_NPZ
from porphyry_geomodel.infrastructure.geodesic import PyprojGeodesicArea
from porphyry_geomodel.infrastructure.overlay_measure import ShapelyOverlayMeasure
from porphyry_geomodel.infrastructure.pit_shells import (
    NpzPitShellSource,
    ShapelyFootprintGeometry,
    ShapelyPitConstraints,
)
from porphyry_geomodel.interfaces import gis_container as gc
from porphyry_geomodel.interfaces.georeference import build_transform
from porphyry_geomodel.interfaces.settings import Settings

#: every constraint key, in the default order of application
ALL_CONSTRAINTS = ("permit", "protection_forest", "river_buffer", "neighbour_permit")


def _picked(
    zones: Sequence[OverlayZone], category: str, select: Sequence[str] | None = None
) -> list[OverlayZone]:
    """Zones of one overlay category; with ``select``, only those with one of its codes or PPKH
    statuses (an empty ``select`` picks none)."""
    return [
        z
        for z in zones
        if z.kind.value == category
        and (select is None or z.code in select or z.attributes.get("ppkh_status") in select)
    ]


def _zone(key: str, label: str, basis: str, picked: list[OverlayZone]) -> ConstraintZone:
    ids = ", ".join(z.zone_id for z in picked) or "none"
    return ConstraintZone(key, label, f"{basis} (synthetic zone {ids})", "inside",
                          tuple(z.ring for z in picked))  # fmt: skip


def constraint_zones(settings: Settings, keys: Sequence[str] | None = None) -> list[ConstraintZone]:
    """Constraints as polygons on the project UTM grid: the configured ones, in their stated
    order, or ``keys``."""
    keys = settings.estimation.resource.pit.constraints if keys is None else keys
    if not keys:
        return []
    zones = gc.build_overlay_zones(settings)
    permit_id = settings.gis.permit.permit_id
    built: dict[str, Callable[[], ConstraintZone]] = {
        "permit": lambda: ConstraintZone(
            "permit",
            "Outside the permit",
            f"{permit_id} (fictional): the shell stays inside the permit boundary",
            "outside",
            (gc.build_permit(settings).execute().outline_utm,),
        ),
        "protection_forest": lambda: _zone(
            "protection_forest",
            "Protection forest",
            "Hutan Lindung: open-pit mining prohibited, UU 41/1999 Pasal 38(4)",
            _picked(zones, "forest_area", ["OPEN_PIT_PROHIBITED"]),
        ),
        "river_buffer": lambda: _zone(
            "river_buffer",
            "River buffer",
            "river margin (sempadan sungai style) of the spatial plan; its width is "
            "illustrative, not taken from a regulation",
            # the same codes as the mine-grid export of the river buffer (ADR-0029)
            _picked(zones, "spatial_plan", settings.gis.mine_grid.river_buffer_codes),
        ),
        "neighbour_permit": lambda: _zone(
            "neighbour_permit",
            "Neighbouring IUP",
            "another holder's permit",
            _picked(zones, "neighbour_permit"),
        ),
    }
    return [built[k]() for k in keys]


def build_pit_constraints(settings: Settings) -> ShapelyPitConstraints | None:
    """The constraint source of the resource report; ``None`` when no constraint is configured."""
    zones = constraint_zones(settings)
    if not zones:
        return None
    return ShapelyPitConstraints(zones, build_transform(settings))


def pit_shells_path(settings: Settings) -> Path:
    """``pit_shells.npz`` written by ``pgm report``."""
    from porphyry_geomodel.interfaces.estimation_container import estimation_dir

    return estimation_dir(settings) / SHELLS_NPZ


def build_pit_shell_layers(
    settings: Settings, source: PitShellSource | None = None
) -> BuildPitShellLayers:
    """Shell footprint and floor layers, measured against all four constraint layers (AC86)."""
    transform = build_transform(settings)
    measure = ShapelyOverlayMeasure(gc.build_crs_chain(settings), PyprojGeodesicArea())
    return BuildPitShellLayers(
        source or NpzPitShellSource(pit_shells_path(settings)),
        ShapelyFootprintGeometry(transform, measure.geometry_ha),
        constraint_zones(settings, ALL_CONSTRAINTS),
        transform,
        settings.gis.crs.utm_epsg,
    )
