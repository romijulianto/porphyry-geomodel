"""Illustrative resource classification, tonnage, grade-tonnage curve (synthetic data only).

Nothing here is a JORC 2012 or KCMI 2017 classification: the classes are labelled with the
generic words Indicated and Inferred and follow documented rules on the drilling, the variogram
and the kriging efficiency (spec 005 AC95, ADR-0031).
"""

from dataclasses import dataclass, field

import numpy as np
from numpy.typing import NDArray

from porphyry_geomodel.domain.density import DomainDensity
from porphyry_geomodel.domain.estimation_domains import ALL_DOMAINS, block_domain_index
from porphyry_geomodel.domain.structural import AIR, LITHOLOGY_CODES, WEATHERING_CODES
from porphyry_geomodel.domain.variography import VariogramModel

Array = NDArray[np.float64]

#: Class codes stored in the block model (``nan`` = not estimated, e.g. waste or out of range).
UNCLASSIFIED, INFERRED, INDICATED, MEASURED = 0, 1, 2, 3
CLASS_NAMES = {
    UNCLASSIFIED: "Unclassified",
    INFERRED: "Inferred",
    INDICATED: "Indicated",
    MEASURED: "Measured",
}
OZ_PER_GRAM = 1.0 / 31.1034768


@dataclass(frozen=True)
class DensityTable:
    """In-situ dry bulk density (t/m3) of the blocks.

    ``weathered`` and ``hypogene`` are the assumed densities: by weathering zone, and by
    lithology where hypogene. ``measured`` holds the core measurements per estimation domain
    (:mod:`porphyry_geomodel.domain.density`); a domain whose measurements are ``used`` takes
    their mean, every other domain keeps the assumed density.
    """

    weathered: dict[str, float] = field(
        default_factory=lambda: {"LCH": 2.30, "OXD": 2.40, "SUP": 2.50}
    )
    hypogene: dict[str, float] = field(
        default_factory=lambda: {"AND": 2.70, "VCL": 2.60, "POR": 2.65, "DYK": 2.70}
    )
    measured: tuple[DomainDensity, ...] = ()
    min_measurements: int = 30  # the count from which ``measured`` was marked ``used``

    def of_blocks(self, lithology: NDArray[np.int8], weathering: NDArray[np.int8]) -> Array:
        """Density per block (``nan`` for air)."""
        out = np.full(lithology.shape, np.nan)
        for j, w in enumerate(WEATHERING_CODES):
            for i, lith in enumerate(LITHOLOGY_CODES):
                sel = (lithology == i) & (weathering == j)
                out[sel] = self.hypogene[lith] if w == "HYP" else self.weathered[w]
        if any(m.used for m in self.measured):
            domain = block_domain_index(lithology, weathering)
            for m in self.measured:
                if m.used:
                    out[domain == ALL_DOMAINS.index(m.domain)] = m.mean
        out[(lithology == AIR) | (weathering == AIR)] = np.nan
        return out

    def source(self, domain: str) -> str:
        """``measured`` when the domain takes the mean of its measurements, else ``assumed``."""
        used = any(m.used and m.domain == domain for m in self.measured)
        return "measured" if used else "assumed"


@dataclass(frozen=True)
class ClassificationRules:
    """Rules of the illustrative classes, on the drilling, the variogram and the kriging.

    Per estimated block (Cu, at the support of the estimate):

    - **Inferred**: at least ``inferred_min_holes`` holes in the neighbourhood and a composite
      within ``inferred_max_nearest_m`` (3D).
    - **Indicated**: an Inferred block with at least ``indicated_min_holes`` holes; the nearest
      composite inside ``indicated_max_range_ratio`` times the first-structure range ellipsoid
      of the domain's Cu model (:func:`first_structure_ranges`; reduced distance ``range_ratio``
      <= the limit); kriging efficiency >= ``indicated_min_efficiency`` and slope of regression
      >= ``indicated_min_slope``.
    - **Unclassified**: the rest. **Measured** (an Indicated block that passes the measured
      thresholds) is off unless ``measured_max_range_ratio`` > 0.

    The thresholds are set from the variogram and the kriging neighbourhood analysis (ADR-0031),
    never from the true field. A block with a low-confidence hole (orientation from the plan, not
    from a survey) within ``low_confidence_radius_m`` is capped at ``low_confidence_cap``.
    """

    indicated_min_holes: int = 2
    indicated_max_range_ratio: float = 1.0
    indicated_min_efficiency: float = 0.30
    indicated_min_slope: float = 0.60
    inferred_min_holes: int = 2
    inferred_max_nearest_m: float = 90.0
    #: a single-structure model has no first structure: its ellipsoid is this fraction of it
    single_structure_fraction: float = 2.0 / 3.0
    measured_max_range_ratio: float = 0.0
    measured_min_holes: int = 3
    measured_min_efficiency: float = 0.6
    measured_min_slope: float = 0.9
    low_confidence_radius_m: float = 70.0
    low_confidence_cap: int = INFERRED


