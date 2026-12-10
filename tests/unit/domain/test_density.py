"""Measured dry bulk density per estimation domain, with the assumed density as the fallback."""

import numpy as np
import pytest

from porphyry_geomodel.domain.core_records import DensityMeasurement
from porphyry_geomodel.domain.density import (
    DomainDensity,
    density_samples_by_domain,
    summarise_densities,
)
from porphyry_geomodel.domain.drillhole import LithologyInterval
from porphyry_geomodel.domain.resource import DensityTable
from porphyry_geomodel.domain.structural import AIR, LITHOLOGY_CODES, WEATHERING_CODES


def _lith(hole: str, a: float, b: float, code: str, weathering: str) -> LithologyInterval:
    return LithologyInterval(hole, a, b, code, weathering)


def _dens(hole: str, depth: float, value: float) -> DensityMeasurement:
    return DensityMeasurement(hole, depth, depth + 0.15, value, "ARCH")


def test_a_measurement_takes_the_domain_of_the_logged_interval_at_its_midpoint() -> None:
    logs = [
        _lith("H1", 0.0, 10.0, "POR", "LCH"),
        _lith("H1", 10.0, 20.0, "PO2", "HYP"),  # the late phase estimates with the stock
        _lith("H1", 20.0, 30.0, "AND", "HYP"),
        _lith("H1", 30.0, 40.0, "DYK", "HYP"),
        _lith("H2", 0.0, 10.0, "VCL", "SUP"),
    ]
    measurements = [
        _dens("H1", 5.0, 2.05),
        _dens("H1", 12.0, 2.75),
        _dens("H1", 25.0, 2.71),
        _dens("H1", 35.0, 2.70),
        _dens("H2", 3.0, 2.58),
        _dens("H3", 1.0, 2.60),  # no log for this hole: not used
        _dens("H1", 45.0, 2.72),  # below the logged depth: not used
    ]
    samples = density_samples_by_domain(measurements, logs)
    assert samples == [
        ("LEACHED", 2.05),
        ("POR_HYP", 2.75),
        ("HALO_HYP", 2.71),
        ("WASTE", 2.70),
        ("SUPERGENE", 2.58),
    ]


def test_the_measured_mean_is_used_only_where_a_domain_has_enough_measurements() -> None:
    samples = [("POR_HYP", 2.70), ("POR_HYP", 2.80), ("POR_HYP", 2.75), ("OXIDE", 2.2)]
    samples.append(("OXIDE", 2.3))
    summary = {s.domain: s for s in summarise_densities(samples, min_count=3)}
    assert summary["POR_HYP"] == DomainDensity(
        "POR_HYP", 3, pytest.approx(2.75), pytest.approx(0.05), True
    )
    assert summary["OXIDE"].n == 2
    assert summary["OXIDE"].mean == pytest.approx(2.25)
    assert not summary["OXIDE"].used  # too few: the assumed density stays
    assert summary["LEACHED"].n == 0
    assert np.isnan(summary["LEACHED"].mean)
    assert not summary["LEACHED"].used
    assert set(summary) == {"POR_HYP", "HALO_HYP", "SUPERGENE", "OXIDE", "LEACHED", "WASTE"}


def test_summarise_densities_rejects_a_minimum_below_two() -> None:
    with pytest.raises(ValueError, match="at least 2"):
        summarise_densities([], min_count=1)


def test_the_density_table_takes_the_measured_mean_and_falls_back_to_the_assumed_value() -> None:
    measured = (
        DomainDensity("POR_HYP", 40, 2.80, 0.05, True),
        DomainDensity("OXIDE", 3, 2.00, 0.10, False),
    )
    table = DensityTable(measured=measured)
    lith = np.array([LITHOLOGY_CODES.index(c) for c in ("POR", "VCL", "AND", "POR")] + [AIR])
    weath = np.array([WEATHERING_CODES.index(c) for c in ("HYP", "OXD", "HYP", "SUP")] + [AIR])
    out = table.of_blocks(lith.astype(np.int8), weath.astype(np.int8))
    assert out[:4].tolist() == pytest.approx([2.80, 2.40, 2.70, 2.50])
    assert np.isnan(out[4])
    assert table.source("POR_HYP") == "measured"
    assert table.source("OXIDE") == "assumed"
    assert table.source("HALO_HYP") == "assumed"
    assert DensityTable().source("POR_HYP") == "assumed"
