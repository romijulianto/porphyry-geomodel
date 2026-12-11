"""The mine grid as a machine-readable definition (spec 005 B, AC90).

The fitted Helmert transformation (ADR-0012) is turned into three equivalent statements that
software other than this repository can read:

* a WKT2 engineering CRS (the mine grid as a coordinate system with three axes);
* a PROJ pipeline (affine steps) from EPSG:9490, SRGI2013 / UTM zone 50S, to the mine grid;
* a JSON-ready dictionary with the four Helmert parameters, their standard errors, the control
  points and the residuals.

Pure maths and text formatting: no projection library. A test applies the pipeline with pyproj
and compares it with ``MineGridTransform`` (1 mm at the control points and the collars).

Pipeline derivation. ``MineGridTransform.from_utm`` is, with ``k = 1 / scale``, ``c = cos t`` and
``s = sin t``::

    x = x0 + k (c (E - E0) - s (N - N0))
    y = y0 + k (s (E - E0) + c (N - N0))
    RL = H + rl_offset

which is a translation by ``-(E0, N0)`` followed by an affine step with matrix
``[[k c, -k s], [k s, k c]]`` and the offsets ``(x0, y0, rl_offset)``. ``H`` is the orthometric
height of the project (above EGM2008); an ellipsoidal height must lose the geoid undulation first.
"""

import math
from dataclasses import dataclass
from typing import Any

from porphyry_geomodel.domain.crs import MineGridTransform
from porphyry_geomodel.domain.helmert import ControlPoint, HelmertFit

SCHEMA = "porphyry-geomodel/mine-grid/1"


