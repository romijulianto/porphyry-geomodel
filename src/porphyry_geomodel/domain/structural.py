"""Structural model inputs derived from the drillhole logs.

Everything here is pure numpy. From the lithology and weathering logs of the curated holes it
picks the contacts (downhole transitions) and derives the *orientation data* a implicit modeller
needs, so that no information outside the drillhole database enters the model:

- host contact (base of the volcaniclastic unit): one orientation, the least-squares plane
  through its contact points (the unit is gently dipping and planar);
- late dyke: one plane through all its contact points; each contact is assigned to the lower or
  upper wall from the direction in which the hole crosses it, and each wall gets one orientation;
- diorite porphyry stock: at every contact a local plane through the nearest contacts, with the
  normal oriented toward the inside of the stock (the side the hole enters or leaves).

A fault, when one is interpreted, is an *input* (``FaultSurface``): the host and dyke contacts of
the hanging wall are moved back by the throw before the planes are fitted ("unfault, model,
refault") and the modeller applies the same shift to query points. The stock is younger than the
fault and is not shifted. The modeller does not look for faults: the plane is interpreted
beforehand from the broken core and the offset host contact
(:mod:`porphyry_geomodel.domain.fault_interpretation`, spec 004 AC73), and a fault that is not
given is not modelled. The generator's true plane is never an input.
"""

from dataclasses import dataclass, field
from itertools import pairwise

import numpy as np
from numpy.typing import NDArray

from porphyry_geomodel.domain.desurvey import DesurveyedTrace
from porphyry_geomodel.domain.drillhole import Drillhole
from porphyry_geomodel.domain.topography import TopographyGrid

LITHOLOGY_CODES = ("AND", "VCL", "POR", "DYK")
#: Logged units that the structural model does not separate: the model keeps one stock (POR), so
#: the late low-grade phase (PO2) and the breccia pipe (BRX) are modelled as part of it. The logs,
#: composites and the true geology keep the separate codes.
MODELLED_AS = {"PO2": "POR", "BRX": "POR"}
WEATHERING_CODES = ("LCH", "OXD", "SUP", "HYP")
AIR = -1


def modelled_lithology(code: str) -> str:
    """The unit a logged lithology code is modelled as (the stock phases collapse to ``POR``)."""
    return MODELLED_AS.get(code, code)


Array = NDArray[np.float64]


@dataclass(frozen=True)
class FaultSurface:
    """An interpreted normal fault: a plane through ``point``, its normal toward the hanging wall.

    The hanging wall dropped by ``throw_m`` (vertical offset), so a point of the hanging wall is
    restored to its pre-fault position by adding the throw to its elevation.
    """

    point: tuple[float, float, float]
    normal: tuple[float, float, float]
    throw_m: float

    @staticmethod
    def from_dip(
        point: tuple[float, float, float], dip_deg: float, dip_azimuth_deg: float, throw_m: float
    ) -> "FaultSurface":
        """Plane from a point, a dip, the azimuth the plane dips toward and a throw.

        The hanging wall is on the dip-direction side (a normal fault).
        """
        sd, az = np.sin(np.radians(dip_deg)), np.radians(dip_azimuth_deg)
        normal = (
            float(sd * np.sin(az)),
            float(sd * np.cos(az)),
            float(np.cos(np.radians(dip_deg))),
        )
        return FaultSurface(point, normal, throw_m)

    def signed_distance(self, xyz: Array) -> Array:
        """Perpendicular distance to the plane, positive in the hanging wall."""
        pts = np.atleast_2d(np.asarray(xyz, dtype=float))
        return np.asarray(pts @ np.array(self.normal) - float(np.dot(self.point, self.normal)))

    def restore(self, xyz: Array) -> Array:
        """Pre-fault positions: points of the hanging wall are lifted back by the throw."""
        pts = np.array(np.atleast_2d(xyz), dtype=float)
        pts[:, 2] += self.throw_m * (self.signed_distance(pts) > 0.0)
        return pts


_DIRECTION_STEP = 0.5
_PARALLEL = 0.05


class InsufficientDataError(ValueError):
    """Raised when the logs do not contain enough contacts to define a surface."""


@dataclass(frozen=True)
class Contact:
    """A downhole transition between two logged classes.

    ``direction`` is the unit vector pointing down the hole at the contact; ``above`` is the
    class on the shallower side and ``below`` the class on the deeper side.
    """

    hole_id: str
    depth: float
    xyz: tuple[float, float, float]
    direction: tuple[float, float, float]
    above: str
    below: str


