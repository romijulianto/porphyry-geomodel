"""``PyprojDatumCatalogue``: SRGI2013 identities, the WGS 84 difference and legacy datums.

Every EPSG code is looked up in the pyproj database at run time (names and areas are read from
it, not typed), and each operation is chosen from the PROJ candidates: the ones whose area of
use contains the site first, then the smallest stated accuracy. When PROJ offers only a ballpark
operation for a direct pair, the route goes through WGS 84 in two named steps.
"""

import math
from dataclasses import dataclass

from pyproj import CRS, Proj
from pyproj.aoi import AreaOfInterest
from pyproj.transformer import Transformer, TransformerGroup

from porphyry_geomodel.application.geodesy_ports import (
    CrsIdentity,
    HorizontalDatumInfo,
    LegacyCase,
    OperationStep,
    Wgs84Difference,
)
from porphyry_geomodel.infrastructure.proj_ops import authority, clean_name, is_ballpark

WGS84 = 4326


@dataclass(frozen=True)
class LegacyDatumSpec:
    """A legacy datum to evaluate: its geographic and projected EPSG codes and a note."""

    key: str
    role: str
    geographic_epsg: int
    projected_epsg: int
    caveat: str = ""


@dataclass(frozen=True)
class HorizontalDatumSpec:
    """EPSG codes of the project horizontal datum (names are read from the database)."""

    projected_epsg: int = 9490  # SRGI2013 / UTM zone 50S
    geographic_2d_epsg: int = 9470
    geographic_3d_epsg: int = 9469
    geocentric_epsg: int = 9468
    compound_epsg: int | None = 20043  # SRGI2013 + INAGeoid2020 v2 height


@dataclass(frozen=True)
class _Step:
    transformer: Transformer
    name: str
    code: str
    accuracy: float | None
    area: str
    bbox_contains_site: bool


def _steps(transformer: Transformer) -> tuple[OperationStep, ...]:
    """The datum steps of a pipeline (conversions such as projections and axis-order changes
    skipped), each tested for nullity."""
    out = []
    for op in transformer.operations or ():
        if op.type_name != "Transformation":
            continue
        values = [p.value for p in op.params or () if isinstance(p.value, (int, float))]
        out.append(
            OperationStep(
                name=op.name,
                method=op.method_name,
                accuracy_m=float(op.accuracy) if op.accuracy >= 0.0 else None,
                is_null=bool(values) and all(v == 0.0 for v in values),
            )
        )
    return tuple(out)


def _identity(epsg: int) -> CrsIdentity:
    return CrsIdentity(epsg, CRS.from_epsg(epsg).name)


def _covers(transformer: Transformer, lon: float, lat: float) -> bool:
    aoi = transformer.area_of_use
    return bool(aoi and aoi.west <= lon <= aoi.east and aoi.south <= lat <= aoi.north)


def _best(src: int, dst: int, lon: float, lat: float) -> _Step | None:
    group = TransformerGroup(
        src,
        dst,
        always_xy=True,
        area_of_interest=AreaOfInterest(lon - 0.01, lat - 0.01, lon + 0.01, lat + 0.01),
    )
    real = [t for t in group.transformers if not is_ballpark(t)]
    if not real:
        return None

    def rank(t: Transformer) -> tuple[int, float]:
        known = t.accuracy if t.accuracy >= 0.0 else 1e9
        return (0 if _covers(t, lon, lat) else 1, known)

    t = min(real, key=rank)
    aoi = t.area_of_use
    return _Step(
        t,
        clean_name(t.description),
        authority(t),
        float(t.accuracy) if t.accuracy >= 0.0 else None,
        aoi.name if aoi else "",
        _covers(t, lon, lat),
    )


