"""Estimation domain mapping."""

import numpy as np
import pytest

from porphyry_geomodel.domain.estimation_domains import (
    ALL_DOMAINS,
    block_domain_index,
    composite_estimation_domain,
    estimation_domain,
)


@pytest.mark.parametrize(
    ("lith", "weath", "expected"),
    [
        ("POR", "HYP", "POR_HYP"),
        ("AND", "HYP", "HALO_HYP"),
        ("VCL", "HYP", "HALO_HYP"),
        ("VCL", "SUP", "SUPERGENE"),
        ("POR", "SUP", "SUPERGENE"),
        ("VCL", "OXD", "OXIDE"),
        ("AND", "LCH", "LEACHED"),
        ("DYK", "HYP", "WASTE"),
        ("DYK", "SUP", "WASTE"),
    ],
)
def test_mapping(lith: str, weath: str, expected: str) -> None:
    assert estimation_domain(lith, weath) == expected
    assert composite_estimation_domain(f"{lith}-{weath}") == expected


def test_unknown_weathering_is_rejected() -> None:
    with pytest.raises(ValueError, match="weathering"):
        estimation_domain("AND", "XXX")


def test_block_domain_index_matches_names_and_marks_air() -> None:
    lith = np.array([0, 1, 2, 3, -1, 1], dtype=np.int8)  # AND VCL POR DYK air VCL
    weath = np.array([3, 2, 3, 3, -1, 1], dtype=np.int8)  # HYP SUP HYP HYP air OXD
    idx = block_domain_index(lith, weath)
    assert [ALL_DOMAINS[i] if i >= 0 else "AIR" for i in idx] == [
        "HALO_HYP", "SUPERGENE", "POR_HYP", "WASTE", "AIR", "OXIDE",
    ]  # fmt: skip