def first_structure_ranges(
    model: VariogramModel, single_fraction: float
) -> tuple[float, float, float]:
    """Ranges (along the model's frame axes) of the ellipsoid that bounds an Indicated block.

    For a nested model, the ranges of its first (shortest) structure: within them the block is
    correlated with the composite by the structure that carries most of the short-scale
    continuity. For a single-structure model, ``single_fraction`` of its ranges, where a
    spherical structure has reached about 85 % of its sill. A zonal axis keeps its declared cap.
    """
    structures = model.structures
    if len(structures) == 1:
        s = structures[0]
        r = tuple(
            rng if zonal else rng * single_fraction
            for rng, zonal in zip(s.ranges, s.zonal, strict=True)
        )
        return (float(r[0]), float(r[1]), float(r[2]))
    first = min(structures, key=lambda st: float(np.prod(st.ranges)))
    return (float(first.ranges[0]), float(first.ranges[1]), float(first.ranges[2]))


def nearest_distance(
    points: Array,
    samples: Array,
    axes: Array | None = None,
    ranges: tuple[float, float, float] | None = None,
    chunk: int = 512,
) -> Array:
    """Distance from each point to its nearest sample (``inf`` without samples).

    Euclidean in metres, or, with ``axes`` (rows: unit vectors) and ``ranges``, the reduced
    distance in the metric of that ellipsoid: 1 on its surface.
    """
    out = np.full(len(points), np.inf)
    if len(points) == 0 or len(samples) == 0:
        return out
    origin = np.asarray(samples, dtype=float).mean(axis=0)
    p = np.asarray(points, dtype=float) - origin
    q = np.asarray(samples, dtype=float) - origin
    if axes is not None and ranges is not None:
        scale = np.asarray(ranges, dtype=float)
        p, q = (p @ np.asarray(axes).T) / scale, (q @ np.asarray(axes).T) / scale
    qq = (q * q).sum(axis=1)
    for start in range(0, len(p), chunk):  # |p - q|^2 = |p|^2 + |q|^2 - 2 p.q, chunked
        c = p[start : start + chunk]
        d2 = (c * c).sum(axis=1)[:, None] + qq[None, :] - 2.0 * (c @ q.T)
        out[start : start + chunk] = np.sqrt(np.maximum(d2.min(axis=1), 0.0))
    return out


def classify_blocks(
    n_holes: NDArray[np.int64],
    range_ratio: Array,
    nearest_m: Array,
    efficiency: Array,
    slope: Array,
    estimated: NDArray[np.bool_],
    rules: ClassificationRules,
    low_confidence: NDArray[np.bool_] | None = None,
) -> Array:
    """Class code per block (``nan`` where the block was not estimated).

    ``range_ratio`` is the reduced distance to the nearest composite in the first-structure
    metric, ``nearest_m`` the 3D distance to it, ``efficiency`` and ``slope`` the Cu kriging
    efficiency and slope of regression. A missing value (``nan``) fails its test.
    ``low_confidence`` marks blocks near a hole whose orientation is only planned; their class
    is capped at ``rules.low_confidence_cap``.
    """
    with np.errstate(invalid="ignore"):
        ratio, near = np.asarray(range_ratio), np.asarray(nearest_m)
        ke, s = np.asarray(efficiency), np.asarray(slope)
        inferred = (n_holes >= rules.inferred_min_holes) & (near <= rules.inferred_max_nearest_m)
        # the classes nest: a block beyond the Inferred limit is never Indicated or Measured
        indicated = (
            inferred
            & (n_holes >= rules.indicated_min_holes)
            & (ratio <= rules.indicated_max_range_ratio)
            & (ke >= rules.indicated_min_efficiency)
            & (s >= rules.indicated_min_slope)
        )
        measured = (
            indicated
            & (rules.measured_max_range_ratio > 0)
            & (n_holes >= rules.measured_min_holes)
            & (ratio <= rules.measured_max_range_ratio)
            & (ke >= rules.measured_min_efficiency)
            & (s >= rules.measured_min_slope)
        )
    code = np.full(n_holes.shape, float(UNCLASSIFIED))
    code[inferred] = INFERRED
    code[indicated] = INDICATED
    code[measured] = MEASURED
    if low_confidence is not None:
        code = cap_classes(code, low_confidence, rules.low_confidence_cap)
    return np.where(estimated, code, np.nan)