class PyprojDatumCatalogue:
    """Adapter implementing the ``DatumCatalogue`` port."""

    def __init__(
        self,
        horizontal: HorizontalDatumSpec | None = None,
        legacy: tuple[LegacyDatumSpec, ...] = (),
    ) -> None:
        """Remember the codes; transformers are built per query (the site is a parameter)."""
        self._h = horizontal or HorizontalDatumSpec()
        self._legacy = legacy

    def horizontal_datum(self) -> HorizontalDatumInfo:
        """SRGI2013 geographic 2D/3D, geocentric, projected and compound codes with names."""
        h = self._h
        proj = CRS.from_epsg(h.projected_epsg)
        geodetic = proj.geodetic_crs
        if geodetic is None or geodetic.to_epsg() != h.geographic_2d_epsg:
            raise ValueError(f"EPSG:{h.projected_epsg} is not based on EPSG:{h.geographic_2d_epsg}")
        datum = geodetic.to_json_dict().get("datum", {})
        epoch = datum.get("frame_reference_epoch")
        return HorizontalDatumInfo(
            geographic_2d=_identity(h.geographic_2d_epsg),
            geographic_3d=_identity(h.geographic_3d_epsg),
            geocentric=_identity(h.geocentric_epsg),
            projected=_identity(h.projected_epsg),
            compound=_identity(h.compound_epsg) if h.compound_epsg else None,
            reference_epoch=float(epoch) if epoch is not None else None,
        )

    def wgs84_difference(self, lon: float, lat: float) -> Wgs84Difference:
        """Same physical point: SRGI2013 UTM coordinates minus the WGS 84 numbers read as such."""
        step = _best(WGS84, self._h.projected_epsg, lon, lat)
        if step is None:
            raise ValueError("no non-ballpark operation WGS 84 -> SRGI2013 available")
        e_srgi, n_srgi = step.transformer.transform(lon, lat)
        e_read, n_read = Proj(self._h.projected_epsg)(lon, lat)
        return Wgs84Difference(
            operation=step.name,
            accuracy_m=step.accuracy,
            d_easting_m=float(e_srgi - e_read),
            d_northing_m=float(n_srgi - n_read),
            steps=_steps(step.transformer),
        )

    def legacy_cases(self, lon: float, lat: float) -> list[LegacyCase]:
        """Each configured legacy datum to SRGI2013 UTM, with the shift if misread as SRGI2013."""
        return [self._case(spec, lon, lat) for spec in self._legacy]

    def _route(self, src: int, dst: int, lon: float, lat: float) -> list[_Step]:
        """Geographic-to-geographic operation(s), direct or through WGS 84."""
        direct = _best(src, dst, lon, lat)
        if direct is not None:
            return [direct]
        first, second = _best(src, WGS84, lon, lat), _best(WGS84, dst, lon, lat)
        if first is None or second is None:
            raise ValueError(f"no operation route EPSG:{src} -> EPSG:{dst}")
        return [first, second]

    def _case(self, spec: LegacyDatumSpec, lon: float, lat: float) -> LegacyCase:
        dst_geo, dst_proj = self._h.geographic_2d_epsg, self._h.projected_epsg
        steps = self._route(spec.geographic_epsg, dst_geo, lon, lat)
        # Datum step only: the site's legacy-datum coordinates, read as SRGI2013 or converted.
        read_e, read_n = Proj(dst_proj)(lon, lat)
        c_lon, c_lat = lon, lat
        for step in steps:
            c_lon, c_lat = step.transformer.transform(c_lon, c_lat)
        conv_e, conv_n = Proj(dst_proj)(c_lon, c_lat)
        accuracies = [s.accuracy for s in steps]
        stated = (
            math.sqrt(sum(a * a for a in accuracies if a is not None))
            if all(a is not None for a in accuracies)
            else None
        )
        scale = float(Proj(spec.projected_epsg).get_factors(lon, lat).meridional_scale)
        return LegacyCase(
            key=spec.key,
            role=spec.role,
            geographic=_identity(spec.geographic_epsg),
            projected=_identity(spec.projected_epsg),
            operation=" + ".join(s.name for s in steps),
            authority_code=" + ".join(s.code for s in steps),
            accuracy_m=stated,
            area_of_use=" | ".join(dict.fromkeys(s.area for s in steps)),
            site_in_area_bbox=all(s.bbox_contains_site for s in steps),
            shift_m=math.hypot(conv_e - read_e, conv_n - read_n),
            point_scale_at_site=scale,
            caveat=spec.caveat,
        )
