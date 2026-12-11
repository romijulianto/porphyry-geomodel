"""Drillhole entities and the Drillhole aggregate that guards interval integrity.

Conventions: azimuth in degrees clockwise from grid north; dip in degrees from horizontal,
negative downwards (a vertical hole going down has dip -90); depths are metres along the hole.
"""

import itertools
from dataclasses import dataclass
from datetime import date
from enum import StrEnum

_TOL = 1e-6


class DrillholeIntegrityError(ValueError):
    """Raised when records of one hole violate interval or reference integrity."""


class ValueFlag(StrEnum):
    """How an assay value was reported by the laboratory."""

    OK = "ok"
    BELOW_DETECTION = "below_detection"
    SENTINEL = "sentinel"
    MISSING = "missing"
    QUARANTINED = "quarantined"  # held out of the modelling extract pending a re-assay


@dataclass(frozen=True)
class Collar:
    """Hole collar in the local mine grid (RL = elevation + 1000 m)."""

    hole_id: str
    x: float
    y: float
    z: float
    max_depth: float
    hole_type: str = "DD"
    drilled_on: date | None = None
    precollar_m: float = 0.0  # RC pre-collar depth (0 for a fully cored hole)
    plan_azimuth: float | None = None  # planned orientation, used when no survey exists
    plan_dip: float | None = None
    survey_confidence: str = "HIGH"  # ``LOW`` when the orientation is the plan, not a survey
    # The collar pickup as the surveyor delivered it (spec 004, AC65). ``x``, ``y`` and ``z`` are
    # derived from it on load; files without these fields leave them empty.
    survey_method: str = ""  # e.g. RTK_GNSS, DGPS
    easting: float | None = None  # SRGI2013 / UTM zone 50S (EPSG:9490): the primary position
    northing: float | None = None
    ellipsoidal_height_m: float | None = None  # h above the ellipsoid (GNSS)
    geoid_undulation_m: float | None = None  # N used for RL = h - N + rl offset
    survey_epoch: float | None = None  # decimal year of the pickup
    accuracy_m: float | None = None  # stated horizontal accuracy (1 sigma)
    accuracy_v_m: float | None = None  # stated vertical accuracy (1 sigma)


@dataclass(frozen=True)
class SurveyStation:
    """One downhole survey reading."""

    hole_id: str
    depth: float
    azimuth: float
    dip: float
    source: str = "measured"  # ``planned``; ``azimuth_interpolated`` (disturbed magnetic reading)
    # The reading as the survey contractor delivered it (spec 004, AC64). ``azimuth`` is always the
    # mine-grid azimuth; ``azimuth_raw`` is the reading in its own north reference ``north_ref_raw``
    # (``MAG``, ``TRUE``, ``GRID`` or ``MINE``).
    instrument: str = ""  # e.g. MAG_SS (magnetic single-shot), GYRO_NS (north-seeking gyro)
    north_ref_raw: str = "MINE"
    azimuth_raw: float | None = None
    survey_date: date | None = None
    declination_applied: float | None = None  # deg east, magnetic -> true (MAG readings only)
    mag_field_nt: float | None = None  # total field the magnetic tool measured
    mag_dip_deg: float | None = None  # dip of the field the magnetic tool measured


@dataclass(frozen=True)
class Interval:
    """A depth interval of a hole. Raw records may be invalid; the aggregate checks them."""

    hole_id: str
    from_m: float
    to_m: float

    @property
    def length(self) -> float:
        """Interval length in metres."""
        return self.to_m - self.from_m

    @property
    def midpoint(self) -> float:
        """Depth of the interval midpoint."""
        return 0.5 * (self.from_m + self.to_m)

    @property
    def is_valid(self) -> bool:
        """True when ``from_m < to_m``."""
        return self.from_m < self.to_m