@dataclass(frozen=True)
class MineGridDefinition:
    """A fitted mine grid with everything needed to publish it."""

    name: str
    fit: HelmertFit
    control_points: tuple[ControlPoint, ...]
    transform: MineGridTransform
    utm_epsg: int
    utm_name: str
    status: str = "Synthetic and fictional: the control table is synthetic (ADR-0012)."

    # -- uncertainty -----------------------------------------------------------------------

    @property
    def _centroid(self) -> tuple[float, float]:
        n = len(self.control_points)
        return (
            sum(p.mine_x for p in self.control_points) / n,
            sum(p.mine_y for p in self.control_points) / n,
        )

    @property
    def translation_sd_m(self) -> float | None:
        """Standard error of ``tx`` and of ``ty`` (equal, uncorrelated), metres.

        ``tx = E_mean - a x_mean - b y_mean``, so ``var(tx) = sigma0^2 (1/k + (x_m^2 + y_m^2)/S)``
        with ``k`` control points. The parameter sits at the mine-grid origin, a long lever arm
        from the control, so it is much larger than the positional error at the site
        (``reference_point_sd_m``); ``a``, ``b``, ``tx`` and ``ty`` are correlated.
        """
        sigma0 = self.fit.sigma0_m
        if sigma0 is None or self.fit.centred_spread_m2 <= 0.0:
            return None
        xm, ym = self._centroid
        k = len(self.control_points)
        return sigma0 * math.sqrt(1.0 / k + (xm * xm + ym * ym) / self.fit.centred_spread_m2)

    @property
    def reference_point_sd_m(self) -> float | None:
        """Standard error of each UTM component of the fitted reference point, metres.

        ``sigma0 sqrt(1/k + d^2/S)`` with ``d`` the distance from the control centroid to the
        reference point: the positional uncertainty of the fit at the deposit centre.
        """
        sigma0 = self.fit.sigma0_m
        if sigma0 is None or self.fit.centred_spread_m2 <= 0.0:
            return None
        xm, ym = self._centroid
        d2 = (self.transform.mine_e0 - xm) ** 2 + (self.transform.mine_n0 - ym) ** 2
        return sigma0 * math.sqrt(1.0 / len(self.control_points) + d2 / self.fit.centred_spread_m2)

    # -- text forms ------------------------------------------------------------------------

    def proj_pipeline(self) -> str:
        """PROJ pipeline from EPSG:9490 (E, N, H) to the mine grid (X, Y, RL).

        Reverse it with ``+inv`` (``cct -I``, ``Transformer.transform(direction="INVERSE")``).
        Parameters are written with ``repr`` so that they round-trip exactly.
        """
        t = self.transform
        k = 1.0 / t.scale
        c, s = math.cos(math.radians(t.rotation_deg)), math.sin(math.radians(t.rotation_deg))
        return (
            "+proj=pipeline "
            f"+step +proj=affine +xoff={-t.utm_e0!r} +yoff={-t.utm_n0!r} "
            f"+step +proj=affine +s11={k * c!r} +s12={-k * s!r} +s21={k * s!r} +s22={k * c!r} "
            f"+xoff={t.mine_e0!r} +yoff={t.mine_n0!r} +zoff={t.rl_offset!r}"
        )

    def wkt2(self) -> str:
        """WKT2 (ISO 19162:2019) engineering CRS of the mine grid, metres, X east, Y north, RL up."""
        t = self.transform
        remark = (
            f"Local mine grid tied to {self.utm_name} (EPSG:{self.utm_epsg}) by a least-squares "
            f"four-parameter Helmert fit: rotation {t.rotation_deg:.5f} deg, ground scale "
            f"{t.scale:.7f}, RL = orthometric height + {t.rl_offset:g} m. {self.status} "
            "The transformation is in the PROJ pipeline, not in this CRS."
        )
        return (
            f'ENGCRS["{self.name}",'
            f'EDATUM["{self.name} datum"],'
            "CS[Cartesian,3],"
            'AXIS["mine easting (X)",east,ORDER[1],LENGTHUNIT["metre",1]],'
            'AXIS["mine northing (Y)",north,ORDER[2],LENGTHUNIT["metre",1]],'
            'AXIS["reduced level (RL)",up,ORDER[3],LENGTHUNIT["metre",1]],'
            f'REMARK["{remark}"]]'
        )

    # -- JSON form -------------------------------------------------------------------------

    def to_dict(self) -> dict[str, Any]:
        """JSON-ready definition: parameters, standard errors, control points, residuals."""
        f, t = self.fit, self.transform
        a = f.scale * math.cos(math.radians(f.rotation_deg))
        b = f.scale * math.sin(math.radians(f.rotation_deg))
        residuals = {r.point_id: r for r in f.residuals}
        return {
            "schema": SCHEMA,
            "name": self.name,
            "status": self.status,
            "source_crs": {
                "epsg": self.utm_epsg,
                "name": self.utm_name,
                "axes": "easting, northing (metres); height: orthometric above EGM2008 (metres)",
            },
            "target_axes": "X mine easting, Y mine northing (metres), RL reduced level (metres)",
            "rl_offset_m": t.rl_offset,
            "helmert": {
                "model": "E = tx + a x + b y; N = ty - b x + a y (mine grid x, y to UTM E, N); "
                "a = scale cos(rotation), b = scale sin(rotation)",
                "direction": "mine grid to UTM; the pipeline is the inverse",
                "a": a,
                "b": b,
                "tx_m": f.tx,
                "ty_m": f.ty,
                "scale": f.scale,
                "rotation_deg": f.rotation_deg,
                "rotation_note": "azimuth of mine-grid north, clockwise from UTM grid north",
                "reference_point": {
                    "mine_x": t.mine_e0,
                    "mine_y": t.mine_n0,
                    "utm_e": t.utm_e0,
                    "utm_n": t.utm_n0,
                },
            },
            "affine_parametric_utm_from_mine": {
                "note": "EPSG:9624 affine parametric transformation, mine grid to UTM, "
                "E = A0 + A1 x + A2 y, N = B0 + B1 x + B2 y",
                "A0": f.tx,
                "A1": a,
                "A2": b,
                "B0": f.ty,
                "B1": -b,
                "B2": a,
            },
            "standard_errors": {
                "basis": "least squares on the control points only (a common systematic error "
                "does not show); mine-grid coordinates treated as error free",
                "sigma0_m": f.sigma0_m,
                "degrees_of_freedom": f.degrees_of_freedom,
                "scale": f.scale_sd,
                "rotation_deg": f.rotation_sd_deg,
                "tx_m": self.translation_sd_m,
                "ty_m": self.translation_sd_m,
                "reference_point_m": self.reference_point_sd_m,
                "rms_residual_m": f.rms_m,
            },
            "control_points": [
                {
                    "point_id": p.point_id,
                    "mine_x": p.mine_x,
                    "mine_y": p.mine_y,
                    "utm_e": p.utm_e,
                    "utm_n": p.utm_n,
                    "residual_e_m": residuals[p.point_id].d_easting,
                    "residual_n_m": residuals[p.point_id].d_northing,
                }
                for p in self.control_points
            ],
            "proj_pipeline_utm_to_mine": self.proj_pipeline(),
            "wkt2": self.wkt2(),
        }