def _absorb_slivers(runs: list[list[object]], min_run_m: float) -> list[list[object]]:
    """Merge every run thinner than ``min_run_m`` into its longer contiguous neighbour.

    The thinnest run goes first; neighbours that become equal are joined. A run with no
    contiguous neighbour (log gaps on both sides) is left alone.
    """

    def length(r: list[object]) -> float:
        return float(r[1]) - float(r[0])  # type: ignore[arg-type]

    def touches(a: list[object], b: list[object]) -> bool:
        return abs(float(a[1]) - float(b[0])) < 1e-6  # type: ignore[arg-type]

    out = [list(r) for r in runs]
    while True:
        thin = [i for i, r in enumerate(out) if length(r) < min_run_m]
        thin.sort(key=lambda i: length(out[i]))
        for i in thin:
            before = out[i - 1] if i > 0 and touches(out[i - 1], out[i]) else None
            after = out[i + 1] if i + 1 < len(out) and touches(out[i], out[i + 1]) else None
            neighbours = [n for n in (before, after) if n is not None]
            if not neighbours:
                continue
            target = max(neighbours, key=length)
            target[0] = min(float(target[0]), float(out[i][0]))  # type: ignore[arg-type]
            target[1] = max(float(target[1]), float(out[i][1]))  # type: ignore[arg-type]
            del out[i]
            break
        else:
            return out
        merged = [out[0]]
        for r in out[1:]:
            if merged[-1][2] == r[2] and touches(merged[-1], r):
                merged[-1][1] = r[1]
            else:
                merged.append(r)
        out = merged


def pick_contacts(
    hole: Drillhole, trace: DesurveyedTrace, attribute: str = "lithology", min_run_m: float = 0.0
) -> list[Contact]:
    """Contacts of one hole between consecutive runs of the lithology or weathering log.

    Runs thinner than ``min_run_m`` are absorbed first (``0`` keeps every logged run): a piece
    of core mis-logged next to a real contact would otherwise be picked as two contacts.
    """
    if attribute not in ("lithology", "weathering"):
        raise ValueError("attribute must be 'lithology' or 'weathering'")
    runs: list[list[object]] = []
    for iv in hole.lithologies:
        value = modelled_lithology(iv.lith_code) if attribute == "lithology" else iv.weathering
        if runs and runs[-1][2] == value and abs(float(runs[-1][1]) - iv.from_m) < 1e-6:  # type: ignore[arg-type]
            runs[-1][1] = iv.to_m
        else:
            runs.append([iv.from_m, iv.to_m, value])
    if min_run_m > 0:
        runs = _absorb_slivers(runs, min_run_m)
    contacts: list[Contact] = []
    max_depth = hole.collar.max_depth
    for a, b in pairwise(runs):
        depth = float(a[1])  # type: ignore[arg-type]
        if abs(float(b[0]) - depth) > 1e-6:  # type: ignore[arg-type]
            continue  # a gap in the log is not a contact
        lo, hi = max(depth - _DIRECTION_STEP, 0.0), min(depth + _DIRECTION_STEP, max_depth)
        p0, p1 = trace.positions_at([lo, hi])
        d = p1 - p0
        norm = float(np.linalg.norm(d))
        direction = d / norm if norm > 0 else np.array([0.0, 0.0, -1.0])
        x = trace.positions_at([depth])[0]
        contacts.append(
            Contact(
                hole.collar.hole_id,
                depth,
                (float(x[0]), float(x[1]), float(x[2])),
                (float(direction[0]), float(direction[1]), float(direction[2])),
                str(a[2]),
                str(b[2]),
            )
        )
    return contacts


@dataclass(frozen=True)
class SurfaceData:
    """Interface points (n, 3) and orientations (m, 6: x, y, z, gx, gy, gz) of one surface.

    Gradients point toward the side of increasing scalar field: *up* for a stratigraphic
    contact and *into the body* for an intrusion wall.
    """

    name: str
    points: Array
    orientations: Array

    def __post_init__(self) -> None:
        """Validate shapes."""
        if self.points.ndim != 2 or self.points.shape[1] != 3:
            raise ValueError("points must have shape (n, 3)")
        if self.orientations.ndim != 2 or self.orientations.shape[1] != 6:
            raise ValueError("orientations must have shape (m, 6)")


