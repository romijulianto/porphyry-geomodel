"""Fan against geological orientation by leave-one-hole-out cross-validation (spec 004 AC71)."""

from dataclasses import replace

import numpy as np
import pytest

from porphyry_geomodel.application.analyse_domains import AnalyseDomains
from porphyry_geomodel.application.compare_orientations import CompareOrientations
from porphyry_geomodel.application.estimation_models import (
    EdaParams,
    EstimationOutput,
    EstimationRequest,
    Fan,
    FittedVariogram,
    OrientationParams,
    SearchRule,
    VariogramRequest,
    VariographyParams,
)
from porphyry_geomodel.application.fit_variograms import FitVariograms
from porphyry_geomodel.domain.top_cut import TopCutRules
from porphyry_geomodel.domain.variography import FitAssessment, FitCriteria
from tests.unit.application.test_estimation_usecases import CountingFitter, Loader, composites

GEOLOGY = (315.0, 0.0, 0.0)


class FanFitter(CountingFitter):
    """The fans find azimuth 45 with a clear horizontal minimum and a flat vertical fan."""

    def fit(self, request: VariogramRequest) -> FittedVariogram:
        fit = super().fit(request)
        o = request.orientation or (45.0, 30.0, 0.0)
        model = replace(fit.model, azimuth_deg=o[0], plunge_deg=o[1], rotation_deg=o[2])
        fans = (
            Fan("horizontal", np.arange(0.0, 180.0, 15.0), np.linspace(0.3, 0.9, 12), 45.0),
            Fan("vertical", np.arange(-75.0, 91.0, 15.0), np.full(12, 0.5), 30.0),
        )
        assessment = FitAssessment((0.05,), 1.0, True, True, FitCriteria())
        return replace(fit, model=model, fans=fans, assessment=assessment)


class ByAzimuth:
    """Point estimates: the domain mean, off by ``error[azimuth]``."""

    def __init__(self, error: dict[float, float]) -> None:
        self.error = error

    def estimate(self, request: EstimationRequest) -> EstimationOutput:
        n = len(request.centroids)
        est = np.full(n, request.sample_values.mean() + self.error[request.model.azimuth_deg])
        z = np.zeros(n)
        return EstimationOutput(est, z, z, z.astype(np.int64), z.astype(np.int64), z)


def run(error: dict[float, float]):  # type: ignore[no-untyped-def]
    eda = AnalyseDomains(
        Loader(composites()), EdaParams(decluster_sizes=(30.0,), top_cut=TopCutRules(min_n=10))
    ).execute()
    fitting = FitVariograms(FanFitter(), VariographyParams(min_composites=10))
    fits = fitting.execute(eda)
    params = OrientationParams(domains=("POR_HYP", "HALO_HYP"), geological=GEOLOGY)
    written = []

    class Writer:
        def write(self, result) -> None:  # type: ignore[no-untyped-def]
            written.append(result)

    new, result = CompareOrientations(
        fitting, ByAzimuth(error), SearchRule(), params, Writer()
    ).execute(eda, fits)
    assert written == [result]
    return fits, new, result


def test_the_geological_orientation_wins_when_it_cross_validates_better() -> None:
    fits, new, result = run({45.0: 0.2, 315.0: 0.0})
    row = {r.domain: r for r in result.rows}["POR_HYP"]
    assert row.chosen == "geological"
    assert row.fan is not None
    assert row.fan.orientation == (45.0, 30.0, 0.0)
    assert row.geological.rmse < row.fan.rmse
    assert row.geological.mean_error == pytest.approx(row.fan.mean_error - 0.2, abs=1e-9)
    for element in ("cu", "au"):  # both elements move to the geological orientation
        m = new[("POR_HYP", element)].model
        assert (m.azimuth_deg, m.plunge_deg, m.rotation_deg) == GEOLOGY
    assert fits[("POR_HYP", "cu")].model.azimuth_deg == 45.0  # the input is not changed
    # the vertical fan is flat: its minimum, hence the plunge, is undetermined
    assert "vertical" in row.weak
    assert "horizontal" not in row.weak


def test_the_fan_orientation_is_kept_only_when_it_is_clearly_better() -> None:
    _, new, result = run({45.0: 0.0, 315.0: 0.2})
    row = {r.domain: r for r in result.rows}["POR_HYP"]
    assert row.chosen == "fan"
    assert new[("POR_HYP", "cu")].model.azimuth_deg == 45.0
    # a tie goes to the geological orientation, the prior
    _, tie_new, tie = run({45.0: 0.0, 315.0: 0.0})
    assert {r.domain: r for r in tie.rows}["POR_HYP"].chosen == "geological"
    assert tie_new[("POR_HYP", "cu")].model.azimuth_deg == 315.0