@dataclass(frozen=True)
class Assay(Interval):
    """Laboratory result for a drill sample. Cu in percent, Au in g/t (ppm)."""

    sample_id: str
    cu_pct: float | None
    au_ppm: float | None
    batch_id: str
    cu_flag: ValueFlag = ValueFlag.OK
    au_flag: ValueFlag = ValueFlag.OK
    lab_method: str = ""
    certificate_no: str = ""
    received_on: date | None = None
    reported_on: date | None = None
    sample_status: str = "ASSAYED"  # ``NS``: not sampled (core loss); values stay empty
    qc_status: str = "accepted"  # ``failed_batch``, ``blank_adjacent``: see domain.qaqc_actions
    # The normalised store (domain.assay_store): the original results this record was read from,
    # and the type of the result that supplies each value (``original`` or ``reassay``).
    cu_result_id: str = ""
    au_result_id: str = ""
    cu_source: str = "original"
    au_source: str = "original"


@dataclass(frozen=True)
class LithologyInterval(Interval):
    """Logged rock unit and weathering zone over an interval."""

    lith_code: str
    weathering: str

    @property
    def domain_code(self) -> str:
        """Estimation domain: rock unit plus weathering zone, e.g. ``POR-SUP``."""
        return f"{self.lith_code}-{self.weathering}"


def check_intervals(
    intervals: list[Interval] | tuple[Interval, ...], max_depth: float, table: str
) -> None:
    """Raise ``DrillholeIntegrityError`` when intervals are invalid, outside the hole or overlap.

    Gaps are allowed (they are a data-quality warning, not an integrity violation).
    """
    previous_to = float("-inf")
    for iv in sorted(intervals, key=lambda i: (i.from_m, i.to_m)):
        if not iv.is_valid:
            raise DrillholeIntegrityError(
                f"{table}: from_m {iv.from_m} is not below to_m {iv.to_m} in {iv.hole_id}"
            )
        if iv.from_m < -_TOL or iv.to_m > max_depth + _TOL:
            raise DrillholeIntegrityError(
                f"{table}: interval {iv.from_m}-{iv.to_m} is beyond hole depth {max_depth}"
                f" in {iv.hole_id}"
            )
        if iv.from_m < previous_to - _TOL:
            raise DrillholeIntegrityError(
                f"{table}: interval {iv.from_m}-{iv.to_m} overlaps the previous one in {iv.hole_id}"
            )
        previous_to = iv.to_m


@dataclass(frozen=True)
class Drillhole:
    """Aggregate root: a collar with its survey, assays and lithology log.

    Construction fails with ``DrillholeIntegrityError`` if the hole cannot be trusted; use
    ``Drillhole.create`` to sort the records first.
    """

    collar: Collar
    surveys: tuple[SurveyStation, ...]
    assays: tuple[Assay, ...]
    lithologies: tuple[LithologyInterval, ...]

    def __post_init__(self) -> None:
        """Verify reference and interval integrity."""
        hole_id = self.collar.hole_id
        if not self.surveys:
            raise DrillholeIntegrityError(f"{hole_id}: at least one survey station is required")
        records: tuple[SurveyStation | Assay | LithologyInterval, ...] = (
            *self.surveys,
            *self.assays,
            *self.lithologies,
        )
        for record in records:
            if record.hole_id != hole_id:
                raise DrillholeIntegrityError(
                    f"{hole_id}: record with hole_id {record.hole_id} does not belong to this hole"
                )
        depths = [s.depth for s in self.surveys]
        if any(b <= a for a, b in itertools.pairwise(depths)):
            raise DrillholeIntegrityError(f"{hole_id}: survey depths must be strictly increasing")
        check_intervals(self.assays, self.collar.max_depth, "assay")
        check_intervals(self.lithologies, self.collar.max_depth, "lithology")

    @classmethod
    def create(
        cls,
        collar: Collar,
        surveys: list[SurveyStation] | tuple[SurveyStation, ...],
        assays: list[Assay] | tuple[Assay, ...],
        lithologies: list[LithologyInterval] | tuple[LithologyInterval, ...],
    ) -> "Drillhole":
        """Sort the records by depth and build the aggregate."""
        return cls(
            collar=collar,
            surveys=tuple(sorted(surveys, key=lambda s: s.depth)),
            assays=tuple(sorted(assays, key=lambda a: (a.from_m, a.to_m))),
            lithologies=tuple(sorted(lithologies, key=lambda x: (x.from_m, x.to_m))),
        )