def cap_classes(codes: Array, mask: NDArray[np.bool_], cap: int) -> Array:
    """Class codes with the ``mask`` blocks lowered to at most ``cap`` (``nan`` stays ``nan``).

    Applied again after :func:`smooth_classes`, so a majority filter cannot lift a block near a
    low-confidence hole back above its cap.
    """
    return np.where(mask & ~np.isnan(codes), np.minimum(codes, float(cap)), codes)


@dataclass(frozen=True)
class MetalPrices:
    """Illustrative price and recovery assumptions for the copper-equivalent grade."""

    cu_usd_per_t: float = 9000.0
    au_usd_per_oz: float = 2300.0
    cu_recovery: float = 0.88
    au_recovery: float = 0.70

    def cu_equivalent(self, cu_pct: Array, au_gpt: Array) -> Array:
        """CuEq % = Cu % + Au g/t x (Au value per g x recovery) / (Cu value per % x recovery)."""
        au_per_g = self.au_usd_per_oz * OZ_PER_GRAM * self.au_recovery
        cu_per_pct = self.cu_usd_per_t / 100.0 * self.cu_recovery
        return cu_pct + au_gpt * au_per_g / cu_per_pct


@dataclass(frozen=True)
class ResourceRow:
    """One line of the resource table."""

    domain: str
    resource_class: str
    cutoff_cu_pct: float
    tonnes: float
    cu_pct: float
    au_gpt: float
    cueq_pct: float
    cu_kt: float
    au_koz: float


def _row(
    domain: str, cls: str, cutoff: float, t: Array, cu: Array, au: Array, cueq: Array
) -> ResourceRow:
    tonnes = float(t.sum())
    if tonnes <= 0:
        return ResourceRow(
            domain, cls, cutoff, 0.0, float("nan"), float("nan"), float("nan"), 0.0, 0.0
        )
    cu_m = float(np.average(cu, weights=t))
    au_m = float(np.average(au, weights=t))
    return ResourceRow(
        domain,
        cls,
        cutoff,
        tonnes,
        cu_m,
        au_m,
        float(np.average(cueq, weights=t)),
        tonnes * cu_m / 100.0 / 1000.0,
        tonnes * au_m * OZ_PER_GRAM / 1000.0,
    )


def resource_table(
    tonnes: Array,
    cu: Array,
    au: Array,
    domain: NDArray[np.str_],
    resource_class: NDArray[np.str_],
    cutoffs: tuple[float, ...],
    prices: MetalPrices,
) -> list[ResourceRow]:
    """Rows by domain and class (plus ``All``) for each Cu cut-off; blocks must be estimated."""
    cueq = prices.cu_equivalent(cu, au)
    rows: list[ResourceRow] = []
    domains = [*sorted({str(d) for d in domain}), "All"]
    classes = [c for c in ("Measured", "Indicated", "Inferred") if (resource_class == c).any()]
    classes += ["Indicated+Inferred"] if {"Indicated", "Inferred"} & set(classes) else []
    for cutoff in cutoffs:
        above = cu >= cutoff
        for dom in domains:
            in_dom = np.ones(len(tonnes), dtype=bool) if dom == "All" else domain == dom
            for cls in [*classes, "All classes"]:
                if cls == "All classes":
                    in_cls = np.isin(resource_class, ["Measured", "Indicated", "Inferred"])
                elif cls == "Indicated+Inferred":
                    in_cls = np.isin(resource_class, ["Indicated", "Inferred"])
                else:
                    in_cls = resource_class == cls
                sel = above & in_dom & in_cls
                rows.append(_row(dom, cls, cutoff, tonnes[sel], cu[sel], au[sel], cueq[sel]))
    return rows