@dataclass(frozen=True)
class StructuralParams:
    """Settings of the orientation derivation."""

    stock_neighbours: int = 6
    min_points: int = 3
    padding_m: float = 150.0
    z_padding_m: float = 100.0
    fault: FaultSurface | None = None
    min_run_m: float = 0.0  # logged runs thinner than this are absorbed before picking contacts


@dataclass(frozen=True)
class StructuralInputs:
    """Everything a structural modeller needs, all derived from the curated logs."""

    extent: tuple[float, float, float, float, float, float]
    host: SurfaceData | None
    stock: SurfaceData | None
    dyke_lower: SurfaceData | None
    dyke_upper: SurfaceData | None
    collars: Array
    weathering_bases: dict[str, Array] = field(default_factory=dict)
    support_points: Array = field(default_factory=lambda: np.zeros((0, 3)))
    n_contacts: dict[str, int] = field(default_factory=dict)
    fault: FaultSurface | None = None
    #: the ground surface sampled from the project DTM (spec 005 AC84); ``None``: the modeller
    #: interpolates the collar elevations instead
    topography: TopographyGrid | None = None


def fit_plane(points: Array) -> tuple[Array, Array]:
    """Centroid and unit normal of the least-squares plane through ``points`` (n >= 3)."""
    if len(points) < 3:
        raise InsufficientDataError("a plane needs at least three points")
    centre = points.mean(axis=0)
    normal = np.linalg.svd(points - centre, full_matrices=False)[2][-1]
    return centre, normal / np.linalg.norm(normal)


def _arr(contacts: list[Contact], attr: str) -> Array:
    return np.array([getattr(c, attr) for c in contacts], dtype=float).reshape(-1, 3)


def _robust_plane(pts: Array, min_points: int) -> tuple[Array, Array, Array]:
    """Plane through noisy picks of a planar contact; gross picks are dropped, the rest projected.

    Picks scatter by a few metres around the real contact (logging error, survey error). An
    implicit interpolator that honours every pick exactly turns that scatter into a wavy field
    that does not stay on one side of the contact away from the data, so the interpretation of a
    *planar* contact is the plane itself: picks farther than three robust sigma (MAD) from the
    least-squares plane are rejected, the plane is refitted, and the kept picks are moved onto it.
    """
    keep = np.ones(len(pts), dtype=bool)
    for _ in range(3):
        centre, normal = fit_plane(pts[keep])
        resid = (pts - centre) @ normal
        sigma = max(1.4826 * float(np.median(np.abs(resid[keep] - np.median(resid[keep])))), 0.5)
        now = np.abs(resid - np.median(resid[keep])) <= 3.0 * sigma
        if now.sum() < min_points or np.array_equal(now, keep):
            break
        keep = now
    centre, normal = fit_plane(pts[keep])
    kept = pts[keep]
    projected = kept - np.outer((kept - centre) @ normal, normal)
    return projected, centre, normal


def _host_surface(contacts: list[Contact], params: StructuralParams) -> SurfaceData | None:
    own = [c for c in contacts if {c.above, c.below} == {"VCL", "AND"}]
    if len(own) < params.min_points:
        return None
    pts, centre, normal = _robust_plane(_arr(own, "xyz"), params.min_points)
    if normal[2] < 0:
        normal = -normal  # polarity: toward younger rock, i.e. up
    return SurfaceData("VCL", pts, np.hstack([centre, normal])[None, :])


def _dyke_surfaces(
    contacts: list[Contact], params: StructuralParams
) -> tuple[SurfaceData | None, SurfaceData | None]:
    own = [c for c in contacts if "DYK" in (c.above, c.below)]
    if len(own) < params.min_points:
        return None, None
    pts = _arr(own, "xyz")
    centre, normal = fit_plane(pts)
    reference = (
        normal[2] if abs(normal[2]) > 1e-6 else normal[0] if abs(normal[0]) > 1e-6 else normal[1]
    )
    if reference < 0:
        normal = -normal  # sign convention: up, else east, else north
    lower: list[int] = []
    upper: list[int] = []
    for i, c in enumerate(own):
        t = float(np.dot(c.direction, normal))
        if abs(t) < _PARALLEL:  # hole runs along the wall: fall back on the geometry
            is_lower = float(np.dot(pts[i] - centre, normal)) < 0
        else:
            enters = c.below == "DYK"
            is_lower = enters == (t > 0)
        (lower if is_lower else upper).append(i)
    if len(lower) < 1 or len(upper) < 1:
        return None, None

    def wall(name: str, idx: list[int]) -> SurfaceData:
        p = pts[idx]
        if len(p) < max(params.min_points, 4):
            return SurfaceData(name, p, np.hstack([p.mean(axis=0), normal])[None, :])
        projected, wall_centre, wall_normal = _robust_plane(p, params.min_points)
        if float(np.dot(wall_normal, normal)) < 0:
            wall_normal = -wall_normal  # the walls share the sign convention of the common plane
        return SurfaceData(name, projected, np.hstack([wall_centre, wall_normal])[None, :])

    return wall("DYK", lower), wall("DYK_UPPER", upper)


