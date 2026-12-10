"""Entities and the Drillhole aggregate guarding interval integrity."""

import itertools

import pytest
from hypothesis import given
from hypothesis import strategies as st

from porphyry_geomodel.domain.drillhole import (
    Assay,
    Collar,
    Drillhole,
    DrillholeIntegrityError,
    Interval,
    LithologyInterval,
    SurveyStation,
    ValueFlag,
)


def _assay(i: int, f: float, t: float, hole: str = "H1") -> Assay:
    return Assay(
        hole_id=hole, from_m=f, to_m=t, sample_id=f"S{i}", cu_pct=0.5, au_ppm=0.3, batch_id="B1"
    )


def _hole(assays: list[Assay], depth: float = 10.0) -> Drillhole:
    return Drillhole.create(
        Collar("H1", 0.0, 0.0, 100.0, depth),
        [SurveyStation("H1", 0.0, 0.0, -60.0)],
        assays,
        [LithologyInterval("H1", 0.0, depth, "POR", "HYP")],
    )


def test_interval_helpers() -> None:
    iv = Interval("H1", 2.0, 5.0)
    assert iv.length == 3.0
    assert iv.midpoint == 3.5
    assert iv.is_valid
    assert not Interval("H1", 5.0, 5.0).is_valid


def test_lithology_domain_code_combines_unit_and_weathering() -> None:
    assert LithologyInterval("H1", 0, 1, "POR", "SUP").domain_code == "POR-SUP"


def test_assay_value_flags_default_to_ok() -> None:
    a = _assay(1, 0, 2)
    assert a.cu_flag is ValueFlag.OK


def test_create_sorts_intervals() -> None:
    hole = _hole([_assay(2, 2, 4), _assay(1, 0, 2)])
    assert [a.from_m for a in hole.assays] == [0, 2]


@pytest.mark.parametrize(
    ("assays", "message"),
    [
        ([_assay(1, 0, 3), _assay(2, 2, 4)], "overlap"),
        ([_assay(1, 4, 2)], "from_m"),
        ([_assay(1, 8, 12)], "beyond"),
        ([_assay(1, -1, 2)], "beyond"),
    ],
)
def test_aggregate_rejects_broken_intervals(assays: list[Assay], message: str) -> None:
    with pytest.raises(DrillholeIntegrityError, match=message):
        _hole(assays)


def test_aggregate_allows_gaps() -> None:
    assert len(_hole([_assay(1, 0, 2), _assay(2, 4, 6)]).assays) == 2


def test_aggregate_requires_survey_and_matching_hole_id() -> None:
    with pytest.raises(DrillholeIntegrityError, match="survey"):
        Drillhole.create(Collar("H1", 0, 0, 0, 10), [], [], [])
    with pytest.raises(DrillholeIntegrityError, match="hole_id"):
        Drillhole.create(
            Collar("H1", 0, 0, 0, 10), [SurveyStation("H1", 0, 0, -60)], [_assay(1, 0, 2, "H2")], []
        )


@given(
    cuts=st.lists(st.floats(min_value=0.1, max_value=99.9), min_size=0, max_size=30, unique=True)
)
def test_any_contiguous_partition_is_accepted(cuts: list[float]) -> None:
    edges = [0.0, *sorted(cuts), 100.0]
    assays = [_assay(i, a, b) for i, (a, b) in enumerate(itertools.pairwise(edges))]
    assays = [a for a in assays if a.to_m > a.from_m]
    hole = _hole(assays, depth=100.0)
    assert len(hole.assays) == len(assays)


@given(
    start=st.floats(min_value=0.0, max_value=50.0),
    first=st.floats(min_value=1.0, max_value=20.0),
    overlap=st.floats(min_value=0.01, max_value=0.9),
)
def test_any_overlap_is_rejected(start: float, first: float, overlap: float) -> None:
    a = _assay(1, start, start + first)
    b = _assay(2, start + first - overlap, start + first + 2.0)
    with pytest.raises(DrillholeIntegrityError):
        _hole([a, b], depth=100.0)