def grade_tonnage_curve(
    tonnes: Array, cu: Array, au: Array, cutoffs: Array
) -> tuple[Array, Array, Array]:
    """Tonnes, mean Cu % and mean Au g/t of the blocks at or above each Cu cut-off."""
    t_out, cu_out, au_out = [], [], []
    for c in cutoffs:
        sel = cu >= c
        t = tonnes[sel]
        t_out.append(t.sum())
        cu_out.append(np.average(cu[sel], weights=t) if t.sum() > 0 else np.nan)
        au_out.append(np.average(au[sel], weights=t) if t.sum() > 0 else np.nan)
    return np.array(t_out), np.array(cu_out), np.array(au_out)


def smooth_classes(codes: Array, radius: int, passes: int = 1) -> Array:
    """Majority filter of class codes, bench by bench, over a ``2 radius + 1`` square window.

    ``codes`` is ``(nz, ny, nx)`` with ``nan`` for blocks that are not estimated; they keep
    ``nan`` and do not vote. A block takes the most frequent class of its window; a tie keeps
    its own class. This removes isolated blocks of another class (the "spotted dog" pattern)
    so the classes form contiguous volumes.
    """
    out = np.array(codes, dtype=float, copy=True)
    if radius < 1:
        return out
    estimated = np.isfinite(out)
    classes = np.unique(out[estimated])
    for _ in range(max(passes, 0)):
        counts = np.stack([_window_sum((out == c).astype(float), radius) for c in classes])
        own = np.zeros(out.shape)
        for i, c in enumerate(classes):
            own = np.where(out == c, counts[i], own)
        best = counts.max(axis=0)
        winner = classes[np.argmax(counts, axis=0)]
        change = estimated & (best > own)
        out = np.where(change, winner, out)
    return out


def _window_sum(a: Array, r: int) -> Array:
    """Sum over a ``(2r+1)^2`` square window in the last two axes (zero padding)."""
    padded = np.pad(a, ((0, 0), (r + 1, r), (r + 1, r)))
    c = padded.cumsum(axis=1).cumsum(axis=2)
    k = 2 * r + 1
    return c[:, k:, k:] - c[:, :-k, k:] - c[:, k:, :-k] + c[:, :-k, :-k]


@dataclass(frozen=True)
class StatementRow:
    """One line of the RPEEE statement: a metallurgical domain and class above the NSR cut-off."""

    met_domain: str
    resource_class: str
    tonnes: float
    cu_pct: float
    au_gpt: float
    cueq_pct: float
    nsr_usd_t: float
    cu_kt: float
    au_koz: float


def statement_rows(
    tonnes: Array,
    cu: Array,
    au: Array,
    nsr: Array,
    cueq: Array,
    met_domain: NDArray[np.str_],
    resource_class: NDArray[np.str_],
) -> list[StatementRow]:
    """Rows per metallurgical domain and class, a ``Total`` per domain and an ``All`` total.

    The caller passes only the blocks that are reported (inside the shell, classified, above
    the cut-off).
    """
    rows: list[StatementRow] = []
    classes = [c for c in ("Measured", "Indicated", "Inferred") if (resource_class == c).any()]
    for met in [*sorted({str(m) for m in met_domain}), "All"]:
        in_met = np.ones(len(tonnes), bool) if met == "All" else met_domain == met
        for cls in [*classes, "Total"]:
            sel = in_met & (np.ones(len(tonnes), bool) if cls == "Total" else resource_class == cls)
            t = tonnes[sel]
            total = float(t.sum())
            if total <= 0:
                continue
            cu_m = float(np.average(cu[sel], weights=t))
            au_m = float(np.average(au[sel], weights=t))
            rows.append(
                StatementRow(
                    met,
                    cls,
                    total,
                    cu_m,
                    au_m,
                    float(np.average(cueq[sel], weights=t)),
                    float(np.average(nsr[sel], weights=t)),
                    total * cu_m / 100.0 / 1000.0,
                    total * au_m * OZ_PER_GRAM / 1000.0,
                )
            )
    return rows