def _stock_surface(contacts: list[Contact], params: StructuralParams) -> SurfaceData | None:
    own = [c for c in contacts if "POR" in (c.above, c.below) and "DYK" not in (c.above, c.below)]
    if len(own) < max(params.min_points + 1, 4):
        return None
    pts = _arr(own, "xyz")
    k = min(params.stock_neighbours, len(own) - 1)
    oris = np.empty((len(own), 6))
    for i, c in enumerate(own):
        d = np.linalg.norm(pts - pts[i], axis=1)
        nn = np.argsort(d)[: k + 1]
        _, normal = fit_plane(pts[nn])
        inside_is_deeper = c.below == "POR"
        t = float(np.dot(c.direction, normal))
        if (t > 0) != inside_is_deeper:
            normal = -normal  # point into the stock
        oris[i] = [*pts[i], *normal]
    return SurfaceData("POR", pts, oris)


def _unfault(contacts: list[Contact], fault: FaultSurface | None) -> list[Contact]:
    """Host and dyke contacts moved back across the fault (stock contacts stay in place)."""
    if fault is None:
        return contacts
    out: list[Contact] = []
    for c in contacts:
        offset = {c.above, c.below} == {"VCL", "AND"} or "DYK" in (c.above, c.below)
        if not offset:
            out.append(c)
            continue
        x = tuple(float(v) for v in fault.restore(np.array([c.xyz]))[0])
        out.append(Contact(c.hole_id, c.depth, x, c.direction, c.above, c.below))  # type: ignore[arg-type]
    return out


def _weathering_bases(contacts: list[Contact]) -> dict[str, Array]:
    index = {c: i for i, c in enumerate(WEATHERING_CODES)}
    bases: dict[str, list[tuple[float, float, float]]] = {z: [] for z in WEATHERING_CODES[:-1]}
    for c in contacts:
        a, b = index.get(c.above), index.get(c.below)
        if a is None or b is None or b <= a:
            continue
        for k in range(a, b):
            bases[WEATHERING_CODES[k]].append(c.xyz)
    return {z: np.array(p, dtype=float).reshape(-1, 3) for z, p in bases.items()}


def build_structural_inputs(
    lithology_contacts: list[Contact],
    weathering_contacts: list[Contact],
    collars: Array,
    traces_xyz: Array,
    params: StructuralParams,
) -> StructuralInputs:
    """Derive surfaces, orientations and the model extent from picked contacts.

    ``collars`` are the collar coordinates (topography control); ``traces_xyz`` are points along
    the holes that fix the model extent.
    """
    stock = _stock_surface(lithology_contacts, params)
    contacts = _unfault(lithology_contacts, params.fault)
    host = _host_surface(contacts, params)
    lower, upper = _dyke_surfaces(contacts, params)
    lo = traces_xyz.min(axis=0)
    hi = traces_xyz.max(axis=0)
    p, zp = params.padding_m, params.z_padding_m
    extent = (
        lo[0] - p,
        hi[0] + p,
        lo[1] - p,
        hi[1] + p,
        lo[2] - zp,
        max(hi[2], collars[:, 2].max()) + zp,
    )
    counts = {
        "host": 0 if host is None else len(host.points),
        "stock": 0 if stock is None else len(stock.points),
        "dyke": (0 if lower is None or upper is None else len(lower.points) + len(upper.points)),
    }
    return StructuralInputs(
        extent=extent,
        host=host,
        stock=stock,
        dyke_lower=lower,
        dyke_upper=upper,
        collars=collars,
        weathering_bases=_weathering_bases(weathering_contacts),
        support_points=traces_xyz,
        n_contacts=counts,
        fault=params.fault,
    )
